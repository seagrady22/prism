"""Prism Tier-214 zero-dependency skeleton extractors (#1052-#1056 -> 1,056 Universal Languages, Prism v26.1):
1. JAXB Binding & Alt Java/Kotlin Multiplatform Source (.xjc/.ktm/.jav, #1052)
2. OpenMP / OpenACC / Kokkos / RAJA Parallel Directives (.omp/.acc/.kokkos/.raja, #1053)
3. Taichi & Triton Accelerator Kernel Specs (.taichi/.triton, #1054)
4. Kea DHCP & Notmuch Mail-Index Configs (.kea/.notmuch, #1055)
5. StyleX, Play & RATS Econometrics Specs (.stylex/.play/.rats, #1056)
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
    "JAXB_KTM_JAV_SUFFIXES",
    "OMP_ACC_KOKKOS_RAJA_SUFFIXES",
    "TAICHI_TRITON_KERNEL_SUFFIXES",
    "KEA_NOTMUCH_CFG_SUFFIXES",
    "STYLEX_PLAY_RATS_SUFFIXES",
    "extract_jaxb_ktm_jav_skeleton",
    "extract_omp_acc_kokkos_raja_skeleton",
    "extract_taichi_triton_kernel_skeleton",
    "extract_kea_notmuch_cfg_skeleton",
    "extract_stylex_play_rats_skeleton",
]

JAXB_KTM_JAV_SUFFIXES: frozenset[str] = frozenset({
    ".xjc", ".ktm", ".jav",
})

OMP_ACC_KOKKOS_RAJA_SUFFIXES: frozenset[str] = frozenset({
    ".omp", ".acc", ".kokkos", ".raja",
})

TAICHI_TRITON_KERNEL_SUFFIXES: frozenset[str] = frozenset({
    ".taichi", ".triton",
})

KEA_NOTMUCH_CFG_SUFFIXES: frozenset[str] = frozenset({
    ".kea", ".notmuch",
})

STYLEX_PLAY_RATS_SUFFIXES: frozenset[str] = frozenset({
    ".stylex", ".play", ".rats",
})


_XJC_RX = re.compile(
    r"^\s*(?:<(?:jxb|jaxb):(bindings|class|property|package|globalBindings)\b[^>]*|"
    r"(?:public|private|internal|data|sealed|abstract|\s)*(class|interface|object|enum)\s+([A-Za-z_]\w*)|"
    r"(?:public|private|suspend|override|static|\s)*(fun|void|int|String)\s+([A-Za-z_]\w*)\s*\()"
)
_OMP_RX = re.compile(
    r"^\s*(?:#pragma\s+(omp|acc)\s+([A-Za-z0-9_ -]+)|"
    r"(?:Kokkos|RAJA)::(parallel_for|parallel_reduce|parallel_scan|View)\b|"
    r"(?:static\s+|inline\s+)?[A-Za-z_][\w:<>*&\s]*\b([A-Za-z_]\w*)\s*\([^;]*\)\s*\{)"
)
_TT_RX = re.compile(
    r"^\s*(?:@(?:ti|triton)\.(kernel|func|jit|autotune)\b|(?:async\s+)?(def|class)\s+([A-Za-z_]\w*))"
)
_KEA_RX = re.compile(
    r"^\s*(?:\[([^\]]+)\]|\"(Dhcp4|Dhcp6|Control-agent|subnet4|subnet6|hooks-libraries|loggers)\"\s*:)"
)
_RATS_RX = re.compile(
    r"^\s*(?:(procedure|function|compute|linreg|estimate|boxjenk|system|calendar)\s+([A-Za-z0-9_@.-]+)|"
    r"(?:export\s+)?const\s+([A-Za-z_]\w*)\s*=\s*stylex\.(?:create|defineVars)|"
    r"-\s+name:\s*(.+))",
    re.I,
)


def extract_jaxb_ktm_jav_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "xjc"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _XJC_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"jxb_{m.group(1)}_L{i}", ln))
            elif m.group(2):
                anchors.append((i, "class", f"{m.group(2)}_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "func", f"fn_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_omp_acc_kokkos_raja_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "omp"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _OMP_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"{m.group(1)}_{_slug(m.group(2)[:24])}_L{i}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"par_{m.group(3)}_L{i}", ln))
            else:
                anchors.append((i, "func", f"fn_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_taichi_triton_kernel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "triton"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _TT_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "func", f"dec_{m.group(1)}_L{i}", ln))
            else:
                kind = "class" if m.group(2) == "class" else "func"
                anchors.append((i, kind, f"{m.group(2)}_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_kea_notmuch_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "kea"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _KEA_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2) or f"sec_L{i}"
            anchors.append((i, "block", f"sec_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_stylex_play_rats_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "rats"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _RATS_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "func", f"{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "const", f"style_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "func", f"play_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
