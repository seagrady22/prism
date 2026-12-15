"""Skeleton extractors for Tier-80 universal OSS languages (stdlib only):
Haskell Cabal Package Specs (`.cabal`),
GNU LilyPond Music Engraving DSL (`.ly`, `.ily`),
Ruby RBS & Sorbet RBI Type Signatures (`.rbs`, `.rbi`),
Linux nftables & BSD PF Packet Filter Rules (`.nft`, `.pf`),
and Elixir Phoenix LiveView / EEx Templates (`.heex`, `.eex`, `.leex`).

Expands Prism v12.7 to 386 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_cabal_skeleton",
    "extract_lilypond_skeleton",
    "extract_rbs_rbi_skeleton",
    "extract_nft_pf_skeleton",
    "extract_heex_eex_skeleton",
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
# 1. Haskell Cabal Package Specs (.cabal)
# =============================================================================

_CABAL_META_RX = re.compile(r"^(cabal-version|name|version|synopsis|license|author|maintainer|build-type)\s*:", re.IGNORECASE)
_CABAL_STANZA_RX = re.compile(
    r"^(library|foreign-library|executable|test-suite|benchmark|common|flag|source-repository|custom-setup)\b(?:\s+([A-Za-z0-9_.-]+))?",
    re.IGNORECASE,
)


def extract_cabal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Haskell Cabal (`.cabal`): package metadata header + `library`/`executable`/`test-suite`/`benchmark`/`common`/`flag`/`source-repository` stanzas."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("--"):
            continue
        if ln[0] in (" ", "\t"):
            continue
        ms = _CABAL_STANZA_RX.match(ln)
        if ms:
            kw = ms.group(1).lower()
            nm = (ms.group(2) or kw)[:26]
            kind = "func" if kw in ("executable", "test-suite", "benchmark") else ("const" if kw == "flag" else "class")
            lbl = f"{kw}:{nm}" if ms.group(2) else f"stanza:{kw}"
            anchors.append((i, kind, lbl, _sig_from_line(ln)))
            continue
        if _CABAL_META_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "cabal_header", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="imports")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "cabal_doc", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("--",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("--",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. GNU LilyPond Music Engraving DSL (.ly, .ily)
# =============================================================================

_LY_IMP_RX = re.compile(r"^\s*\\(?:version|include|language|pointAndClickOff)\b")
_LY_BLK_RX = re.compile(r"^\s*\\(book|bookpart|score|header|paper|layout|midi|markup|markuplist|lyricmode|chordmode|drummode|figuremode)\b")
_LY_VAR_RX = re.compile(r'^([A-Za-z][A-Za-z0-9_-]*|"[^"]+")\s*=')


def extract_lilypond_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GNU LilyPond (`.ly`, `.ily`): `\\version`/`\\include`, `\\score`/`\\header`/`\\paper`/`\\layout`/`\\book`, and top-level voice/function definitions."""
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
        if not s or s.startswith("%"):
            continue
        if brace == 0:
            if _LY_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "ly_preamble", _sig_from_line(ln)))
            else:
                mb = _LY_BLK_RX.match(ln)
                if mb:
                    kw = mb.group(1)
                    anchors.append((i, "class", f"ly:{kw}", _sig_from_line(ln)))
                else:
                    mv = _LY_VAR_RX.match(ln)
                    if mv:
                        nm = mv.group(1).strip('"')[:28]
                        anchors.append((i, "func", f"voice:{nm}", _sig_from_line(ln)))
        code = re.sub(r'"(?:\\.|[^"\\])*"', '""', s.split("%", 1)[0])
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "ly_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("%",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("%",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. Ruby RBS & Sorbet RBI Type Signatures (.rbs, .rbi)
# =============================================================================

_RBS_IMP_RX = re.compile(r"^\s*(?:use\s+|require(?:_relative)?\s+|#\s*typed:\s*\w+)")
_RBS_TYPE_RX = re.compile(r"^\s*(module|class|interface)\s+([A-Za-z_][A-Za-z0-9_:<>]*)")
_RBS_MEM_RX = re.compile(r"^\s*(?:(?:public|private)\s+)?(def|type|alias|attr_reader|attr_writer|attr_accessor)\s+([A-Za-z0-9_?!.=+\-*/<>@:\[\]]+)")


