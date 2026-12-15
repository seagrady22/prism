"""Skeleton extractors for Tier-75 universal OSS languages (stdlib only):
Maven POM / Ivy / Ant Build XML (`.pom`, `.ivy`, `.ant`),
ANTLR2/3 & Lemon Parser Grammars (`.g`, `.g3`, `.lemon`),
MediaWiki / Textile Wiki Markup (`.mediawiki`, `.wiki`, `.textile`),
Clang-Format / Clang-Tidy / Flake8 / Pylint RC (`.clang-format`, `.clang-tidy`, `.flake8`, `.pylintrc`),
and Verilog Header / ModelSim Simulation Scripts (`.vh`, `.do`).

Expands Prism v12.2 to 361 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_maven_pom_skeleton",
    "extract_antlr_lemon_skeleton",
    "extract_wiki_markup_skeleton",
    "extract_linter_rc_skeleton",
    "extract_verilog_hdr_do_skeleton",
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
# 1. Maven POM / Ivy / Ant XML (.pom, .ivy, .ant)
# =============================================================================

_POM_HDR_RX = re.compile(r"^\s*<\?xml|^\s*<(?:project|ivy-module|parent|modelVersion)\b", re.I)
_POM_SEC_RX = re.compile(
    r'^\s*<(properties|dependencies|dependencyManagement|build|plugins|profiles|profile|modules|repositories|distributionManagement|target|macrodef|configurations|publications)\b(?:\s+[^>]*?name="([^"]+)")?',
    re.I,
)


def extract_maven_pom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Maven POM / Ivy / Ant (`.pom`, `.ivy`, `.ant`): `<project>` header + `<properties>`, `<dependencies>`, `<build>`, `<profiles>`, `<target>`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _POM_HDR_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "pom_header", _sig_from_line(ln)))
            continue
        ms = _POM_SEC_RX.match(ln)
        if ms:
            tag, nm = ms.group(1), ms.group(2) or ""
            lbl = f"{tag}:{nm[:24]}" if nm else tag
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
# 2. ANTLR2/3 & Lemon Parser Grammars (.g, .g3, .lemon)
# =============================================================================

_ANTLR_HDR_RX = re.compile(r"^\s*(?:(?:lexer|parser|tree)\s+)?grammar\s+([A-Za-z_][A-Za-z0-9_]*)|^\s*(?:options|tokens|@header|@members|%(?:name|token_type|extra_argument|include|left|right|nonassoc|type|destructor|syntax_error))\b")
_ANTLR_RULE_RX = re.compile(r"^(?:(?:fragment|protected|public|private)\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\])?\s*(?:returns\s*\[[^\]]*\])?\s*(?::|::=)")


def extract_antlr_lemon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ANTLR2/3 & Lemon Grammars (`.g`, `.g3`, `.lemon`): `grammar`/`options`/`tokens`/`%include` headers and parser/lexer rules."""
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
            mh = _ANTLR_HDR_RX.match(ln)
            if mh:
                if mh.group(1):
                    anchors.append((i, "imports", f"grammar:{mh.group(1)[:26]}", _sig_from_line(ln)))
                elif not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "grammar_opts", _sig_from_line(ln)))
            else:
                mr = _ANTLR_RULE_RX.match(ln)
                if mr:
                    anchors.append((i, "func", f"rule:{mr.group(1)[:28]}", _sig_from_line(ln)))
        code = re.sub(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"", '""', s.split("//", 1)[0])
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "grammar_header", b, _sig_from_line(lines[first_c]), unique)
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
# 3. MediaWiki / Textile Wiki Markup (.mediawiki, .wiki, .textile)
# =============================================================================

_WIKI_HDG_RX = re.compile(r"^(={1,4})\s*(.+?)\s*=*$|^h([1-4])\.\s+(.+)$")


