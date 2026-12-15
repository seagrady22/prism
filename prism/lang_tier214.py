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
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
