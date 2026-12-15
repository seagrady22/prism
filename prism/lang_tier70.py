"""Skeleton extractors for Tier-70 universal OSS languages (stdlib only):
Java Properties Resource Bundles (`.properties`),
Android Soong Blueprints (`.bp`),
Gentoo Ebuild / Arch PKGBUILD (`.ebuild`, `PKGBUILD`),
Wavefront 3D Geometry & Materials (`.obj`, `.mtl`),
and NASM / YASM x86 Assembly (`.nasm`).

Expands Prism v11.7 to 336 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_properties_skeleton",
    "extract_soong_bp_skeleton",
    "extract_ebuild_pkgbuild_skeleton",
    "extract_wavefront_obj_skeleton",
    "extract_nasm_skeleton",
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
# 1. Java Properties Resource Bundles (.properties)
# =============================================================================

_PROP_KV_RX = re.compile(r"^\s*([A-Za-z0-9_.\-/]+)\s*[=:]")


def extract_properties_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Java `.properties`: leading comment banner + prefix-grouped key=value configuration sections (chunked <=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    i = 0
    # Leading comment header
    hdr_en = -1
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith(("#", "!")):
            hdr_en = i
            i += 1
            continue
        break
    floor = 0
    if hdr_en >= 0:
        first_c = next((k for k in range(hdr_en + 1) if lines[k].strip()), 0)
        _emit_chunked(events, lines, path, first_c, hdr_en, "imports", "properties_header", b, _sig_from_line(lines[first_c]), unique)
        floor = hdr_en + 1
    # Group key-value entries by leading dotted prefix or contiguous comment-separated blocks
    anchors: list[tuple[int, str, str]] = []
    cur_pfx = ""
    j = floor
    while j < n:
        s = lines[j].strip()
        if not s or s.startswith(("#", "!")):
            j += 1
            continue
        m = _PROP_KV_RX.match(lines[j])
        if m:
            key = m.group(1)
            pfx = key.split(".", 1)[0][:28]
            if not anchors or pfx != cur_pfx:
                anchors.append((j, pfx, _sig_from_line(lines[j])))
                cur_pfx = pfx
        # Skip multiline backslash continuations
        while j < n and lines[j].rstrip().endswith("\\"):
            j += 1
        j += 1
    if not anchors:
        return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)
    for ai, (idx, pfx, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "!"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "!")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, "const", f"prop:{pfx}", b, sig, unique)
        floor = en + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 2. Android Soong Build Blueprints (.bp)
# =============================================================================

_BP_MOD_RX = re.compile(r"^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\{")
_BP_ASSIGN_RX = re.compile(r"^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*(\+?=)\s*(.*)$")
_BP_NAME_RX = re.compile(r'^\s*name\s*:\s*"([^"]+)"')


def extract_soong_bp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Android Soong Blueprint (`.bp`): `package`/`cc_library`/`java_library` module blocks and top-level bindings."""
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
        if not s or s.startswith(("//", "/*", "*")):
            i += 1
            continue
        mm = _BP_MOD_RX.match(ln)
        if mm:
            mtype = mm.group(1)
            st = _attach_prefix_doc(lines, i, floor, ("//", "/*", "*"))
            depth = 0
            en = i
            mname = ""
            for k in range(i, n):
                stripped = re.sub(r'"(?:\\.|[^"\\])*"', '""', lines[k].split("//", 1)[0])
                depth += stripped.count("{") - stripped.count("}")
                if not mname and k > i and k <= i + 8:
                    mn = _BP_NAME_RX.match(lines[k])
                    if mn:
                        mname = mn.group(1)
                en = k
                if depth <= 0:
                    break
            kind = "imports" if mtype in ("package", "license") else "class"
            lbl = f"{mtype}:{mname[:28]}" if mname else mtype
            sig = f'{mtype} {{ name: "{mname}" }}' if mname else _sig_from_line(ln)
            _emit_chunked(events, lines, path, st, en, kind, lbl, b, _sig_from_line(sig), unique)
            floor = en + 1
            i = en + 1
            continue
        ma = _BP_ASSIGN_RX.match(ln)
        if ma:
            vname = ma.group(1)
            st = _attach_prefix_doc(lines, i, floor, ("//", "/*", "*"))
            depth = 0
            en = i
            for k in range(i, n):
                stripped = re.sub(r'"(?:\\.|[^"\\])*"', '""', lines[k].split("//", 1)[0])
                depth += stripped.count("[") + stripped.count("{") - stripped.count("]") - stripped.count("}")
                en = k
                if depth <= 0:
                    break
            kind = "imports" if vname in ("subdirs", "optional_subdirs", "build") else "const"
            _emit_chunked(events, lines, path, st, en, kind, f"bp:{vname[:30]}", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        i += 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 3. Gentoo Ebuild / Arch PKGBUILD (.ebuild, PKGBUILD)
# =============================================================================

_EB_INH_RX = re.compile(r"^\s*(EAPI\s*=|inherit\s+|pkgname\s*=|pkgbase\s*=)")
_EB_FN_RX = re.compile(r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_-]*)\s*\(\s*\)\s*\{?")
_EB_VAR_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\+?=")


def extract_ebuild_pkgbuild_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Gentoo `.ebuild` / Arch `PKGBUILD`: metadata header (`EAPI`/`inherit`/`pkgname`), array vars, and phase functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    # Find first phase function or metadata block
    first_meta = -1
    i = 0
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        mf = _EB_FN_RX.match(ln)
        if mf:
            fn = mf.group(1)
            anchors.append((i, "func", f"phase:{fn[:32]}", _sig_from_line(ln)))
            # Advance to closing `}` at column 0 if multiline
            if "{" in ln and "}" not in ln:
                j = i + 1
                while j < n and not lines[j].startswith("}"):
                    j += 1
                i = j + 1
            else:
                i += 1
            continue
        if first_meta < 0 and (_EB_INH_RX.match(ln) or _EB_VAR_RX.match(ln)):
            first_meta = i
            anchors.append((i, "imports", "pkg_meta", _sig_from_line(ln)))
        i += 1
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Wavefront 3D Geometry & Materials (.obj, .mtl)
# =============================================================================

_OBJ_HDR_RX = re.compile(r"^\s*(mtllib)\s+(\S+)")
_OBJ_SEC_RX = re.compile(r"^\s*(newmtl|o|g|usemtl)\s+(.+)$")


def extract_wavefront_obj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Wavefront 3D (`.obj`, `.mtl`): `mtllib`, `o`/`g` mesh groups, `newmtl`/`usemtl` material sections (chunked <=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        mh = _OBJ_HDR_RX.match(ln)
        if mh:
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", f"mtllib:{mh.group(2)[:28]}", _sig_from_line(ln)))
            continue
        ms = _OBJ_SEC_RX.match(ln)
        if ms:
            kw, nm = ms.group(1), ms.group(2).strip().split()[0][:28]
            kind = "class" if kw in ("newmtl", "o", "g") else "const"
            anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. NASM / YASM x86 Assembly (.nasm)
# =============================================================================

_NASM_IMP_RX = re.compile(r"^\s*(%(?:include|define|idefine|assign|use|ifdef|ifndef)|extern|global|bits|default|cpu)\b", re.I)
_NASM_SEC_RX = re.compile(r"^\s*(?:section|segment)\s+(\S+)", re.I)
_NASM_MAC_RX = re.compile(r"^\s*%(?:i?macro)\s+([A-Za-z_.$?][A-Za-z0-9_.$?]*)", re.I)
_NASM_LBL_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*(?:\([^)]+\))?)\s*:")


