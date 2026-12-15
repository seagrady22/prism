"""Skeleton extractors for Tier-84 universal OSS languages (stdlib only):
Aiken Cardano Smart Contracts (`.ak`),
Hare & C3 Modern Systems Languages (`.ha`, `.c3`, `.c3i`),
Delphi / Lazarus Projects & Forms (`.dpr`, `.lpr`, `.dfm`, `.lfm`),
Scheme R7RS Libraries & SML Basis Files (`.sld`, `.mlb`),
and Xonsh / Elvish Next-Gen Shells & Apple String Catalogs (`.xsh`, `.elv`, `.xcstrings`).

Expands Prism v13.1 to 406 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_aiken_skeleton",
    "extract_hare_c3_skeleton",
    "extract_delphi_form_skeleton",
    "extract_r7rs_mlb_skeleton",
    "extract_xonsh_elvish_skeleton",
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
# 1. Aiken Cardano Smart Contracts (.ak)
# =============================================================================

_AK_IMP_RX = re.compile(r"^\s*use\s+\S")
_AK_DECL_RX = re.compile(
    r"^\s*(?:pub\s+)?(?:opaque\s+)?(validator|type|fn|test|bench|const)\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def extract_aiken_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Aiken (`.ak`): `use` imports, `validator`, `type`, `fn`, `test`, `const`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("//"):
            continue
        if _AK_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "ak_uses", _sig_from_line(ln)))
            continue
        md = _AK_DECL_RX.match(ln)
        if md:
            kw, nm = md.group(1), md.group(2)[:28]
            kind = "func" if kw in ("fn", "test", "bench") else ("const" if kw == "const" else "class")
            anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "ak_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. Hare & C3 Modern Systems Languages (.ha, .c3, .c3i)
# =============================================================================

_HC3_IMP_RX = re.compile(r"^\s*(?:use|import|module)\s+\S")
_HC3_DECL_RX = re.compile(
    r"^\s*(?:(?:export|extern|public|private|local|inline)\s+)*(fn|macro|struct|union|enum|bitstruct|fault|interface|type|def|const|let|static)\s+(?:[^\s(]+?\s+)?([@A-Za-z_][A-Za-z0-9_.:]*)"
)


def extract_hare_c3_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Hare & C3 (`.ha`, `.c3`, `.c3i`): `use`/`import`/`module`, `fn`/`macro`, `struct`/`enum`/`interface`/`type`/`def`."""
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
        if not s or s.startswith(("//", "/*", "*", "@")):
            continue
        if brace == 0:
            if _HC3_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "sys_imports", _sig_from_line(ln)))
            else:
                md = _HC3_DECL_RX.match(ln)
                if md:
                    kw, nm = md.group(1), md.group(2).split("(")[0][:26]
                    kind = "func" if kw in ("fn", "macro") else ("const" if kw in ("const", "let", "static", "def") else "class")
                    anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "sys_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "/*", "*", "@"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "/*", "*", "@")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. Delphi / Lazarus Projects & Forms (.dpr, .lpr, .dfm, .lfm)
# =============================================================================

_DFM_OBJ_RX = re.compile(r"^\s{0,4}(?:object|inherited|inline)\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([A-Za-z_][A-Za-z0-9_.]*)", re.I)
_DPR_DECL_RX = re.compile(
    r"^\s*(program|library|package|uses|type|const|var|procedure|function|begin)\b(?:\s+([A-Za-z_][A-Za-z0-9_.]*))?",
    re.I,
)


def extract_delphi_form_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Delphi / Lazarus (`.dpr`, `.lpr`, `.dfm`, `.lfm`): `program`/`uses`/`procedure`/`function` or `object Name: TClass` form hierarchy."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_form = path.lower().endswith((".dfm", ".lfm"))
    anchors: list[tuple[int, str, str, str]] = []
    if is_form:
        for i, ln in enumerate(lines):
            mo = _DFM_OBJ_RX.match(ln)
            if mo:
                anchors.append((i, "class", f"obj:{mo.group(1)[:26]}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(("//", "{", "(*")):
                continue
            md = _DPR_DECL_RX.match(ln)
            if md:
                kw = md.group(1).lower()
                nm = (md.group(2) or kw)[:26]
                if kw in ("program", "library", "package", "uses"):
                    if not anchors or anchors[-1][1] != "imports":
                        anchors.append((i, "imports", f"dpr:{kw}", _sig_from_line(ln)))
                elif kw in ("procedure", "function", "begin"):
                    anchors.append((i, "func", f"{kw}:{nm}", _sig_from_line(ln)))
                else:
                    anchors.append((i, "class" if kw == "type" else "const", f"{kw}:{nm}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="class")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "delphi_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "{", "(*"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "{", "(*")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Scheme R7RS Libraries & Standard ML Basis Files (.sld, .mlb)
# =============================================================================

_SLD_FORM_RX = re.compile(r"^\s*\((define-library|export|import|include|include-ci|begin|cond-expand|define|define-syntax|define-record-type)\b(?:\s+\(?([^\s()]+))?")
_MLB_BLK_RX = re.compile(r"^\s*(local|in|bas|ann|structure|signature|functor)\b(?:\s+([A-Za-z0-9_']+))?")


def extract_r7rs_mlb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Scheme R7RS `.sld` & SML Basis `.mlb`: `define-library`/`export`/`import`/`define` or `local`/`bas`/`ann`/`structure`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_mlb = path.lower().endswith(".mlb")
    anchors: list[tuple[int, str, str, str]] = []
    if is_mlb:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("(*"):
                continue
            mm = _MLB_BLK_RX.match(ln)
            if mm:
                kw, nm = mm.group(1), (mm.group(2) or mm.group(1))[:26]
                kind = "imports" if kw in ("ann", "local") else "class"
                anchors.append((i, kind, f"mlb:{kw}_{nm}" if mm.group(2) else f"mlb:{kw}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(";"):
                continue
            ms = _SLD_FORM_RX.match(ln)
            if ms:
                kw, nm = ms.group(1), (ms.group(2) or kw)[:26]
                if kw in ("import", "export", "include", "include-ci"):
                    anchors.append((i, "imports", f"sld:{kw}", _sig_from_line(ln)))
                elif kw in ("define", "define-syntax"):
                    anchors.append((i, "func", f"{kw}:{nm}", _sig_from_line(ln)))
                else:
                    anchors.append((i, "class", f"{kw}:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "mod_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    pfx = ("(*",) if is_mlb else (";",)
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, pfx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, pfx) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. Xonsh / Elvish Shells & Apple String Catalogs (.xsh, .elv, .xcstrings)
# =============================================================================

_ELV_IMP_RX = re.compile(r"^\s*(?:use|import|from)\s+\S")
_ELV_DECL_RX = re.compile(r"^\s*(?:async\s+)?(fn|def|class)\s+([A-Za-z_][A-Za-z0-9_:-]*)")
_XCS_KEY_RX = re.compile(r'^\s{2,4}"([^"]{1,40})"\s*:\s*\{')


def extract_xonsh_elvish_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Xonsh `.xsh`, Elvish `.elv`, and Apple `.xcstrings` String Catalogs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_xcs = path.lower().endswith(".xcstrings")
    anchors: list[tuple[int, str, str, str]] = []
    if is_xcs:
        for i, ln in enumerate(lines):
            mx = _XCS_KEY_RX.match(ln)
            if mx:
                k = re.sub(r"[^A-Za-z0-9_.-]+", "_", mx.group(1)).strip("_")[:24] or f"str_{i+1}"
                anchors.append((i, "class", f"str:{k}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            if _ELV_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "sh_imports", _sig_from_line(ln)))
                continue
            md = _ELV_DECL_RX.match(ln)
            if md:
                kw, nm = md.group(1), md.group(2)[:28]
                anchors.append((i, "class" if kw == "class" else "func", f"{kw}:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "imports", "sh_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "@"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "@")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
