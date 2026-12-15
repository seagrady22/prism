"""Skeleton extractors for Tier-65 universal OSS languages (stdlib only):
XAML / Avalonia UI Markup (`.xaml`, `.axaml`),
Protocol Buffers Text Format / Prototxt (`.textproto`, `.prototxt`),
Ragel State Machine Compiler (`.rl`),
OpenType Font Feature File (`.fea`),
and Visual Basic / VB.NET (`.vb`, `.bas`).

Expands Prism v11.2 to 311 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_xaml_skeleton",
    "extract_textproto_skeleton",
    "extract_ragel_skeleton",
    "extract_opentype_fea_skeleton",
    "extract_vbnet_skeleton",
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
# 1. XAML / Avalonia UI Markup (.xaml, .axaml)
# =============================================================================

_XAML_SEC_RX = re.compile(
    r"^\s*<([A-Za-z][A-Za-z0-9_.:-]*)\b([^>]*)"
)
_XAML_KEY_RX = re.compile(r'\b(?:x:Key|x:Name|x:Class|Key|Name|TargetType)\s*=\s*"([^"]+)"')
_XAML_MAJOR = frozenset({
    "Style", "ControlTemplate", "DataTemplate", "ResourceDictionary", "Application",
    "Window", "UserControl", "Page", "Grid", "StackPanel", "DockPanel", "Border",
    "Styles", "Templates", "DrawingImage", "GeometryGroup",
})


def extract_xaml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """XAML / Avalonia UI (`.xaml`, `.axaml`): root header + named `Style`/`Template`/`Resource` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        m = _XAML_SEC_RX.match(ln)
        if not m:
            continue
        tag = m.group(1)
        if tag.startswith("/") or tag.startswith("?") or tag.startswith("!"):
            continue
        short = tag.split(":")[-1].split(".")[-1]
        indent = len(ln) - len(ln.lstrip())
        km = _XAML_KEY_RX.search(ln)
        if indent <= 4 and (short in _XAML_MAJOR or km or "." in tag):
            lbl = f"{tag}:{km.group(1)[:28]}" if km else tag
            kind = "class" if short in ("Window", "UserControl", "Page", "Application", "ResourceDictionary", "Style", "ControlTemplate", "DataTemplate") else "const"
            anchors.append((i, kind, lbl[:48], _sig_from_line(ln)))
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
# 2. Protocol Buffers Text Format / Prototxt (.textproto, .prototxt)
# =============================================================================

