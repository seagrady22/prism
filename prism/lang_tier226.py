"""Prism Tier-226 zero-dependency skeleton extractors (#1112-#1116 -> 1,116 Universal Languages, Prism v27.3):
1. Bazel/Puppet/Initramfs Build & Sys Specs (.build/.workspace/.module/.puppet/.initramfs, #1112)
2. Unix Service/Protocol & FreeDesktop App Specs (.services/.protocols/.applications/.autostart/.abook, #1113)
3. Bibliography ISI/CIW & Calendar VCal Specs (.isi/.ciw/.vcal/.htgroups, #1114)
4. Hardware ISCAS/AIG/TekHex & Geodesy RINEX Specs (.iscas/.aig/.tek/.rinex2/.rinex3/.dcb, #1115)
5. FontForge PE & Grammar/Esoteric Specs (.pe/.earley/.underload/.lazy/.grass, #1116)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "BAZEL_PUPPET_SYS_SUFFIXES",
    "UNIX_SVC_DESKTOP_SUFFIXES",
    "ISI_CIW_VCAL_SUFFIXES",
    "ISCAS_TEK_RINEX_SUFFIXES",
    "FONTFORGE_PE_EARLEY_SUFFIXES",
    "extract_bazel_puppet_sys_skeleton",
    "extract_unix_svc_desktop_skeleton",
    "extract_isi_ciw_vcal_skeleton",
    "extract_iscas_tek_rinex_skeleton",
    "extract_fontforge_pe_earley_skeleton",
]

BAZEL_PUPPET_SYS_SUFFIXES: frozenset[str] = frozenset({
    ".build", ".workspace", ".module", ".puppet", ".initramfs",
})

UNIX_SVC_DESKTOP_SUFFIXES: frozenset[str] = frozenset({
    ".services", ".protocols", ".applications", ".autostart", ".abook",
})

ISI_CIW_VCAL_SUFFIXES: frozenset[str] = frozenset({
    ".isi", ".ciw", ".vcal", ".htgroups",
})

ISCAS_TEK_RINEX_SUFFIXES: frozenset[str] = frozenset({
    ".iscas", ".aig", ".tek", ".rinex2", ".rinex3", ".dcb",
})

FONTFORGE_PE_EARLEY_SUFFIXES: frozenset[str] = frozenset({
    ".pe", ".earley", ".underload", ".lazy", ".grass",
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


_BZL_RX = re.compile(r"^\s*(?:(def|class|define|node|module)\s+([A-Za-z_][A-Za-z0-9_:.-]*)|([a-z][a-z0-9_]*)\s*\(\s*$)")
_SVC_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|([A-Za-z0-9_.-]+)\s+(\d+/\w+|\d+)\b)")
_ISI_RX = re.compile(r"^\s*(?:(PT|TI|AU|SO|BEGIN|END)\s*[:\s]\s*(.+)|([A-Za-z0-9_.-]+)\s*:\s*\S)")
_ISC_RX = re.compile(r"^\s*(?:(INPUT|OUTPUT)\s*\(([^)]+)\)|([A-Za-z0-9_]+)\s*=\s*(AND|OR|NAND|NOR|XOR|XNOR|NOT|BUFF)\s*\(|(aag|aig)\s+\d+|.*?(RINEX VERSION|END OF HEADER))")
_FPE_RX = re.compile(r"^\s*(?:(Open|Select|Generate|MergeFonts|ScaleToEm|Reencode|Close|Print)\s*\(|([A-Za-z_][A-Za-z0-9_]*)\s*(?:::?=|->))")


def extract_bazel_puppet_sys_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "build"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _BZL_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class" if m.group(1) in ("class", "node", "module") else "func", f"{m.group(1)}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"rule_{_slug(m.group(3))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_unix_svc_desktop_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "services"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40 and (i - anchors[-1][0]) < 120:
            continue
        m = _SVC_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            else:
                anchors.append((i, "const", f"svc_{_slug(m.group(2)[:24])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_isi_ciw_vcal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ciw"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40 and (i - anchors[-1][0]) < 120:
            continue
        m = _ISI_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block" if m.group(1) in ("PT", "BEGIN") else "const", f"{m.group(1).lower()}_{_slug(m.group(2)[:24])}", ln))
            else:
                anchors.append((i, "const", f"grp_{_slug(m.group(3)[:24])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_iscas_tek_rinex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "iscas"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _ISC_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "const", f"{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"gate_{_slug(m.group(3))}", ln))
            elif m.group(5):
                anchors.append((i, "block", f"aig_hdr_L{i}", ln))
            else:
                anchors.append((i, "block", f"rnx_{_slug(m.group(6))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_fontforge_pe_earley_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pe"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40 and (i - anchors[-1][0]) < 120:
            continue
        m = _FPE_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "func", f"ff_{m.group(1).lower()}_L{i}", ln))
            else:
                anchors.append((i, "func", f"rule_{_slug(m.group(2))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