def extract_rbs_rbi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ruby RBS & Sorbet RBI (`.rbs`, `.rbi`): `module`/`class`/`interface`, `def`/`type`/`alias` signatures."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        if _RBS_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "rbs_header", _sig_from_line(ln)))
            continue
        if s.startswith("#"):
            continue
        mt = _RBS_TYPE_RX.match(ln)
        if mt:
            anchors.append((i, "class", f"{mt.group(1)}:{mt.group(2)[:28]}", _sig_from_line(ln)))
            continue
        mm = _RBS_MEM_RX.match(ln)
        if mm:
            kw, nm = mm.group(1), mm.group(2)[:26]
            kind = "func" if kw == "def" else "const"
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "rbs_doc", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "sig {", "sig do", "extend "))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "sig {", "sig do", "extend ")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Linux nftables & BSD PF Packet Filter Rules (.nft, .pf)
# =============================================================================

_NFT_IMP_RX = re.compile(r"^\s*(?:include\b|define\b|flush\s+ruleset|set\s+\w+\s*=|table\s+<[A-Za-z0-9_-]+>|#!/)")
_NFT_BLK_RX = re.compile(
    r"^\s*(?:add\s+|create\s+)?(table|chain|set|map|flowtable|counter|quota|ct\s+helper|anchor)\s+([A-Za-z0-9_./:-]+(?:\s+[A-Za-z0-9_./:-]+)?)"
)
_PF_MACRO_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=")
_PF_RULE_RX = re.compile(r"^(pass|block|match|nat|rdr|binat|scrub|antispoof|anchor|load\s+anchor)\b")


def extract_nft_pf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Linux nftables & BSD PF (`.nft`, `.pf`): `include`/`define`/`flush ruleset`, `table`/`chain`/`set`/`map`/`anchor` blocks, and PF rule groups."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_pf = path.lower().endswith(".pf")
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or (s.startswith("#") and not s.startswith("#!")):
            continue
        if _NFT_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "fw_defs", _sig_from_line(ln)))
            continue
        mb = _NFT_BLK_RX.match(ln)
        if mb:
            kw = mb.group(1).replace(" ", "_")
            nm = mb.group(2).strip().replace(" ", "_")[:26]
            kind = "func" if kw == "chain" else ("const" if kw in ("set", "map") else "class")
            anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
            continue
        if is_pf:
            mm = _PF_MACRO_RX.match(ln)
            if mm:
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "pf_macros", _sig_from_line(ln)))
                continue
            mr = _PF_RULE_RX.match(ln)
            if mr:
                act = mr.group(1).replace(" ", "_")
                if not anchors or anchors[-1][2] != f"rule:{act}":
                    anchors.append((i, "func", f"rule:{act}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "fw_header", b, _sig_from_line(lines[first_c]), unique)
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
# 5. Elixir Phoenix LiveView / EEx Templates (.heex, .eex, .leex)
# =============================================================================

_HEEX_COMP_RX = re.compile(r"^\s*<(\.[A-Za-z_][A-Za-z0-9_.]*|:[A-Za-z_][A-Za-z0-9_]*|(?:section|main|header|footer|nav|article|form|table|dialog|modal)\b)")
_HEEX_EEX_RX = re.compile(r"^\s*<%=?\s*(if|case|cond|for|with|unless|def|import|alias|require)\b")


def extract_heex_eex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Elixir HEEx / EEx / LEEx (`.heex`, `.eex`, `.leex`): `<.component>`/`<:slot>`/semantic landmarks and `<%= for/if/case %>` template blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("<!--", "<%#", "<%!--")):
            continue
        mc = _HEEX_COMP_RX.match(ln)
        if mc:
            tag = mc.group(1)
            kind = "func" if tag.startswith((".", ":")) else "class"
            anchors.append((i, kind, f"heex:{tag.lstrip('.:')[:26]}", _sig_from_line(ln)))
            continue
        me = _HEEX_EEX_RX.match(ln)
        if me:
            kw = me.group(1)
            kind = "imports" if kw in ("import", "alias", "require") else "func"
            anchors.append((i, kind, f"eex:{kw}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "imports", "tpl_preamble", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("<!--", "<%#", "<%!--"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("<!--", "<%#", "<%!--")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
