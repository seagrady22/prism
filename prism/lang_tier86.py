"""Skeleton extractors for Tier-86 universal OSS languages (stdlib only):
Lisp-Flavored Erlang & Unison (`.lfe`, `.u`),
Roc & Mint Modern Functional Languages (`.roc`, `.mint`),
Literate Haskell & Haskell FFI C2HS/HSC2HS (`.lhs`, `.hsc`, `.chs`),
D Interface & Nimble Package Specs (`.di`, `.nimble`),
and Apache Flex MXML & Vala VAPI Bindings (`.mxml`, `.vapi`).

Expands Prism v13.3 to 416 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_lfe_unison_skeleton",
    "extract_roc_mint_skeleton",
    "extract_lhs_hsc_skeleton",
    "extract_di_nimble_skeleton",
    "extract_mxml_vapi_skeleton",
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
# 1. Lisp-Flavored Erlang & Unison (.lfe, .u)
# =============================================================================

_LFE_FORM_RX = re.compile(r"^\s*\((defmodule|include-file|include-lib|defun|defmacro|defrecord|defsyntax|defstruct)\s+([^\s()]+)")
_UNI_DECL_RX = re.compile(
    r"^(?:(use)\s+\S|(?:(?:structural|unique)\s+)?(type|ability)\s+([A-Za-z_][A-Za-z0-9_.']*)|([a-z_][A-Za-z0-9_.']*)\s*:\s*\S)"
)


def extract_lfe_unison_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """LFE & Unison (`.lfe`, `.u`): `defmodule`/`defun`/`defmacro`/`defrecord` or `use`/`structural type`/`ability`/type-sig definitions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_uni = path.lower().endswith(".u")
    anchors: list[tuple[int, str, str, str]] = []
    if is_uni:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("--"):
                continue
            mu = _UNI_DECL_RX.match(ln)
            if mu:
                if mu.group(1):
                    if not anchors or anchors[-1][1] != "imports":
                        anchors.append((i, "imports", "uni_uses", _sig_from_line(ln)))
                elif mu.group(2):
                    anchors.append((i, "class", f"{mu.group(2)}:{mu.group(3)[:26]}", _sig_from_line(ln)))
                elif mu.group(4):
                    anchors.append((i, "func", f"term:{mu.group(4)[:26]}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(";"):
                continue
            ml = _LFE_FORM_RX.match(ln)
            if ml:
                kw, nm = ml.group(1), ml.group(2).strip('"')[:26]
                if kw in ("include-file", "include-lib"):
                    if not anchors or anchors[-1][1] != "imports":
                        anchors.append((i, "imports", "lfe_includes", _sig_from_line(ln)))
                elif kw in ("defmodule", "defrecord", "defstruct"):
                    anchors.append((i, "class", f"{kw}:{nm}", _sig_from_line(ln)))
                else:
                    anchors.append((i, "func", f"{kw}:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "file_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    pfx = ("--",) if is_uni else (";",)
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
# 2. Roc & Mint Modern Functional Languages (.roc, .mint)
# =============================================================================

_ROC_HDR_RX = re.compile(r"^(app|package|platform|module|interface|import)\b")
_ROC_DEF_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?::|=|:=)")
_MINT_DECL_RX = re.compile(r"^\s*(?:(?:global|async)\s+)*(component|store|module|provider|record|enum|routes|suite|fun|get|state|property|style|test)\s+([A-Za-z_][A-Za-z0-9_.]*)")


def extract_roc_mint_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Roc & Mint (`.roc`, `.mint`): `app`/`module`/`interface`/`import` + definitions or `component`/`store`/`record`/`fun`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_mint = path.lower().endswith(".mint")
    anchors: list[tuple[int, str, str, str]] = []
    if is_mint:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(("//", "/*", "*")):
                continue
            mm = _MINT_DECL_RX.match(ln)
            if mm:
                kw, nm = mm.group(1), mm.group(2)[:26]
                kind = "func" if kw in ("fun", "get", "test", "style") else ("const" if kw in ("state", "property") else "class")
                anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
    else:
        seen_names: set[str] = set()
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            if _ROC_HDR_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "roc_header", _sig_from_line(ln)))
                continue
            md = _ROC_DEF_RX.match(ln)
            if md:
                nm = md.group(1)
                if nm in seen_names and anchors and anchors[-1][2].endswith(f":{nm[:26]}"):
                    continue
                seen_names.add(nm)
                kind = "class" if nm[0].isupper() else "func"
                anchors.append((i, kind, f"roc:{nm[:26]}", _sig_from_line(ln)))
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
    pfx = ("//", "/*", "*") if is_mint else ("#",)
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
# 3. Literate Haskell & Haskell FFI (.lhs, .hsc, .chs)
# =============================================================================

_LHS_IMP_RX = re.compile(r"^(?:>\s*)?(?:module\s+[A-Z]|import\s+|#\s*include\b|\{#\s*(?:import|context)\b)")
_LHS_DECL_RX = re.compile(
    r"^(?:>\s*)?(?:(data|newtype|type|class)\s+([A-Z][A-Za-z0-9_']*)|(instance)\s+([A-Za-z_(][A-Za-z0-9_']*)|\{#\s*(fun|call|pointer|enum|sizeof|get|set)\s+([^\s#}]+)|([a-z_][A-Za-z0-9_']*)\s*::\s*\S)"
)


def extract_lhs_hsc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Literate Haskell `.lhs` & FFI `.hsc`/`.chs`: `module`/`import`/`#include`, `data`/`newtype`/`class`/`instance`, `{#fun ...#}`, and top-level type sigs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_lhs = path.lower().endswith(".lhs")
    in_code_block = False
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if is_lhs:
            if s.startswith(("\\begin{code}", "\\begin{spec}", "```haskell", "```lhs")):
                in_code_block = True
                continue
            if s.startswith(("\\end{code}", "\\end{spec}", "```")) and in_code_block:
                in_code_block = False
                continue
            if not in_code_block and not ln.startswith(">"):
                continue
        if not s or s.startswith("--"):
            continue
        if _LHS_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "hs_imports", _sig_from_line(ln)))
            continue
        md = _LHS_DECL_RX.match(ln)
        if md:
            if md.group(1):
                anchors.append((i, "class", f"{md.group(1)}:{md.group(2)[:26]}", _sig_from_line(ln)))
            elif md.group(3):
                anchors.append((i, "class", f"{md.group(3)}:{md.group(4)[:26]}", _sig_from_line(ln)))
            elif md.group(5):
                anchors.append((i, "func", f"ffi:{md.group(6)[:26]}", _sig_from_line(ln)))
            elif md.group(7):
                anchors.append((i, "func", f"fn:{md.group(7)[:26]}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "hs_doc", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("--", "{-"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("--", "{-")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. D Interface & Nimble Package Specs (.di, .nimble)
# =============================================================================

_NIMB_META_RX = re.compile(r"^\s*(?:version|author|description|license|srcDir|bin|requires|installExt|skipDirs)\b")
_NIMB_TASK_RX = re.compile(r'^\s*(?:task\s+([A-Za-z_][A-Za-z0-9_]*)|(?:proc|func)\s+([A-Za-z_][A-Za-z0-9_]*))')
_DI_IMP_RX = re.compile(r"^\s*(?:module|import|public\s+import)\s+\S")
_DI_DECL_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|export|extern(?:\s*\([^)]*\))?|static|abstract|final|shared|const|immutable)\s+)*(struct|class|interface|union|enum|template|alias)\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def extract_di_nimble_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """D Interface `.di` & Nimble `.nimble`: `module`/`import`/`struct`/`class`/`interface` or `requires`/`task` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_nimble = path.lower().endswith(".nimble")
    anchors: list[tuple[int, str, str, str]] = []
    if is_nimble:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            if _NIMB_META_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "nimble_meta", _sig_from_line(ln)))
                continue
            mt = _NIMB_TASK_RX.match(ln)
            if mt:
                nm = (mt.group(1) or mt.group(2))[:26]
                anchors.append((i, "func", f"task:{nm}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(("//", "/*", "*", "/+")):
                continue
            if _DI_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "di_imports", _sig_from_line(ln)))
                continue
            md = _DI_DECL_RX.match(ln)
            if md:
                kw, nm = md.group(1), md.group(2)[:26]
                anchors.append((i, "const" if kw == "alias" else "class", f"{kw}:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "pkg_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    pfx = ("#",) if is_nimble else ("//", "/*", "*", "/+")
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
# 5. Apache Flex MXML & Vala VAPI Bindings (.mxml, .vapi)
# =============================================================================

_MXML_TAG_RX = re.compile(r'^\s*<([A-Za-z0-9_-]+:(?:Application|WindowedApplication|Module|Component|Script|Declarations|Style|Metadata|States|VGroup|HGroup|Group|Canvas|Panel|TitleWindow|View|DataGrid))\b(?:\s+[^>]*?id="([^"]+)")?')
_VAPI_DECL_RX = re.compile(
    r"^\s*(?:(?:public|internal|private|extern|abstract|sealed|static|virtual|unowned)\s+)*(namespace|class|interface|struct|enum|errordomain|delegate|const)\s+([A-Za-z_][A-Za-z0-9_.]*)"
)


def extract_mxml_vapi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Apache Flex `.mxml` & Vala `.vapi`: `<fx:Script>`/`<s:Application>` UI tags or `[CCode]` `namespace`/`class`/`struct`/`delegate` bindings."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_mxml = path.lower().endswith(".mxml")
    anchors: list[tuple[int, str, str, str]] = []
    if is_mxml:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("<!--"):
                continue
            if s.startswith("<?xml"):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "xml_decl", _sig_from_line(ln)))
                continue
            mm = _MXML_TAG_RX.match(ln)
            if mm:
                tag = mm.group(1).split(":")[-1]
                nm = (mm.group(2) or tag)[:26]
                kind = "func" if tag == "Script" else ("imports" if tag in ("Declarations", "Metadata", "Style") else "class")
                anchors.append((i, kind, f"mxml:{nm}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(("//", "/*", "*", "[")):
                continue
            if s.startswith("using "):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "vapi_using", _sig_from_line(ln)))
                continue
            mv = _VAPI_DECL_RX.match(ln)
            if mv:
                kw, nm = mv.group(1), mv.group(2)[:26]
                kind = "const" if kw == "const" else ("func" if kw == "delegate" else "class")
                anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "binding_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    pfx = ("<!--",) if is_mxml else ("//", "/*", "*", "[")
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