_TP_BLK_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.\[\]/:-]*)\s*(?::\s*)?([\{<])")
_TP_KV_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:")
_TP_NAME_RX = re.compile(r'^\s*(?:name|id|type|key)\s*:\s*"([^"]+)"')


def extract_textproto_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """TextProto / Prototxt (`.textproto`, `.prototxt`): top-level message blocks & scalar header keys."""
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
        m = _TP_BLK_RX.match(ln)
        if m:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            op, cl = (m.group(2), "}") if m.group(2) == "{" else ("<", ">")
            depth, seen, en = 0, False, i
            sub_name = ""
            for k in range(i, n):
                code = lines[k].split("#", 1)[0]
                if not sub_name and k > i and k <= i + 4:
                    nm = _TP_NAME_RX.match(lines[k])
                    if nm:
                        sub_name = nm.group(1)[:24]
                for ch in code:
                    if ch == op:
                        depth += 1
                        seen = True
                    elif ch == cl and seen:
                        depth -= 1
                        if depth == 0:
                            en = k
                            break
                if seen and depth == 0:
                    break
            else:
                en = n - 1
            lbl = f"{m.group(1)}:{sub_name}" if sub_name else m.group(1)
            _emit_chunked(events, lines, path, st, en, "class", lbl[:48], b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        if _TP_KV_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            j = i + 1
            while j < n and (not lines[j].strip() or (_TP_KV_RX.match(lines[j]) and not _TP_BLK_RX.match(lines[j]))):
                if lines[j].strip():
                    en = j
                j += 1
            _emit_chunked(events, lines, path, st, en, "const", f"fields:{_TP_KV_RX.match(ln).group(1)}", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        i += 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 3. Ragel State Machine Compiler (.rl)
# =============================================================================

_RL_OPEN_RX = re.compile(r"^\s*%%\{")
_RL_MACH_RX = re.compile(r"^\s*(?:%%\s*)?(machine|include|import|access|alphtype|getkey|write)\s+([A-Za-z0-9_.\"-]+)")
_RL_DEF_RX = re.compile(r"^\s*(action\s+[A-Za-z_][A-Za-z0-9_]*|[A-Za-z_][A-Za-z0-9_]*\s*(?::=|=))")


def extract_ragel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ragel (`.rl`): `%%{ machine ... }%%` specs, `action` hooks, state-machine productions, and host code."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _RL_OPEN_RX.match(ln):
            anchors.append((i, "class", "ragel_block", _sig_from_line(ln)))
            continue
        m = _RL_MACH_RX.match(ln)
        if m:
            kw, arg = m.group(1), m.group(2).strip('";')
            kind = "imports" if kw in ("include", "import") else ("class" if kw == "machine" else "const")
            anchors.append((i, kind, f"{kw}:{arg[:32]}", _sig_from_line(ln)))
            continue
        md = _RL_DEF_RX.match(ln)
        if md and not ln.lstrip().startswith(("#", "//", "/*", "*")):
            tok = md.group(1).split()[0]
            if tok == "action":
                nm = md.group(1).split()[1]
                anchors.append((i, "func", f"action:{nm[:32]}", _sig_from_line(ln)))
            else:
                nm = tok.rstrip(":=")
                if nm not in ("if", "for", "while", "return", "switch", "case"):
                    anchors.append((i, "func", f"rule:{nm[:32]}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        pre_en = anchors[0][0] - 1
        while pre_en >= 0 and not lines[pre_en].strip():
            pre_en -= 1
        if pre_en >= 0:
            _emit_chunked(events, lines, path, 0, pre_en, "imports", "host_header", b, _sig_from_line(lines[0]), unique)
            floor = pre_en + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "//", "/*"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "//", "/*")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. OpenType Font Feature File (.fea)
# =============================================================================

_FEA_IMP_RX = re.compile(r"^\s*(include|languagesystem|markClass)\b")
_FEA_BLK_RX = re.compile(r"^\s*(feature|lookup|table|cvParameters|size)\s+([A-Za-z0-9_./-]+)\s*\{")
_FEA_CLS_RX = re.compile(r"^\s*(@[A-Za-z0-9_.-]+)\s*=")


def extract_opentype_fea_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """OpenType Feature File (`.fea`): `languagesystem`/`include`, `@glyphClass`, `feature`/`lookup`/`table` blocks."""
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
        if _FEA_IMP_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            j = i + 1
            while j < n and (not lines[j].strip() or _FEA_IMP_RX.match(lines[j])):
                if _FEA_IMP_RX.match(lines[j]):
                    en = j
                j += 1
            _emit_chunked(events, lines, path, st, en, "imports", "fea_directives", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        mb = _FEA_BLK_RX.match(ln)
        if mb:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            depth, seen, en = 0, False, i
            for k in range(i, n):
                code = lines[k].split("#", 1)[0]
                for ch in code:
                    if ch == "{":
                        depth += 1
                        seen = True
                    elif ch == "}" and seen:
                        depth -= 1
                        if depth == 0:
                            en = k
                            break
                if seen and depth == 0:
                    break
            else:
                en = n - 1
            kind = "class" if mb.group(1) in ("feature", "table") else "func"
            _emit_chunked(events, lines, path, st, en, kind, f"{mb.group(1)}:{mb.group(2)[:32]}", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        mc = _FEA_CLS_RX.match(ln)
        if mc:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            while en < n and ";" not in lines[en].split("#", 1)[0]:
                en += 1
            en = min(en, n - 1)
            _emit_chunked(events, lines, path, st, en, "const", f"class:{mc.group(1)[:32]}", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        i += 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 5. Visual Basic / VB.NET (.vb, .bas)
# =============================================================================

_VB_IMP_RX = re.compile(r"^\s*(?:Imports|Option)\b", re.I)
_VB_TYPE_RX = re.compile(
    r"^\s*(?:(?:Public|Private|Protected|Friend|Partial|MustInherit|NotInheritable|Static)\s+)*(Namespace|Module|Class|Structure|Interface|Enum)\s+([A-Za-z_][A-Za-z0-9_.]*)",
    re.I,
)
_VB_FUNC_RX = re.compile(
    r"^\s*(?:(?:Public|Private|Protected|Friend|Shared|Overrides|Overridable|MustOverride|Overloads|Async|Iterator|ReadOnly|WriteOnly|Default|Shadows)\s+)*(Sub|Function|Property)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.I,
)


def extract_vbnet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Visual Basic / VB.NET (`.vb`, `.bas`): `Imports`/`Option`, `Namespace`/`Module`/`Class`/`Enum`, `Sub`/`Function`/`Property`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    i = 0
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("'"):
            i += 1
            continue
        if _VB_IMP_RX.match(ln):
            st = _attach_prefix_doc(lines, i, 0, ("'",))
            en = i
            j = i + 1
            while j < n and (not lines[j].strip() or _VB_IMP_RX.match(lines[j])):
                if _VB_IMP_RX.match(lines[j]):
                    en = j
                j += 1
            anchors.append((st, "imports", "vb_imports", _sig_from_line(ln)))
            i = en + 1
            continue
        mt = _VB_TYPE_RX.match(ln)
        if mt:
            anchors.append((i, "class", f"{mt.group(1)}:{mt.group(2)[:34]}", _sig_from_line(ln)))
            i += 1
            continue
        mf = _VB_FUNC_RX.match(ln)
        if mf:
            anchors.append((i, "func", f"{mf.group(1)}:{mf.group(2)[:34]}", _sig_from_line(ln)))
            i += 1
            continue
        i += 1
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("'", "<"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("'", "<")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
