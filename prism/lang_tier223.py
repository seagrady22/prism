"""Prism Tier-223 zero-dependency skeleton extractors (#1097-#1101 -> 1,101 Universal Languages, Prism v27.0):
1. Sanitizer Suppression & Valgrind Memcheck Specs (.asan/.tsan/.ubsan/.lsan/.msan/.memcheck, #1097)
2. SysV & illumos Manpage Sections (.1m/.3c/.3f/.3m/.3n/.3s/.3t/.5m/.7d/.7i/.7m/.7p/.8m, #1098)
3. Debian Packaging Aux & RC Filter Specs (.dirs/.docs/.maildrop/.editrc/.hgrc/.pdbrc/.svnignore, #1099)
4. Miranda, Hope, INTERCAL & Unlambda Specs (.miranda/.hope/.hop/.ick/.unl/.blc, #1100)
5. Xindy, FireHOL IPSet, Bootloader & GtkSourceView Lang (.xdy/.ipset/.pxelinux/.isolinux/.extlinux/.lang, #1101)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "SANITIZER_SUPP_SUFFIXES",
    "SYSV_MANPAGE_SUFFIXES",
    "DEBIAN_AUX_RC_SUFFIXES",
    "MIRANDA_HOPE_ICK_SUFFIXES",
    "XINDY_IPSET_BOOT_LANG_SUFFIXES",
    "extract_sanitizer_supp_skeleton",
    "extract_sysv_manpage_skeleton",
    "extract_debian_aux_rc_skeleton",
    "extract_miranda_hope_ick_skeleton",
    "extract_xindy_ipset_boot_lang_skeleton",
]

SANITIZER_SUPP_SUFFIXES: frozenset[str] = frozenset({
    ".asan", ".tsan", ".ubsan", ".lsan", ".msan", ".memcheck",
})

SYSV_MANPAGE_SUFFIXES: frozenset[str] = frozenset({
    ".1m", ".3c", ".3f", ".3m", ".3n", ".3s", ".3t", ".5m", ".7d", ".7i", ".7m", ".7p", ".8m",
})

DEBIAN_AUX_RC_SUFFIXES: frozenset[str] = frozenset({
    ".dirs", ".docs", ".maildrop", ".editrc", ".hgrc", ".pdbrc", ".svnignore",
})

MIRANDA_HOPE_ICK_SUFFIXES: frozenset[str] = frozenset({
    ".miranda", ".hope", ".hop", ".ick", ".unl", ".blc",
})

XINDY_IPSET_BOOT_LANG_SUFFIXES: frozenset[str] = frozenset({
    ".xdy", ".ipset", ".pxelinux", ".isolinux", ".extlinux", ".lang",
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


_SAN_RX = re.compile(r"^\s*(?:(race|leak|deadlock|mutex|signal|called_from_lib|odr_violation|vptr|alignment|signed-integer-overflow|Memcheck)\s*:\s*(\S+)|\{\s*$)")
_MAN_RX = re.compile(r"^\.(TH|SH|SS|Dt|Sh|Ss)\s+(.+)")
_DEB_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|(if|to|cc|xfilter|bind|alias)\s+(\S+)|([A-Za-z0-9_./-]+)\s*[:=])")
_MHI_RX = re.compile(r"^\s*(?:(dec|data|type|abstype|uses)\s+([A-Za-z_][A-Za-z0-9_']*)|(PLEASE\s+DO|DO)\s+(\(\d+\))?|([a-z][A-Za-z0-9_']*)\s*(?:::|==|::=))")
_XIB_RX = re.compile(r"^\s*(?:\((define-location-class|define-attributes|define-letter-group|markup-locref|merge-rule|sort-rule)\s+([^\s)]+)|<(language|context|style|define-regex)\b[^>]*?\bid=\"([^\"]+)\"|(LABEL|DEFAULT|MENU|PROMPT|create|add)\s+(\S+)|([A-Za-z0-9_.-]+)\s*=)")


def extract_sanitizer_supp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "asan"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40:
            break
        m = _SAN_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "const", f"supp_{_slug(m.group(1))}_{_slug(m.group(2)[:24])}", ln))
            else:
                anchors.append((i, "block", f"memcheck_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_sysv_manpage_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "1m"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _MAN_RX.match(ln)
        if m:
            mac, rest = m.group(1), m.group(2).strip().strip('"')
            anchors.append((i, "block", f"{mac.lower()}_{_slug(rest[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_debian_aux_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dirs"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40:
            break
        m = _DEB_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "func", f"{m.group(2)}_{_slug(m.group(3)[:24])}", ln))
            else:
                anchors.append((i, "const", f"k_{_slug(m.group(4)[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_miranda_hope_ick_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ick"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40:
            break
        m = _MHI_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class" if m.group(1) in ("data", "type", "abstype") else "func", f"{m.group(1)}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                lbl = m.group(4) or f"L{i}"
                anchors.append((i, "func", f"do_{_slug(lbl)}", ln))
            else:
                anchors.append((i, "func", f"fn_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_xindy_ipset_boot_lang_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "lang"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45:
            break
        m = _XIB_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"{_slug(m.group(1))}_{_slug(m.group(2)[:24])}", ln))
            elif m.group(3):
                anchors.append((i, "block", f"{m.group(3)}_{_slug(m.group(4)[:28])}", ln))
            elif m.group(5):
                anchors.append((i, "block", f"{m.group(5).lower()}_{_slug(m.group(6)[:24])}", ln))
            elif len(anchors) < 35:
                anchors.append((i, "const", f"msg_{_slug(m.group(7)[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