def extract_nasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """NASM / YASM Assembly (`.nasm`): `%include`/`global`/`extern`, `section`, `%macro`, and top-level procedure labels."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    in_macro = False
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(";"):
            continue
        if in_macro:
            if s.lower().startswith("%endmacro"):
                in_macro = False
            continue
        mm = _NASM_MAC_RX.match(ln)
        if mm:
            anchors.append((i, "func", f"macro:{mm.group(1)[:30]}", _sig_from_line(ln)))
            in_macro = True
            continue
        ms = _NASM_SEC_RX.match(ln)
        if ms:
            anchors.append((i, "class", f"section:{ms.group(1)[:30]}", _sig_from_line(ln)))
            continue
        if _NASM_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "nasm_defs", _sig_from_line(ln)))
            continue
        ml = _NASM_LBL_RX.match(ln)
        if ml and not ml.group(1).startswith("."):
            anchors.append((i, "func", f"lbl:{ml.group(1)[:32]}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            pre_en = anchors[0][0] - 1
            while pre_en > first_c and not lines[pre_en].strip():
                pre_en -= 1
            if pre_en >= first_c and all(not lines[k].strip() or lines[k].lstrip().startswith(";") for k in range(first_c, pre_en + 1)):
                _emit_chunked(events, lines, path, first_c, pre_en, "doc", "nasm_header", b, _sig_from_line(lines[first_c]), unique)
                floor = pre_en + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, (";",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, (";",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
