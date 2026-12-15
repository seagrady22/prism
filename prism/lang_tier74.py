"""Skeleton extractors for Tier-74 universal OSS languages (stdlib only):
DirectX / Cg Effect Shaders (`.fx`, `.cg`),
WSDL / WADL Web Service Definitions (`.wsdl`, `.wadl`),
GDB / LLDB Debugger Scripts (`.gdb`, `.lldb`),
Ohm PEG Grammars (`.ohm`),
and RAML / API Blueprint REST Specs (`.raml`, `.apib`).

Expands Prism v12.1 to 356 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_fx_shader_skeleton",
    "extract_wsdl_wadl_skeleton",
    "extract_gdb_lldb_skeleton",
    "extract_ohm_grammar_skeleton",
    "extract_raml_apib_skeleton",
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
# 1. DirectX / Cg Effect Shaders (.fx, .cg)
# =============================================================================

_FX_PP_RX = re.compile(r"^\s*#(include|define|pragma|ifdef|ifndef)\b")
_FX_BLK_RX = re.compile(r"^\s*(technique(?:10|11)?|cbuffer|tbuffer|struct|namespace|sampler(?:_state|2D|CUBE)?|texture\w*)\s+([A-Za-z_][A-Za-z0-9_]*)")
_FX_FN_RX = re.compile(r"^\s*(?:static\s+|inline\s+)?(?:void|bool|int|uint|half|float|double|float[234](?:x[234])?|half[234]|int[234]|[A-Z][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def extract_fx_shader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """DirectX/Cg Effect Shader (`.fx`, `.cg`): `#include`/`#define`, `cbuffer`/`struct`/`technique`, and shader functions."""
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
            if _FX_PP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "fx_pp", _sig_from_line(ln)))
            else:
                mb = _FX_BLK_RX.match(ln)
                if mb:
                    anchors.append((i, "class", f"{mb.group(1)}:{mb.group(2)[:26]}", _sig_from_line(ln)))
                else:
                    mf = _FX_FN_RX.match(ln)
                    if mf and not s.endswith(";"):
                        anchors.append((i, "func", f"fn:{mf.group(1)[:30]}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "fx_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "/*", "*"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "/*", "*")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. WSDL / WADL Web Service Definitions (.wsdl, .wadl)
# =============================================================================

_WSDL_HDR_RX = re.compile(r"^\s*<\?xml|^\s*<(?:[A-Za-z0-9_-]+:)?(?:definitions|description|application|import|include)\b", re.I)
_WSDL_SEC_RX = re.compile(
    r'^\s*<(?:[A-Za-z0-9_-]+:)?(types|message|portType|interface|binding|service|resources|resource|method|grammars)\b(?:\s+[^>]*?(?:name|id|path)="([^"]+)")?',
    re.I,
)


def extract_wsdl_wadl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """WSDL / WADL (`.wsdl`, `.wadl`): `<definitions>`/`<application>` header and `<types>`, `<message>`, `<portType>`, `<binding>`, `<service>`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _WSDL_HDR_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "wsdl_header", _sig_from_line(ln)))
            continue
        ms = _WSDL_SEC_RX.match(ln)
        if ms:
            tag, nm = ms.group(1), ms.group(2) or ""
            lbl = f"{tag}:{nm[:26]}" if nm else tag
            anchors.append((i, "class", lbl, _sig_from_line(ln)))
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
# 3. GDB / LLDB Debugger Scripts (.gdb, .lldb)
# =============================================================================

_GDB_DEF_RX = re.compile(r"^\s*(define|document|python)\b(?:\s+([A-Za-z0-9_.-]+))?")
_GDB_IMP_RX = re.compile(r"^\s*(source|command\s+script\s+import|add-auto-load-safe-path|set\s+)")


def extract_gdb_lldb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GDB / LLDB Scripts (`.gdb`, `.lldb`): `source`/`set` setup, `define`/`document` user commands, and embedded `python` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    in_blk = False
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if in_blk:
            if s == "end":
                in_blk = False
            continue
        md = _GDB_DEF_RX.match(ln)
        if md:
            kw, nm = md.group(1), md.group(2) or kw
            kind = "doc" if kw == "document" else "func"
            anchors.append((i, kind, f"{kw}:{nm[:28]}", _sig_from_line(ln)))
            in_blk = True
            continue
        if _GDB_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "dbg_setup", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "dbg_header", b, _sig_from_line(lines[first_c]), unique)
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
# 4. Ohm PEG Grammars (.ohm)
# =============================================================================

_OHM_GRAM_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:<:\s*[A-Za-z_][A-Za-z0-9_]*)?\s*\{")
_OHM_RULE_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)(?:<[^>]+>)?\s*(?:\([^)]*\))?\s*(?:=|:=|\+=)")


def extract_ohm_grammar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ohm PEG Grammar (`.ohm`): grammar blocks (`Name <: Super {`) and production rules (`rule =`, `:=`, `+=`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "*")):
            continue
        mg = _OHM_GRAM_RX.match(ln)
        if mg:
            anchors.append((i, "class", f"grammar:{mg.group(1)[:28]}", _sig_from_line(ln)))
            continue
        mr = _OHM_RULE_RX.match(ln)
        if mr:
            anchors.append((i, "func", f"rule:{mr.group(1)[:28]}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "ohm_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "/*", "*"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "/*", "*")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. RAML / API Blueprint REST Specs (.raml, .apib)
# =============================================================================

_RAML_HDR_RX = re.compile(r"^#%RAML\b|^FORMAT:\s*\d+", re.I)
_RAML_KEY_RX = re.compile(r"^(/[A-Za-z0-9_{}.:/-]*|[A-Za-z_][A-Za-z0-9_-]*)\s*:")
_APIB_HDG_RX = re.compile(r"^(#{1,3})\s+(.+)$")


def extract_raml_apib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """RAML / API Blueprint (`.raml`, `.apib`): `#%RAML`/`FORMAT:` header, top-level `/routes` & `types:` or `# Group`/`## Endpoint`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_apib = path.lower().endswith(".apib")
    anchors: list[tuple[int, str, str, str]] = []
    if is_apib:
        for i, ln in enumerate(lines):
            if _RAML_HDR_RX.match(ln):
                if not anchors:
                    anchors.append((i, "imports", "apib_header", _sig_from_line(ln)))
                continue
            mh = _APIB_HDG_RX.match(ln)
            if mh:
                lvl, title = len(mh.group(1)), re.sub(r"[^A-Za-z0-9_./-]+", "_", mh.group(2).strip()).strip("_")[:28]
                kind = "class" if lvl <= 2 else "func"
                anchors.append((i, kind, f"h{lvl}:{title or 'sec'}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            if _RAML_HDR_RX.match(ln):
                anchors.append((i, "imports", "raml_header", _sig_from_line(ln)))
                continue
            mk = _RAML_KEY_RX.match(ln)
            if mk:
                k = mk.group(1)
                if k in ("uses", "title", "version", "baseUri", "mediaType", "protocols"):
                    if not anchors or anchors[-1][1] != "imports":
                        anchors.append((i, "imports", "raml_meta", _sig_from_line(ln)))
                else:
                    kind = "func" if k.startswith("/") else "class"
                    lbl = re.sub(r"[^A-Za-z0-9_./-]+", "_", k).strip("_")[:30] or "key"
                    anchors.append((i, kind, lbl, _sig_from_line(ln)))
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