def extract_wiki_markup_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """MediaWiki / Textile (`.mediawiki`, `.wiki`, `.textile`): `== Heading ==` and `h1. Heading` sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        m = _WIKI_HDG_RX.match(ln)
        if m:
            if m.group(1):
                lvl, title = len(m.group(1)), m.group(2).strip()
            else:
                lvl, title = int(m.group(3)), m.group(4).strip()
            lbl = re.sub(r"[^A-Za-z0-9_.-]+", "_", title).strip("_")[:28] or "sec"
            anchors.append((i, "class" if lvl <= 2 else "func", f"h{lvl}:{lbl}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "wiki_lead", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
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
# 4. Linter / Formatter RC (.clang-format, .clang-tidy, .flake8, .pylintrc)
# =============================================================================

_RC_INI_SEC_RX = re.compile(r"^\s*\[\s*([^\]]+?)\s*\]\s*(?:[#;].*)?$")
_RC_YAML_DOC_RX = re.compile(r"^---\s*$|^Language:\s*(\S+)")
_RC_YAML_KEY_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:")


def extract_linter_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Linter/Formatter RC (`.clang-format`, `.clang-tidy`, `.flake8`, `.pylintrc`): YAML doc/sections or INI `[section]` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    # Check INI-style sections first (.flake8, .pylintrc)
    for i, ln in enumerate(lines):
        ms = _RC_INI_SEC_RX.match(ln)
        if ms:
            sec = re.sub(r"[^A-Za-z0-9_.-]+", "_", ms.group(1).strip())[:28]
            anchors.append((i, "imports" if not anchors else "class", f"sec:{sec}", _sig_from_line(ln)))
    if not anchors:
        # YAML-style (.clang-format, .clang-tidy): split on `---` docs or grouped top-level keys
        for i, ln in enumerate(lines):
            if _RC_YAML_DOC_RX.match(ln):
                anchors.append((i, "imports" if not anchors else "class", f"doc_{len(anchors)+1}", _sig_from_line(ln)))
        if not anchors:
            # Group keys by comment headers or 60-line blocks
            for i, ln in enumerate(lines):
                s = ln.strip()
                if s.startswith("#") and (i == 0 or not lines[i - 1].strip()):
                    lbl = re.sub(r"[^A-Za-z0-9_.-]+", "_", s.lstrip("#").strip()).strip("_")[:26] or "cfg"
                    anchors.append((i, "imports" if not anchors else "const", f"cfg:{lbl}", _sig_from_line(s)))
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
# 5. Verilog Header / ModelSim Simulation Scripts (.vh, .do)
# =============================================================================

_VH_PP_RX = re.compile(r"^\s*`(include|define|timescale|ifdef|ifndef|default_nettype)\b")
_VH_DECL_RX = re.compile(r"^\s*(?:localparam|parameter)\s+(?:[^=;\n]*?\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_VH_FN_RX = re.compile(r"^\s*(?:function|task|module|package|interface)\s+(?:automatic\s+)?(?:[^;(\n]*?\s+)?([A-Za-z_][A-Za-z0-9_]*)")
_DO_CMD_RX = re.compile(r"^\s*(proc\s+([A-Za-z_][A-Za-z0-9_:]*)|vlib|vmap|vlog|vcom|vsim|add\s+wave|run\b)")


def extract_verilog_hdr_do_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Verilog Header & ModelSim DO (`.vh`, `.do`): `` `define ``/`parameter`/`function`/`task` or `proc`/`vlog`/`vsim` stages."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_do = path.lower().endswith(".do")
    anchors: list[tuple[int, str, str, str]] = []
    if is_do:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            md = _DO_CMD_RX.match(ln)
            if md:
                if md.group(2):
                    anchors.append((i, "func", f"proc:{md.group(2)[:28]}", _sig_from_line(ln)))
                else:
                    cmd = re.sub(r"\s+", "_", md.group(1).strip())[:24]
                    if not anchors or anchors[-1][2] != f"do:{cmd}":
                        anchors.append((i, "imports" if cmd in ("vlib", "vmap") else "const", f"do:{cmd}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(("//", "/*", "*")):
                continue
            if _VH_PP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "vh_defines", _sig_from_line(ln)))
                continue
            mf = _VH_FN_RX.match(ln)
            if mf:
                anchors.append((i, "func", f"vh:{mf.group(1)[:28]}", _sig_from_line(ln)))
                continue
            mp = _VH_DECL_RX.match(ln)
            if mp:
                if not anchors or anchors[-1][1] != "const":
                    anchors.append((i, "const", f"param:{mp.group(1)[:26]}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "vh_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    pfx = ("#",) if is_do else ("//", "/*", "*")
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
