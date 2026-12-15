"""Prism Tier-207 zero-dependency skeleton extractors (#1017-#1021 -> 1,021 Universal Languages, Prism v25.4):
1. IEC 61131-3 Industrial PLC Programs (.iec, #1017)
2. Csound Standalone Composition Specs (.csound, #1018)
3. NASDAQ ITCH / OUCH Market Data & Order Protocol Specs (.itch/.ouch, #1019)
4. Elixir Mix & SwiftPM Project Manifests (.mix/.swiftpm, #1020)
5. Perl Precompiled System Header Declarations (.ph, #1021)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "IEC_PLC_SUFFIXES",
    "CSOUND_SPEC_SUFFIXES",
    "NASDAQ_ITCH_OUCH_SUFFIXES",
    "MIX_SWIFTPM_SUFFIXES",
    "PERL_HEADER_PH_SUFFIXES",
    "extract_iec_plc_skeleton",
    "extract_csound_spec_skeleton",
    "extract_nasdaq_itch_ouch_skeleton",
    "extract_mix_swiftpm_skeleton",
    "extract_perl_header_ph_skeleton",
]

IEC_PLC_SUFFIXES: frozenset[str] = frozenset({
    ".iec",
})

CSOUND_SPEC_SUFFIXES: frozenset[str] = frozenset({
    ".csound",
})

NASDAQ_ITCH_OUCH_SUFFIXES: frozenset[str] = frozenset({
    ".itch", ".ouch",
})

MIX_SWIFTPM_SUFFIXES: frozenset[str] = frozenset({
    ".mix", ".swiftpm",
})

PERL_HEADER_PH_SUFFIXES: frozenset[str] = frozenset({
    ".ph",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    dedup: list[tuple[int, str, str, str]] = []
    seen_ln: set[int] = set()
    for ln, kind, name, sig in sorted(anchors, key=lambda x: x[0]):
        if 1 <= ln <= n and ln not in seen_ln:
            seen_ln.add(ln)
            dedup.append((ln, kind, name, sig))
    if not dedup:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    used: set[str] = set()
    if dedup[0][0] > 1:
        end0 = dedup[0][0] - 1
        sig0 = next((lines[k - 1].strip() for k in range(1, end0 + 1) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header_L1", 1, end0, sig0, band))
    for idx, (ln, kind, name, sig) in enumerate(dedup):
        nxt = dedup[idx + 1][0] - 1 if idx + 1 < len(dedup) else n
        end = max(ln, nxt)
        cur = ln
        part = 0
        while cur <= end:
            ce = min(end, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_p{part + 1}"
            eid = base_id if base_id not in used else f"{base_id}_L{cur}"
            used.add(eid)
            s_txt = sig if part == 0 else f"{sig} (part {part + 1})"
            out.append(_make_ev(lines, path, kind, eid, cur, ce, s_txt, band))
            cur = ce + 1
            part += 1
    return tuple(out)


_IEC_RX = re.compile(r"^\s*(PROGRAM|FUNCTION_BLOCK|FUNCTION|CONFIGURATION|RESOURCE|TYPE|VAR_GLOBAL|VAR_INPUT|VAR_OUTPUT)\b(?:\s+([A-Za-z_]\w*))?", re.I)
_CSOUND_RX = re.compile(r"^\s*(?:<(CsInstruments|CsScore|CsOptions)>|(instr|opcode)\s+([A-Za-z0-9_]+))", re.I)
_ITCH_RX = re.compile(r"^\s*(?:(message|struct|record|enum)\s+([A-Za-z_]\w*)|([A-Z]):\s*([A-Za-z0-9_ -]+))")
_MIX_RX = re.compile(r"^\s*(?:(defmodule|def|defp)\s+([A-Za-z0-9_.?!]+)|(?:let|var)\s+([A-Za-z_]\w*)\s*=|\.(target|executableTarget|library|package)\s*\()")
_PH_RX = re.compile(r"^\s*(?:(sub)\s+([A-Za-z_]\w*)|(require|use|package)\s+['\"]?([A-Za-z0-9_.:/-]+))")


def extract_iec_plc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _IEC_RX.match(ln)
        if m:
            kw = m.group(1).lower()
            kind = "func" if kw in ("program", "function") else "class" if kw == "function_block" else "block"
            nm = f"{kw}_{_slug(m.group(2))}" if m.group(2) else f"{kw}_L{i}"
            anchors.append((i, kind, nm, ln))
    return _anchors_to_events(lines, path, "iec", anchors, band)


def extract_csound_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CSOUND_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            else:
                anchors.append((i, "func", f"{m.group(2).lower()}_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, "csound", anchors, band)


def extract_nasdaq_itch_ouch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "itch"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _ITCH_RX.match(ln)
        if m:
            nm = f"{m.group(1)}_{_slug(m.group(2))}" if m.group(1) else f"msg_{m.group(3)}_{_slug(m.group(4))}"
            anchors.append((i, "block", nm, ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_mix_swiftpm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mix"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _MIX_RX.match(ln)
        if m:
            if m.group(1):
                kind = "class" if m.group(1) == "defmodule" else "func"
                anchors.append((i, kind, f"{m.group(1)}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "const", f"let_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "block", f"pkg_{_slug(m.group(4))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_perl_header_ph_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _PH_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "func", f"sub_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "imports", f"{m.group(3)}_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, "ph", anchors, band)
