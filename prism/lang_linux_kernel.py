"""Prism Linux Kernel & Distro Config skeleton extractors (zero dependencies).

Supports:
  1. Linux Kconfig (`Kconfig`, `Kconfig.*`, `*.kconfig`, `Config.in`)
  2. Kernel Config / defconfig (`.config`, `*.config`, `*defconfig`, `config-*`)
  3. DeviceTree Source (`.dts`, `.dtsi`, `.dtso`)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing 1-based line spans with 100% lossless hydration.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_kconfig_skeleton",
    "extract_kernel_config_skeleton",
    "extract_devicetree_skeleton",
]

_KCONFIG_ANCHOR_RX = re.compile(
    r"^\s*(mainmenu|menuconfig|menu|config|choice|comment|source)\b\s*(.*)$"
)
_KCONFIG_END_RX = re.compile(r"^\s*(?:endmenu|endchoice|endif)\b")

_KCFG_BANNER_RX = re.compile(r"^#\s*$")
_KCFG_SECTION_RX = re.compile(r"^#\s+([A-Za-z0-9][A-Za-z0-9_./:+()\- ,&]{1,80})\s*$")
_KCFG_ASSIGN_RX = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.+)$")
_KCFG_NOTSET_RX = re.compile(r"^#\s*(CONFIG_[A-Za-z0-9_]+)\s+is\s+not\s+set\s*$")

_DTS_HEADER_RX = re.compile(r"^\s*(?:/dts-v1/|/plugin/|/memreserve/|#include\b|/include/)")
_DTS_NODE_RX = re.compile(
    r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s*:\s*)?"
    r"(/|&[A-Za-z_][A-Za-z0-9_]*|[A-Za-z0-9_,.-]+(?:@[0-9A-Fa-f,]+)?)\s*\{"
)


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band_override: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110]
    band = band_override or infer_se_band(sig_clean)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(
    lines: List[str],
    path: str,
    s: int,
    e: int,
    kind: str,
    prefix: str,
    seen: dict[str, int],
    *,
    max_chunk: int = 120,
    band_override: str | None = None,
) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cur}", seen), cur, end, sig, band_override))
        cur = end + 1
    return out


def _finalize_disjoint(
    path: str,
    lines: List[str],
    events: List[SkeletonEvent],
    fallback: str,
    *,
    band_override: str | None = None,
) -> Tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    seen: dict[str, int] = {}
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        base = ev.event_id.split("::", 1)[-1]
        eid = _dedup_id(base, seen)
        clean.append(_make_ev(lines, path, ev.kind, eid, s, e, ev.signature, band_override or ev.band))
        last_end = e
    if not clean:
        return tuple(_emit_chunks(lines, path, 1, n, "doc", fallback, seen, band_override=band_override))
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band_override=band_override))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band_override=band_override))
    return tuple(filled)


def extract_kconfig_skeleton(source: str, path: str, *, band: str | None = None) -> Tuple[SkeletonEvent, ...]:
    """Extract Linux Kconfig symbols (`mainmenu`, `menu`, `menuconfig`, `config`, `choice`, `source`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    anchors: List[Tuple[int, str, str, str]] = []
    in_help = False
    help_indent = 0
    for idx, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        if in_help:
            if indent > help_indent:
                continue
            in_help = False
        if stripped in ("help", "---help---"):
            in_help = True
            help_indent = indent
            continue
        m = _KCONFIG_ANCHOR_RX.match(raw)
        if not m:
            continue
        kw, rest = m.group(1), m.group(2).strip()
        if kw == "source":
            kind = "imports"
            name = rest.strip("\"'") or f"source_L{idx}"
        elif kw in ("mainmenu", "menu", "choice", "comment"):
            kind = "section"
            name = re.sub(r"[^A-Za-z0-9_./-]+", "_", rest.strip("\"'")).strip("_") or f"{kw}_L{idx}"
        else:
            kind = "const"
            name = rest.split()[0] if rest else f"{kw}_L{idx}"
        anchors.append((idx, kind, f"{kw}:{name[:48]}", f"{kw} {rest}".strip()))

    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, max_chunk=120, band_override=band or "CONTRACT"))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band or "CONTRACT"))
    return _finalize_disjoint(path, lines, events, "kconfig", band_override=band or "CONTRACT")


