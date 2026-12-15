"""Skeleton extractors for Tier-77 universal OSS languages (stdlib only):
Chromium Mojo / Fuchsia FIDL / Android AIDL IPC IDLs (`.mojom`, `.fidl`, `.aidl`),
Clang Module Maps & Swift API Notes (`.modulemap`, `.apinotes`),
JavaCC / JFlex / CUP Parser Generators (`.jj`, `.jjt`, `.jflex`, `.cup`),
Chromium GYP / Qt QBS Build Specs (`.gyp`, `.gypi`, `.qbs`),
and Clojure EDN / HOCON / NEON Structured Configs (`.edn`, `.hocon`, `.neon`).

Expands Prism v12.4 to 371 universal languages (7,000-REPO MILESTONE! 100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_ipc_idl_skeleton",
    "extract_modulemap_skeleton",
    "extract_javacc_jflex_skeleton",
    "extract_gyp_qbs_skeleton",
    "extract_edn_hocon_skeleton",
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
# 1. Chromium Mojo / Fuchsia FIDL / Android AIDL (.mojom, .fidl, .aidl)
# =============================================================================

_IDL_IMP_RX = re.compile(r"^\s*(?:module|library|package|import|using)\s+\S")
_IDL_DECL_RX = re.compile(
    r"^\s*(?:(?:\[[^\]]*\]|@\w+(?:\([^)]*\))?)\s+)*(?:(?:oneway|strict|flexible|open|ajar|closed|resource)\s+)*"
    r"(interface|protocol|service|struct|table|union|enum|bits|parcelable|alias|type|const)\s+([A-Za-z_][A-Za-z0-9_.]*)"
)


def extract_ipc_idl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Mojo / FIDL / AIDL (`.mojom`, `.fidl`, `.aidl`): `module`/`library`/`package`/`import` + `interface`/`protocol`/`struct`/`enum`/`parcelable`."""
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
            if _IDL_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "idl_imports", _sig_from_line(ln)))
            else:
                md = _IDL_DECL_RX.match(ln)
                if md:
                    kw, nm = md.group(1), md.group(2)[:28]
                    kind = "const" if kw in ("const", "alias") else "class"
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "idl_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "/*", "*", "@", "["))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "/*", "*", "@", "[")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. Clang Module Maps & Swift API Notes (.modulemap, .apinotes)
# =============================================================================

_MM_MOD_RX = re.compile(r"^\s*(?:(?:explicit|framework|extern)\s+)*module\s+([A-Za-z0-9_.*\"]+)")
_APIN_KEY_RX = re.compile(r"^(Name|Classes|Protocols|Functions|Globals|Tags|Typedefs|Enumerators|SwiftVersions)\s*:")


def extract_modulemap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Clang Module Maps & Swift API Notes (`.modulemap`, `.apinotes`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_apin = path.lower().endswith(".apinotes")
    anchors: list[tuple[int, str, str, str]] = []
    if is_apin:
        for i, ln in enumerate(lines):
            ma = _APIN_KEY_RX.match(ln)
            if ma:
                k = ma.group(1)
                anchors.append((i, "imports" if k == "Name" else "class", f"apin:{k}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(("//", "/*", "*")):
                continue
            mm = _MM_MOD_RX.match(ln)
            if mm:
                nm = mm.group(1).strip('"')[:28]
                anchors.append((i, "class", f"module:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "mm_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    pfx = ("#",) if is_apin else ("//", "/*", "*")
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
# 3. JavaCC / JFlex / CUP Parser Generators (.jj, .jjt, .jflex, .cup)
# =============================================================================

_JJ_SEC_RX = re.compile(
    r"^\s*(?:options\b|PARSER_BEGIN\s*\(([^)]+)\)|PARSER_END\s*\(|(?:<[^>]+>\s*)?(TOKEN|SKIP|MORE|SPECIAL_TOKEN|TOKEN_MGR_DECLS)\s*:|package\s+|import\s+|terminal\s+|non\s+terminal\s+|precedence\s+|start\s+with\b|%%\s*$)"
)
_JJ_PROD_RX = re.compile(
    r"^(?:(?:public|private|protected)\s+)?(?:[A-Za-z_][A-Za-z0-9_<>,\[\].]*\s+)+([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*(?:#[A-Za-z0-9_]+)?\s*:"
)
_CUP_PROD_RX = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_]*)\s*::=")


def extract_javacc_jflex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """JavaCC / JFlex / CUP (`.jj`, `.jjt`, `.jflex`, `.cup`): `options`/`PARSER_BEGIN`/`TOKEN`/`SKIP`/`%%` and grammar productions."""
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
            ms = _JJ_SEC_RX.match(ln)
            if ms:
                if ms.group(1):
                    anchors.append((i, "class", f"parser:{ms.group(1).strip()[:26]}", _sig_from_line(ln)))
                elif ms.group(2):
                    anchors.append((i, "const", f"lex:{ms.group(2)}", _sig_from_line(ln)))
                elif s == "%%":
                    anchors.append((i, "class", f"jflex_sec_{len(anchors)+1}", _sig_from_line(ln)))
                elif not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "parser_defs", _sig_from_line(ln)))
            else:
                mp = _JJ_PROD_RX.match(ln) or _CUP_PROD_RX.match(ln)
                if mp:
                    anchors.append((i, "func", f"prod:{mp.group(1)[:28]}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "jj_header", b, _sig_from_line(lines[first_c]), unique)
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
# 4. Chromium GYP / Qt QBS Build Specs (.gyp, .gypi, .qbs)
# =============================================================================

_QBS_IMP_RX = re.compile(r"^\s*import\s+\S")
_QBS_BLK_RX = re.compile(r"^\s*([A-Z][A-Za-z0-9_.]*)\s*\{")
_GYP_SEC_RX = re.compile(r"""^\s*['"](includes|variables|target_defaults|targets|conditions|actions|copies|direct_dependent_settings|all_dependent_settings)['"]\s*:""")
_GYP_TGT_RX = re.compile(r"""^\s*['"]target_name['"]\s*:\s*['"]([^'"]+)['"]""")


def extract_gyp_qbs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Chromium GYP / Qt QBS (`.gyp`, `.gypi`, `.qbs`): top-level `targets`/`variables`/`conditions` or QBS `Project`/`Product`/`Rule` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_qbs = path.lower().endswith(".qbs")
    anchors: list[tuple[int, str, str, str]] = []
    if is_qbs:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(("//", "/*", "*")):
                continue
            if _QBS_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "qbs_imports", _sig_from_line(ln)))
                continue
            mb = _QBS_BLK_RX.match(ln)
            if mb:
                anchors.append((i, "class", f"qbs:{mb.group(1)[:28]}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            ms = _GYP_SEC_RX.match(ln)
            if ms:
                k = ms.group(1)
                anchors.append((i, "imports" if k in ("includes", "variables") else "class", f"gyp:{k[:26]}", _sig_from_line(ln)))
                continue
            mt = _GYP_TGT_RX.match(ln)
            if mt:
                anchors.append((i, "func", f"target:{mt.group(1)[:26]}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "imports", "build_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    pfx = ("//", "/*", "*") if is_qbs else ("#",)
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
# 5. Clojure EDN / HOCON / Nette NEON Structured Configs (.edn, .hocon, .neon)
# =============================================================================

_EDN_KEY_RX = re.compile(r"^\s{0,2}(:[A-Za-z0-9_./-]+)\b")
_HOC_KEY_RX = re.compile(r'^(include\b|[A-Za-z_][A-Za-z0-9_.-]*|"[^"]+")\s*(?:[:=]|(?=\{))')


def extract_edn_hocon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Clojure EDN / HOCON / NEON (`.edn`, `.hocon`, `.neon`): top-level map keys (`:deps`, `:aliases`, `parameters:`, `services:`, `include`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_edn = path.lower().endswith(".edn")
    anchors: list[tuple[int, str, str, str]] = []
    if is_edn:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(";"):
                continue
            mk = _EDN_KEY_RX.match(ln)
            if mk:
                k = mk.group(1)
                kind = "imports" if k in (":paths", ":deps", ":mvn/repos") else "class"
                anchors.append((i, kind, f"edn:{k[:28]}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(("#", "//")):
                continue
            mk = _HOC_KEY_RX.match(ln)
            if mk:
                k = mk.group(1).strip('"')
                if k == "include":
                    if not anchors or anchors[-1][1] != "imports":
                        anchors.append((i, "imports", "cfg_includes", _sig_from_line(ln)))
                else:
                    anchors.append((i, "class", f"sec:{k[:28]}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "imports", "cfg_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    pfx = (";",) if is_edn else ("#", "//")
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
