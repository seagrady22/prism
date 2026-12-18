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

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_sorted as _anchors_to_events,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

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