def extract_kernel_config_skeleton(source: str, path: str, *, band: str | None = None) -> Tuple[SkeletonEvent, ...]:
    """Extract Linux `.config` / `defconfig` subsystem sections & CONFIG_* symbol counts."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    n = len(lines)
    section_starts: List[Tuple[int, str]] = []
    idx = 0
    while idx < n:
        ln = lines[idx]
        # Classic Linux `#\n# Section Name\n#` 3-line banner
        if (
            idx + 2 < n
            and _KCFG_BANNER_RX.match(ln)
            and _KCFG_BANNER_RX.match(lines[idx + 2])
            and not _KCFG_NOTSET_RX.match(lines[idx + 1])
        ):
            m = _KCFG_SECTION_RX.match(lines[idx + 1])
            if m:
                section_starts.append((idx + 1, m.group(1).strip()))
                idx += 3
                continue
        # Single-line comment header inside compact defconfigs (only if followed by CONFIG_)
        if ln.startswith("# ") and not _KCFG_NOTSET_RX.match(ln):
            m = _KCFG_SECTION_RX.match(ln)
            if m and idx + 1 < n and (_KCFG_ASSIGN_RX.match(lines[idx + 1]) or _KCFG_NOTSET_RX.match(lines[idx + 1])):
                section_starts.append((idx + 1, m.group(1).strip()))
        idx += 1

    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    eff_band = band or "DEVOPS"

    if not section_starts:
        # Flat defconfig with no section banners: chunk into <= 80-line CONFIG groups
        cur = 1
        while cur <= n:
            end = min(n, cur + 79)
            y_cnt = m_cnt = off_cnt = 0
            first_sym = ""
            for k in range(cur, end + 1):
                txt = lines[k - 1].strip()
                ma = _KCFG_ASSIGN_RX.match(txt)
                if ma:
                    if not first_sym:
                        first_sym = ma.group(1)
                    val = ma.group(2).strip()
                    if val == "y":
                        y_cnt += 1
                    elif val == "m":
                        m_cnt += 1
                elif _KCFG_NOTSET_RX.match(txt):
                    off_cnt += 1
            label = first_sym or f"config_L{cur}"
            sig = f"{label}.. (y={y_cnt} m={m_cnt} off={off_cnt} L{cur}-{end})"
            events.append(_make_ev(lines, path, "section", _dedup_id(label, seen), cur, end, sig, eff_band))
            cur = end + 1
        return _finalize_disjoint(path, lines, events, "kcfg", band_override=eff_band)

    for k, (s, title) in enumerate(section_starts):
        e = (section_starts[k + 1][0] - 1) if k + 1 < len(section_starts) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        y_cnt = m_cnt = off_cnt = val_cnt = 0
        samples: List[str] = []
        for ln_no in range(s, e + 1):
            txt = lines[ln_no - 1].strip()
            ma = _KCFG_ASSIGN_RX.match(txt)
            if ma:
                sym, val = ma.group(1), ma.group(2).strip()
                if val == "y":
                    y_cnt += 1
                elif val == "m":
                    m_cnt += 1
                else:
                    val_cnt += 1
                if len(samples) < 3:
                    samples.append(f"{sym}={val}")
            elif _KCFG_NOTSET_RX.match(txt):
                off_cnt += 1
        slug = re.sub(r"[^A-Za-z0-9_./-]+", "_", title).strip("_")[:48] or f"sec_L{s}"
        sample_str = (" [" + ", ".join(samples) + "]") if samples else ""
        sig = f"# {title} (y={y_cnt} m={m_cnt} val={val_cnt} off={off_cnt}){sample_str}"
        events.append(_make_ev(lines, path, "section", _dedup_id(slug, seen), s, e, sig, eff_band))

    return _finalize_disjoint(path, lines, events, "kcfg", band_override=eff_band)


def extract_devicetree_skeleton(source: str, path: str, *, band: str | None = None) -> Tuple[SkeletonEvent, ...]:
    """Extract DeviceTree (`.dts`, `.dtsi`, `.dtso`) headers, root/overlay nodes, and hardware subnodes."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    n = len(lines)
    eff_band = band or "ARCH"
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}

    # 1. Header directives (/dts-v1/;, #include, /include/)
    hdr_lines = [i for i, ln in enumerate(lines, start=1) if _DTS_HEADER_RX.match(ln)]
    if hdr_lines:
        s_h, e_h = hdr_lines[0], hdr_lines[-1]
        if e_h - s_h <= 40:
            events.append(_make_ev(lines, path, "imports", "dts_headers", s_h, e_h, lines[s_h - 1].strip(), eff_band))

    # 2. Brace-balanced node spans (depth 0 & depth 1 hardware blocks)
    depth = 0
    stack: List[Tuple[int, int, str, str]] = []  # (start_line, open_depth, name, sig)
    spans: List[Tuple[int, int, int, str, str]] = []  # (s, e, depth, name, sig)
    in_block_comment = False

    for idx, raw in enumerate(lines, start=1):
        # Strip comments cleanly for brace counting
        clean = raw
        if in_block_comment:
            end_c = clean.find("*/")
            if end_c == -1:
                continue
            clean = clean[end_c + 2 :]
            in_block_comment = False
        while "/*" in clean:
            st_c = clean.find("/*")
            en_c = clean.find("*/", st_c + 2)
            if en_c == -1:
                clean = clean[:st_c]
                in_block_comment = True
                break
            clean = clean[:st_c] + clean[en_c + 2 :]
        if "//" in clean:
            clean = clean[: clean.find("//")]

        opens = clean.count("{")
        closes = clean.count("}")
        if opens > 0:
            m = _DTS_NODE_RX.match(clean)
            if m:
                lbl, node = m.group(1), m.group(2)
                name = f"{lbl}:{node}" if lbl else node
                sig = raw.strip()
                stack.append((idx, depth, name, sig))
        depth += opens - closes
        if depth < 0:
            depth = 0
        while stack and depth <= stack[-1][1]:
            st_ln, st_d, nm, sg = stack.pop()
            spans.append((st_ln, idx, st_d, nm, sg))

    # Emit non-overlapping child nodes (depth 1) when root `/` wraps everything, else top-level (depth 0)
    depth0 = [sp for sp in spans if sp[2] == 0]
    depth1 = [sp for sp in spans if sp[2] == 1]
    chosen = depth1 if (len(depth0) <= 2 and len(depth1) >= 2) else depth0
    for s, e, d, nm, sg in sorted(chosen, key=lambda x: (x[0], x[1])):
        kind = "class" if d == 0 else "method"
        nm_clean = nm.lstrip("&")
        events.append(_make_ev(lines, path, kind, _dedup_id(f"dts:{nm_clean}"[:48], seen), s, e, sg, eff_band))

    return _finalize_disjoint(path, lines, events, "dts", band_override=eff_band)
