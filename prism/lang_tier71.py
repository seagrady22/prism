"""Skeleton extractors for Tier-71 universal OSS languages (stdlib only):
Git / Docker Ignore & Attributes (`.gitignore`, `.gitattributes`, `.dockerignore`),
VBA / VB6 Macros & Forms (`.vba`, `.frm`, `.ctl`),
COLLADA / VRML / X3D 3D Scene Graphs (`.dae`, `.wrl`, `.x3d`),
RFC iCalendar / vCard / LDAP LDIF (`.ics`, `.vcf`, `.ldif`),
and PowerShell Data Manifests (`.psd1`).

Expands Prism v11.8 to 341 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_git_rules_skeleton",
    "extract_vba_form_skeleton",
    "extract_scene3d_skeleton",
    "extract_rfc_pim_ldif_skeleton",
    "extract_psd1_skeleton",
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
# 1. Git / Docker Ignore & Attributes (.gitignore, .gitattributes, .dockerignore)
# =============================================================================

_GIT_SEC_RX = re.compile(r"^\s*#+\s*(.+?)\s*#*$")


def extract_git_rules_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Git/Docker rules (`.gitignore`, `.gitattributes`, `.dockerignore`): `#` section blocks and pattern rules."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    i = 0
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith("#"):
            # Start of comment block — treat as section header if preceded by blank line or BOF
            if i == 0 or not lines[i - 1].strip():
                m = _GIT_SEC_RX.match(s)
                raw_lbl = (m.group(1) if m else "rules").strip()
                lbl = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_lbl).strip("_")[:28] or "rules"
                kind = "imports" if not anchors else "const"
                anchors.append((i, kind, f"sec:{lbl}", _sig_from_line(s)))
            while i < n and lines[i].strip().startswith("#"):
                i += 1
            continue
        if not anchors:
            anchors.append((i, "const", "rules", _sig_from_line(s)))
        i += 1
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = max(floor, idx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = nxt - 1
        while en > st and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. VBA / VB6 Macros & Forms (.vba, .frm, .ctl)
# =============================================================================

_VBA_HDR_RX = re.compile(r"^\s*(?:VERSION\s+\d|Option\s+\w+|Attribute\s+VB_|(?:Public|Private)\s+Declare\b)", re.I)
_VBA_BEGIN_RX = re.compile(r"^\s*Begin\s+([A-Za-z0-9_.]+)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_VBA_TYPE_RX = re.compile(r"^\s*(?:(?:Public|Private)\s+)?(Type|Enum)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_VBA_PROC_RX = re.compile(
    r"^\s*(?:(?:Public|Private|Friend|Static)\s+)*(Sub|Function|Property\s+(?:Get|Let|Set))\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.I,
)


def extract_vba_form_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """VBA / VB6 (`.vba`, `.frm`, `.ctl`): `VERSION`/`Option`/`Attribute`/`Declare`, `Begin` controls, `Type`/`Enum`, `Sub`/`Function`/`Property`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    begin_depth = 0
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("'") or s.lower().startswith("rem "):
            continue
        if begin_depth > 0:
            if _VBA_BEGIN_RX.match(ln):
                begin_depth += 1
            elif s.lower() == "end":
                begin_depth -= 1
            continue
        mb = _VBA_BEGIN_RX.match(ln)
        if mb:
            anchors.append((i, "class", f"form:{mb.group(2)[:28]}", _sig_from_line(ln)))
            begin_depth = 1
            continue
        if _VBA_HDR_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "vba_header", _sig_from_line(ln)))
            continue
        mt = _VBA_TYPE_RX.match(ln)
        if mt:
            anchors.append((i, "class", f"{mt.group(1).lower()}:{mt.group(2)[:28]}", _sig_from_line(ln)))
            continue
        mp = _VBA_PROC_RX.match(ln)
        if mp:
            kw = re.sub(r"\s+", "_", mp.group(1).lower())
            anchors.append((i, "func", f"{kw}:{mp.group(2)[:30]}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            if en_pre >= first_c and all(not lines[k].strip() or lines[k].lstrip().startswith(("'", "REM ", "Rem ")) for k in range(first_c, en_pre + 1)):
                _emit_chunked(events, lines, path, first_c, en_pre, "doc", "vba_doc", b, _sig_from_line(lines[first_c]), unique)
                floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("'", "REM ", "Rem "))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("'", "REM ", "Rem ")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. COLLADA / VRML / X3D 3D Scene Graphs (.dae, .wrl, .x3d)
# =============================================================================

_XML3D_ROOT_RX = re.compile(r"^\s*<\?xml|^\s*<(COLLADA|X3D|asset|head)\b", re.I)
_XML3D_SEC_RX = re.compile(
    r'^\s*<(library_[a-z_]+|geometry|material|effect|visual_scene|scene|Scene|Transform|Group|Shape|ProtoDeclare)\b(?:\s+[^>]*?(?:id|name|DEF)="([^"]+)")?',
    re.I,
)
_VRML_DEF_RX = re.compile(r"^\s*(?:DEF\s+([A-Za-z0-9_.-]+)\s+([A-Za-z_][A-Za-z0-9_]*)|(?:EXTERN)?PROTO\s+([A-Za-z0-9_.-]+)|([A-Z][A-Za-z0-9_]*)\s*\{)")


def extract_scene3d_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """3D Scene Graphs (`.dae`, `.x3d`, `.wrl`): COLLADA/X3D libraries & geometry nodes, or VRML `DEF`/`PROTO` blocks (chunked <=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_vrml = path.lower().endswith(".wrl") or any(ln.lstrip().startswith("#VRML") for ln in lines[:5])
    anchors: list[tuple[int, str, str, str]] = []
    if is_vrml:
        brace = 0
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("#"):
                if i == 0 and s.startswith("#VRML"):
                    anchors.append((i, "imports", "vrml_header", _sig_from_line(s)))
                continue
            if brace == 0:
                m = _VRML_DEF_RX.match(ln)
                if m:
                    nm = m.group(1) or m.group(3) or m.group(4) or "node"
                    anchors.append((i, "class", f"node:{nm[:30]}", _sig_from_line(ln)))
            stripped = re.sub(r'"(?:\\.|[^"\\])*"', '""', s.split("#", 1)[0])
            brace = max(0, brace + stripped.count("{") - stripped.count("}"))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s:
                continue
            if _XML3D_ROOT_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "scene3d_header", _sig_from_line(ln)))
                continue
            ms = _XML3D_SEC_RX.match(ln)
            if ms:
                tag, ident = ms.group(1), ms.group(2) or ""
                lbl = f"{tag}:{ident[:24]}" if ident else tag
                anchors.append((i, "class", lbl[:34], _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "<!--"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "<!--")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. RFC iCalendar / vCard / LDAP LDIF (.ics, .vcf, .ldif)
# =============================================================================

_PIM_BEGIN_RX = re.compile(r"^\s*BEGIN:(VCALENDAR|VEVENT|VTODO|VJOURNAL|VTIMEZONE|VALARM|VCARD)\b", re.I)
_PIM_TITLE_RX = re.compile(r"^\s*(?:SUMMARY|FN|TZID|PRODID)(?:;[^:]*)?:(.+)$", re.I)
_LDIF_DN_RX = re.compile(r"^\s*dn:{1,2}\s*(.+)$", re.I)
_LDIF_HDR_RX = re.compile(r"^\s*version:\s*\d+", re.I)


def extract_rfc_pim_ldif_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """RFC iCalendar / vCard / LDIF (`.ics`, `.vcf`, `.ldif`): `BEGIN:VEVENT`/`VCARD` or LDAP `dn:` records (chunked <=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_ldif = path.lower().endswith(".ldif")
    anchors: list[tuple[int, str, str, str]] = []
    if is_ldif:
        for i, ln in enumerate(lines):
            if _LDIF_HDR_RX.match(ln):
                if not anchors:
                    anchors.append((i, "imports", "ldif_header", _sig_from_line(ln)))
                continue
            md = _LDIF_DN_RX.match(ln)
            if md:
                rdn = md.group(1).split(",", 1)[0].strip()[:30]
                anchors.append((i, "class", f"dn:{rdn}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            mb = _PIM_BEGIN_RX.match(ln)
            if mb:
                tag = mb.group(1).upper()
                kind = "imports" if tag == "VCALENDAR" else "class"
                title = ""
                for k in range(i + 1, min(n, i + 12)):
                    mt = _PIM_TITLE_RX.match(lines[k])
                    if mt:
                        title = mt.group(1).strip()[:28]
                        break
                    if lines[k].strip().upper().startswith("END:"):
                        break
                lbl = f"{tag}:{title}" if title else tag
                sig = f"BEGIN:{tag} ({title})" if title else _sig_from_line(ln)
                anchors.append((i, kind, re.sub(r"\s+", "_", lbl)[:34], _sig_from_line(sig)))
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
# 5. PowerShell Data Manifests (.psd1)
# =============================================================================

_PSD_KV_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*|'[^']+'|\"[^\"]+\")\s*=\s*(.*)$")


def extract_psd1_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """PowerShell Data Manifest (`.psd1`): leading header comments + top-level hashtable keys and nested `@{...}` sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    # Find opening @{ of root hashtable
    root_i = -1
    for i, ln in enumerate(lines):
        if "@{" in ln.split("#", 1)[0]:
            root_i = i
            break
    if root_i < 0:
        return _fallback_doc_event(lines, path, b, unique)
    events.append(_mk(lines, path, 0, root_i, "imports", unique("psd1_manifest", 1), b, _sig_from_line(lines[0].strip() or lines[root_i])))
    floor = root_i + 1
    depth = 1
    i = root_i + 1
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        code = re.sub(r"'(?:''|[^'])*'|\"(?:`\"|[^\"])*\"", '""', ln.split("#", 1)[0])
        if depth == 1:
            m = _PSD_KV_RX.match(ln)
            if m:
                key = m.group(1).strip("'\"")[:28]
                # Attach all leading comment/template-stub lines back to floor (New-ModuleManifest)
                st = i
                k_prev = i - 1
                while k_prev >= floor:
                    ps = lines[k_prev].strip()
                    if not ps or ps.startswith("#"):
                        if ps.startswith("#"):
                            st = k_prev
                        k_prev -= 1
                        continue
                    break
                d_inner = code.count("{") + code.count("(") - code.count("}") - code.count(")")
                en = i
                k = i + 1
                while k < n and d_inner > 0:
                    ck = re.sub(r"'(?:''|[^'])*'|\"(?:`\"|[^\"])*\"", '""', lines[k].split("#", 1)[0])
                    d_inner += ck.count("{") + ck.count("(") - ck.count("}") - ck.count(")")
                    en = k
                    k += 1
                kind = "class" if "@{" in m.group(2) else "const"
                _emit_chunked(events, lines, path, st, en, kind, f"key:{key}", b, _sig_from_line(ln), unique)
                floor = en + 1
                i = en + 1
                continue
        depth += code.count("{") - code.count("}")
        if depth <= 0:
            if i >= floor:
                events.append(_mk(lines, path, floor, n - 1, "doc", unique("psd1_close", floor + 1), b, _sig_from_line(s)))
            break
        i += 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)
