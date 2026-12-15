"""Skeleton extractors for Tier-67 universal OSS languages (stdlib only):
Apache / Unix Server Config (`.conf`, `.htaccess`),
EditorConfig (`.editorconfig`),
.NET XML Resource File (`.resx`),
Apple Interface Builder XML (`.xib`, `.storyboard`),
and FPGA Pin/Timing Constraints (`.ucf`, `.qsf`, `.lpf`).

Expands Prism v11.4 to 321 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_server_conf_skeleton",
    "extract_editorconfig_skeleton",
    "extract_resx_skeleton",
    "extract_apple_ib_skeleton",
    "extract_fpga_constraints_skeleton",
]


def _emit_chunked(
    events: list[SkeletonEvent],
    lines: Sequence[str],
    path: str,
    st: int,
    en: int,
    kind: str,
    base_lbl: str,
    band: str,
    sig: str,
    unique,
) -> None:
    if en - st + 1 <= 180:
        events.append(_mk(lines, path, st, en, kind, unique(base_lbl, st + 1), band, sig))
        return
    cur, part = st, 1
    while cur <= en:
        ce = min(en, cur + 139)
        csig = sig if part == 1 else _sig_from_line(lines[cur].strip() or base_lbl)
        events.append(_mk(lines, path, cur, ce, kind, unique(f"{base_lbl}_p{part}", cur + 1), band, csig))
        cur = ce + 1
        part += 1


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    events: list[SkeletonEvent] = []
    if n:
        sig = next((ln.strip() for ln in lines if ln.strip()), "")
        if sig:
            _emit_chunked(events, lines, path, 0, n - 1, kind, "file_doc", band, _sig_from_line(sig), unique)
    return tuple(events)


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            break
        if any(s.startswith(p) for p in prefixes):
            st = k
            k -= 1
            continue
        break
    return st


# =============================================================================
# 1. Apache / Unix Server Config (.conf, .htaccess)
# =============================================================================

_CONF_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_CONF_XML_RX = re.compile(r"^\s*<([A-Za-z][A-Za-z0-9_-]*)\b([^>]*)>")
_CONF_BLK_RX = re.compile(r"^([A-Za-z0-9_./:-][^{#;]*?)\{\s*(?:#.*)?$")
_CONF_IMP_RX = re.compile(r"^\s*(?:include|Include|IncludeOptional|LoadModule|RewriteEngine)\b")


def extract_server_conf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Apache / Unix Server Config (`.conf`, `.htaccess`): `[section]`, `<VirtualHost>`/`<IfModule>`, `{ ... }` blocks, and directives."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith(";"):
            continue
        ms = _CONF_SEC_RX.match(ln)
        if ms:
            anchors.append((i, "class", f"sec:{ms.group(1).strip()[:36]}", _sig_from_line(ln)))
            continue
        mx = _CONF_XML_RX.match(ln)
        if mx and not s.startswith("</"):
            tag, arg = mx.group(1), mx.group(2).strip()[:24]
            lbl = f"{tag}:{arg}" if arg else tag
            anchors.append((i, "class", re.sub(r"[^A-Za-z0-9_.:/-]+", "_", lbl)[:44], _sig_from_line(ln)))
            continue
        mb = _CONF_BLK_RX.match(ln)
        if mb:
            lbl = re.sub(r"[^A-Za-z0-9_.:/-]+", "_", mb.group(1).strip()).strip("_")[:40] or "block"
            anchors.append((i, "class", lbl, _sig_from_line(ln)))
            continue
        if _CONF_IMP_RX.match(ln) and (not anchors or anchors[-1][1] != "imports"):
            anchors.append((i, "imports", "conf_includes", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        pre_en = _attach_prefix_doc(lines, anchors[0][0], 0, ("#", ";")) - 1
        while pre_en >= 0 and not lines[pre_en].strip():
            pre_en -= 1
        if pre_en >= 0:
            psig = next((lines[k].strip() for k in range(pre_en + 1) if lines[k].strip()), lines[0])
            _emit_chunked(events, lines, path, 0, pre_en, "const", "conf_global", b, _sig_from_line(psig), unique)
            floor = pre_en + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", ";"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", ";")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. EditorConfig (.editorconfig)
# =============================================================================

_EC_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]\s*$")


def extract_editorconfig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """EditorConfig (`.editorconfig`): `root = true` preamble and `[glob]` pattern sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors = [(i, m.group(1).strip()) for i, ln in enumerate(lines) if (m := _EC_SEC_RX.match(ln))]
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        pre_en = _attach_prefix_doc(lines, anchors[0][0], 0, ("#", ";")) - 1
        while pre_en >= 0 and not lines[pre_en].strip():
            pre_en -= 1
        if pre_en >= 0:
            psig = next((lines[k].strip() for k in range(pre_en + 1) if lines[k].strip()), lines[0])
            _emit_chunked(events, lines, path, 0, pre_en, "imports", "editorconfig_root", b, _sig_from_line(psig), unique)
            floor = pre_en + 1
    for ai, (idx, glob) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", ";"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", ";")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        clean = re.sub(r"[^A-Za-z0-9_.*-]+", "_", glob).strip("_")[:40] or "glob"
        _emit_chunked(events, lines, path, st, en, "class", f"glob:{clean}", b, _sig_from_line(lines[idx]), unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. .NET XML Resource File (.resx)
# =============================================================================

_RESX_TAG_RX = re.compile(r"^\s*<(xsd:schema|resheader|assembly|metadata|data)\b([^>]*)")
_RESX_NAME_RX = re.compile(r'\bname\s*=\s*"([^"]+)"')


def extract_resx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """.NET ResX XML (`.resx`): `<xsd:schema>`, `<resheader>`, `<assembly>`, and chunked `<data name=...>` entries."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        m = _RESX_TAG_RX.match(ln)
        if not m:
            continue
        tag, attrs = m.group(1), m.group(2)
        nm = _RESX_NAME_RX.search(attrs)
        lbl = f"{tag}:{nm.group(1)[:32]}" if nm else tag
        kind = "imports" if tag in ("xsd:schema", "resheader", "assembly") else "const"
        anchors.append((i, kind, lbl, _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    # Group consecutive <data> or <resheader> entries into <= 80-line chunks to stay compact
    ai = 0
    while ai < len(anchors):
        idx, kind, lbl, sig = anchors[ai]
        st = _attach_prefix_doc(lines, idx, floor, ("<!--",))
        aj = ai
        while aj + 1 < len(anchors) and anchors[aj + 1][1] == kind and (anchors[aj + 1][0] - st) < 90:
            aj += 1
        nxt = anchors[aj + 1][0] if aj + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("<!--",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en >= st:
            _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
            floor = en + 1
        ai = aj + 1
    return tuple(events)


# =============================================================================
# 4. Apple Interface Builder XML (.xib, .storyboard)
# =============================================================================

_IB_TAG_RX = re.compile(
    r"^\s*<(document|dependencies|scenes|scene|objects|viewController|windowController|navigationController|tabBarController|tableViewController|collectionViewController|view|window|menu|resources)\b([^>]*)"
)
_IB_ATTR_RX = re.compile(r'\b(?:customClass|sceneID|storyboardIdentifier|id|title)\s*=\s*"([^"]+)"')


def extract_apple_ib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Apple Interface Builder XML (`.xib`, `.storyboard`): `<dependencies>`, `<scene>`, controllers, views, and `<resources>`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        m = _IB_TAG_RX.match(ln)
        if not m:
            continue
        indent = len(ln) - len(ln.lstrip())
        tag, attrs = m.group(1), m.group(2)
        if indent > 16 and tag in ("view", "menu"):
            continue
        am = _IB_ATTR_RX.search(attrs)
        lbl = f"{tag}:{am.group(1)[:28]}" if am else tag
        kind = "imports" if tag in ("document", "dependencies") else ("class" if "Controller" in tag or tag in ("scene", "window") else "const")
        anchors.append((i, kind, lbl, _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("<!--",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("<!--",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. FPGA Pin / Timing Constraints (.ucf, .qsf, .lpf)
# =============================================================================

_FPGA_CMD_RX = re.compile(
    r"^\s*(NET|INST|TIMESPEC|PIN|CONFIG|set_global_assignment|set_location_assignment|set_instance_assignment|set_parameter|LOCATE|IOBUF|FREQUENCY|BLOCK|USE|SYSCONFIG|RVL_ALIAS)\b",
    re.I,
)


def extract_fpga_constraints_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """FPGA Constraints (`.ucf`, `.qsf`, `.lpf`): Xilinx UCF, Intel Quartus QSF, and Lattice LPF pin/clock/timing rules."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        m = _FPGA_CMD_RX.match(ln)
        if not m:
            i += 1
            continue
        if not events and i > 0:
            pre_en = _attach_prefix_doc(lines, i, 0, ("#",)) - 1
            while pre_en >= 0 and not lines[pre_en].strip():
                pre_en -= 1
            if pre_en >= 0:
                psig = next((lines[k].strip() for k in range(pre_en + 1) if lines[k].strip()), lines[0])
                _emit_chunked(events, lines, path, 0, pre_en, "doc", "fpga_header", b, _sig_from_line(psig), unique)
                floor = pre_en + 1
        cmd = m.group(1).upper()
        st = _attach_prefix_doc(lines, i, floor, ("#",))
        en = i
        j = i + 1
        while j < n and (en - st) < 80:
            js = lines[j].strip()
            if not js or js.startswith("#"):
                j += 1
                continue
            mj = _FPGA_CMD_RX.match(lines[j])
            if mj and mj.group(1).upper() == cmd:
                en = j
                j += 1
                continue
            break
        kind = "imports" if cmd in ("CONFIG", "SYSCONFIG", "SET_GLOBAL_ASSIGNMENT") else ("func" if cmd in ("TIMESPEC", "FREQUENCY") else "const")
        _emit_chunked(events, lines, path, st, en, kind, f"fpga:{cmd.lower()}", b, _sig_from_line(ln), unique)
        floor = en + 1
        i = en + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)
