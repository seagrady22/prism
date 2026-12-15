"""Skeleton extractors for Tier-78 universal OSS languages (stdlib only):
GNU / NMake Makefiles (`.mak`),
Apple Entitlements XML (`.entitlements`, `.xcent`),
WebAssembly Spec Test Scripts (`.wast`),
Windows MIDL / ODL COM/RPC IDLs (`.midl`, `.odl`),
and JS/Python Tooling RC (`.eslintrc`, `.prettierrc`, `.babelrc`, `.coveragerc`).

Expands Prism v12.5 to 376 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_mak_skeleton",
    "extract_entitlements_skeleton",
    "extract_wast_skeleton",
    "extract_midl_odl_skeleton",
    "extract_devrc_skeleton",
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
# 1. GNU / NMake Makefiles (.mak)
# =============================================================================

_MAK_INC_RX = re.compile(r"^\s*(?:-?include|!INCLUDE|!IF|!IFNDEF|ifeq|ifdef|ifndef)\b", re.I)
_MAK_VAR_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*(?::=|\?=|\+=|=)")
_MAK_TGT_RX = re.compile(r"^([A-Za-z0-9_./$()%+-]+)\s*:(?!=)")


def extract_mak_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GNU/NMake `.mak`: `include`/conditionals, variable blocks, and build targets."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if not ln.strip() or ln.lstrip().startswith("#") or ln.startswith("\t"):
            continue
        if _MAK_INC_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "mak_defs", _sig_from_line(ln)))
            continue
        mv = _MAK_VAR_RX.match(ln)
        if mv:
            if not anchors or anchors[-1][1] != "const":
                anchors.append((i, "const", f"var:{mv.group(1)[:26]}", _sig_from_line(ln)))
            continue
        mt = _MAK_TGT_RX.match(ln)
        if mt:
            tgt = mt.group(1)[:28]
            anchors.append((i, "func", f"tgt:{tgt}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "mak_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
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
# 2. Apple Entitlements XML (.entitlements, .xcent)
# =============================================================================

_ENT_HDR_RX = re.compile(r"^\s*<\?xml|^\s*<!DOCTYPE|^\s*<plist\b", re.I)
_ENT_KEY_RX = re.compile(r"^\s*<key>([^<]+)</key>")


def extract_entitlements_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Apple Entitlements (`.entitlements`, `.xcent`): plist header + `<key>com.apple.*</key>` capability entries."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _ENT_HDR_RX.match(ln):
            if not anchors:
                anchors.append((i, "imports", "plist_header", _sig_from_line(ln)))
            continue
        mk = _ENT_KEY_RX.match(ln)
        if mk:
            k = mk.group(1).strip()
            short = k.split(".")[-1][:28] if "." in k else k[:28]
            anchors.append((i, "const", f"ent:{short}", _sig_from_line(ln)))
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
# 3. WebAssembly Spec Test Scripts (.wast)
# =============================================================================

_WAST_TOP_RX = re.compile(r"^\s*\((module|register|invoke|assert_[a-z_]+)\b(?:\s+\"([^\"]+)\"|\s+(\$[A-Za-z0-9_.-]+))?")


def extract_wast_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """WebAssembly Spec Test (`.wast`): top-level `(module ...)`, `(register ...)`, and grouped `(assert_* ...)` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    depth = 0
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(";;"):
            continue
        if depth == 0:
            m = _WAST_TOP_RX.match(ln)
            if m:
                kw = m.group(1)
                nm = (m.group(2) or m.group(3) or "")[:24]
                if kw == "module":
                    anchors.append((i, "class", f"module:{nm}" if nm else "module", _sig_from_line(ln)))
                elif kw == "register":
                    anchors.append((i, "imports", f"register:{nm}" if nm else "register", _sig_from_line(ln)))
                else:
                    # Coalesce consecutive assert_* runs into chunked groups
                    if not anchors or anchors[-1][1] != "func":
                        anchors.append((i, "func", f"{kw}:{nm}" if nm else kw, _sig_from_line(ln)))
        code = re.sub(r'"(?:\\.|[^"\\])*"', '""', s.split(";;", 1)[0])
        depth = max(0, depth + code.count("(") - code.count(")"))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "wast_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, (";;",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, (";;",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Windows MIDL / ODL COM/RPC IDLs (.midl, .odl)
# =============================================================================

_MIDL_IMP_RX = re.compile(r"^\s*(?:import|importlib|cpp_quote|#include|#define)\b")
_MIDL_DECL_RX = re.compile(r"^\s*(?:typedef\s+)?(interface|dispinterface|coclass|library|module|struct|enum|union)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_midl_odl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Windows MIDL / ODL (`.midl`, `.odl`): `import`/`cpp_quote`, `[uuid]` `interface`/`dispinterface`/`coclass`/`library`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    brace = 0
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "*")):
            continue
        if brace == 0:
            if _MIDL_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "midl_imports", _sig_from_line(ln)))
            else:
                md = _MIDL_DECL_RX.match(ln)
                if md and not s.endswith(";"):
                    anchors.append((i, "class", f"{md.group(1)}:{md.group(2)[:26]}", _sig_from_line(ln)))
        code = re.sub(r'"(?:\\.|[^"\\])*"', '""', s.split("//", 1)[0])
        brace = max(0, brace + code.count("{") - code.count("}"))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "midl_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "/*", "*", "["))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "/*", "*", "[")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. JS / Python Tooling RC (.eslintrc, .prettierrc, .babelrc, .coveragerc)
# =============================================================================

_DEVRC_INI_RX = re.compile(r"^\s*\[\s*([^\]]+?)\s*\]\s*(?:[#;].*)?$")
_DEVRC_JSON_KEY_RX = re.compile(r'^\s{1,4}"([A-Za-z0-9_.$@/-]+)"\s*:')
_DEVRC_YAML_KEY_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:")


def extract_devrc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Tooling RC (`.eslintrc`, `.prettierrc`, `.babelrc`, `.coveragerc`): INI `[section]`, JSON top-level keys, or YAML keys."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    # Check INI first (.coveragerc)
    for i, ln in enumerate(lines):
        mi = _DEVRC_INI_RX.match(ln)
        if mi:
            sec = re.sub(r"[^A-Za-z0-9_.:-]+", "_", mi.group(1).strip())[:28]
            anchors.append((i, "imports" if not anchors else "class", f"sec:{sec}", _sig_from_line(ln)))
    if not anchors:
        # JSON object keys at depth 1
        depth = 0
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(("//", "#")):
                continue
            if depth == 1:
                mj = _DEVRC_JSON_KEY_RX.match(ln)
                if mj:
                    k = mj.group(1)[:28]
                    anchors.append((i, "imports" if k in ("extends", "plugins", "presets") else "const", f"rc:{k}", _sig_from_line(ln)))
            code = re.sub(r'"(?:\\.|[^"\\])*"', '""', s.split("//", 1)[0])
            depth = max(0, depth + code.count("{") + code.count("[") - code.count("}") - code.count("]"))
    if not anchors:
        for i, ln in enumerate(lines):
            my = _DEVRC_YAML_KEY_RX.match(ln)
            if my:
                k = my.group(1)[:28]
                anchors.append((i, "imports" if k in ("extends", "plugins", "presets") else "const", f"rc:{k}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "imports", "rc_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "//", ";"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "//", ";")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
