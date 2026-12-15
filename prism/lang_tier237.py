"""Prism Tier-237 zero-dependency skeleton extractors (#1167-#1171 -> 1,171 Universal Languages, Prism v28.4):
1. Modern Graph & Semantic DB Query Languages (.surrealql/.edgedb/.typeql/.tql/.ngql/.rql, #1167)
2. Privacy Proxy & Edge Server Configs (.torrc/.privoxy/.i2pd/.h2o/.openresty/.angie/.cherokee, #1168)
3. CI Merge-Queue & Static-Quality Policies (.mergify/.bors/.coveralls/.zuul/.gocd/.teamcity/.bamboo/.semaphore/.hound/.codacy/.sonarcloud/.lgtm, #1169)
4. Astronomy, Photometry & Scientific Plotting Scripts (.sextractor/.galfit/.fitsheader/.casa/.ephemeris/.pyxplot/.xmgrace/.paraview/.visit/.ensight6, #1170)
5. Tiling WM Keybinds & Protobuf/FAST Wire Specs (.sxhkdrc/.bspwmrc/.twmrc/.protobuf/.fast, #1171)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "GRAPH_SEMANTIC_DB_SUFFIXES",
    "PRIVACY_EDGE_PROXY_SUFFIXES",
    "CI_MERGE_QUALITY_SUFFIXES",
    "ASTRO_SCI_PLOT_SUFFIXES",
    "TILING_WM_PROTO_SUFFIXES",
    "extract_graph_semantic_db_skeleton",
    "extract_privacy_edge_proxy_skeleton",
    "extract_ci_merge_quality_skeleton",
    "extract_astro_sci_plot_skeleton",
    "extract_tiling_wm_proto_skeleton",
]

GRAPH_SEMANTIC_DB_SUFFIXES: frozenset[str] = frozenset({
    ".surrealql", ".edgedb", ".typeql", ".tql", ".ngql", ".rql",
})

PRIVACY_EDGE_PROXY_SUFFIXES: frozenset[str] = frozenset({
    ".torrc", ".privoxy", ".i2pd", ".h2o", ".openresty", ".angie", ".cherokee",
})

CI_MERGE_QUALITY_SUFFIXES: frozenset[str] = frozenset({
    ".mergify", ".bors", ".coveralls", ".zuul", ".gocd", ".teamcity",
    ".bamboo", ".semaphore", ".hound", ".codacy", ".sonarcloud", ".lgtm",
})

ASTRO_SCI_PLOT_SUFFIXES: frozenset[str] = frozenset({
    ".sextractor", ".galfit", ".fitsheader", ".casa", ".ephemeris",
    ".pyxplot", ".xmgrace", ".paraview", ".visit", ".ensight6",
})

TILING_WM_PROTO_SUFFIXES: frozenset[str] = frozenset({
    ".sxhkdrc", ".bspwmrc", ".twmrc", ".protobuf", ".fast",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(_make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


def _append_anchor(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


_GRAPH_DB_RX = re.compile(
    r"^\s*(?:"
    r"(DEFINE|CREATE|ALTER|REMOVE|DROP|USE)\s+(NAMESPACE|DATABASE|TABLE|FIELD|INDEX|EVENT|FUNCTION|ANALYZER|ACCESS|PARAM|SPACE|TAG|EDGE|USER)\s+([A-Za-z0-9_.:`-]+)"
    r"|(module|type|abstract\s+type|scalar\s+type|entity|relation|attribute|struct|function|annotation|constraint|alias|migration)\s+([A-Za-z_][A-Za-z0-9_.:-]*)"
    r"|(define|undefine|match|insert|delete|update|get|fetch|reduce|put|rule|fun)\b(?:\s+([A-Za-z_$-][A-Za-z0-9_$-]*))?"
    r"|(SELECT|LET|RETURN|BEGIN|COMMIT|GO|LOOKUP|FIND|FETCH)\b(?:\s+([A-Za-z0-9_$.:*]+))?"
    r"|([A-Za-z_][A-Za-z0-9_-]*)\s+sub\s+(entity|relation|attribute|[A-Za-z_][A-Za-z0-9_-]*)"
    r")",
    re.I,
)


def extract_graph_semantic_db_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1167 SurrealQL, EdgeDB/Gel, TypeQL, NebulaGraph nGQL & RQL schemas/queries."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "surrealql"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("--", "#", "//", "/*")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _GRAPH_DB_RX.match(raw)
        if m:
            if m.group(1):
                obj = m.group(2).lower()
                kind = "func" if obj in ("function", "event") else ("type" if obj in ("table", "tag", "edge", "space") else "block")
                _append_anchor(anchors, i, kind, _slug(f"{obj}_{m.group(3)}", f"L{i}"), st)
            elif m.group(4):
                kw = m.group(4).lower()
                kind = "func" if kw == "function" else ("type" if "type" in kw else "block")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(5)}", f"L{i}"), st)
            elif m.group(10):
                _append_anchor(anchors, i, "type", _slug(f"{m.group(11)}_{m.group(10)}", f"L{i}"), st)
            elif m.group(6) and indent <= 2:
                kw = m.group(6).lower()
                nm = m.group(7) or f"L{i}"
                _append_anchor(anchors, i, "func" if kw in ("fun", "rule") else "block", _slug(f"{kw}_{nm}", f"L{i}"), st)
            elif m.group(8) and indent == 0:
                kw = m.group(8).lower()
                nm = m.group(9) or f"L{i}"
                _append_anchor(anchors, i, "block", _slug(f"{kw}_{nm[:20]}", f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_PROXY_CFG_RX = re.compile(
    r"^\s*(?:"
    r"\[([A-Za-z0-9_.:/-]+)\]\s*$"
    r"|(server|http|stream|events|upstream|location|hosts|paths|listen|proxy_pass|include|content_by_lua_block|access_by_lua_block|init_by_lua_block)\b(?:\s+([^{;\r\n]+))?"
    r"|(\{\+[^}]+\}|\{-[^}]+\})"
    r"|(SocksPort|ORPort|DirPort|HiddenServiceDir|HiddenServicePort|ExitPolicy|Bridge|ClientTransportPlugin|ServerTransportPlugin|ControlPort|DataDirectory|Log|Nickname|ContactInfo)\s+(.*)"
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*(?:=|:)\s*(.*)"
    r")"
)


def extract_privacy_edge_proxy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1168 Torrc, Privoxy, i2pd, H2O, OpenResty, Angie & Cherokee configs."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "torrc"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", ";", "//")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _PROXY_CFG_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"sec_L{i}"), st)
            elif m.group(2):
                nm = f"{m.group(2)}_{(m.group(3) or '')[:20]}".strip("_")
                _append_anchor(anchors, i, "block", _slug(nm, f"blk_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "block", _slug(m.group(4)[:32], f"act_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(5)}_{m.group(6)[:16]}", f"tor_L{i}"), st)
            elif m.group(7) and indent <= 2 and (not anchors or i - anchors[-1][0] >= 6):
                _append_anchor(anchors, i, "const", _slug(m.group(7), f"opt_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_CI_POLICY_RX = re.compile(
    r"^\s*(?:"
    r"-\s*(?:name|job|project|pipeline|stage|rule|queue|id)\s*:\s*([^\r\n]+)"
    r"|\[([A-Za-z0-9_.:/-]+)\]\s*$"
    r"|<([A-Za-z_][A-Za-z0-9_.:-]*)\b[^>]*?(?:name|id)=[\"']([^\"']+)[\"']"
    r"|(pull_request_rules|queue_rules|defaults|blocks|promotions|pipelines|stages|jobs|queries|extraction|engines|status|linters)\s*:"
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*(?:=|:)\s*(.*)"
    r")"
)


def extract_ci_merge_quality_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1169 CI merge-queue & static-quality policy specs (.mergify/.bors/.zuul/.gocd/.lgtm)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mergify"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", "//", "<!--")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _CI_POLICY_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"item_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "block", _slug(m.group(2), f"sec_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(3)}_{m.group(4)}", f"xml_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "block", _slug(m.group(5), f"top_L{i}"), st)
            elif m.group(6) and indent == 0:
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"key_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_ASTRO_PLOT_RX = re.compile(
    r"^\s*(?:"
    r"([A-Za-z0-9_-]{2,24})\s*=\s*([^\r\n]+)"
    r"|@([A-Za-z0-9_ .:-]+)"
    r"|(plot|replot|set|unset|subroutine|def|class|func|for|foreach|if)\s+([A-Za-z0-9_.:-]+)"
    r"|([A-Z][A-Z0-9_]{2,24})\s+([^\r\n#]+)"
    r"|(0\)|A\)|B\)|C\)|D\)|H\)|I\)|J\)|K\)|O\)|P\)|Z\))\s+([^\r\n#]+)"
    r")"
)


def extract_astro_sci_plot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1170 Astronomy, photometry & scientific plotting scripts (.sextractor/.galfit/.pyxplot/.xmgrace)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "galfit"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", "!", "//")):
            continue
        m = _ASTRO_PLOT_RX.match(raw)
        if m:
            if m.group(8):
                _append_anchor(anchors, i, "const", _slug(f"comp_{m.group(8)}_{m.group(9)[:18]}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "const", _slug(m.group(3)[:32], f"gr_L{i}"), st)
            elif m.group(4):
                kw = m.group(4).lower()
                kind = "func" if kw in ("subroutine", "def", "func") else ("type" if kw == "class" else "block")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(5)}", f"L{i}"), st)
            elif m.group(1):
                _append_anchor(anchors, i, "const", _slug(m.group(1), f"kv_L{i}"), st)
            elif m.group(6) and (not anchors or i - anchors[-1][0] >= 5):
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"par_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_WM_PROTO_RX = re.compile(
    r"^\s*(?:"
    r"(syntax|package|option|import)\s+([^\r\n;]+)"
    r"|(message|service|enum|oneof|extend)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|rpc\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r"|<template\b[^>]*name=[\"']([^\"']+)[\"']"
    r"|(menu|Function|Button\d+|Color|Cursors|NoTitle|AutoRaise)\s+[\"']?([A-Za-z0-9_ .:-]+)"
    r"|(bspc\s+(?:config|rule|monitor|desktop))\s+([^\r\n]+)"
    r"|([A-Za-z0-9_+{}-]+(?:\s*\+\s*[A-Za-z0-9_{}-]+)*)\s*$"
    r")"
)


def extract_tiling_wm_proto_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1171 Tiling WM keybinds (.sxhkdrc/.bspwmrc/.twmrc) & Protobuf/FAST wire specs."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "sxhkdrc"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", "//", "/*", "<!--")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _WM_PROTO_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(1)}_{m.group(2)[:20]}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "type", _slug(f"{m.group(3)}_{m.group(4)}", f"L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "func", _slug(f"rpc_{m.group(5)}", f"L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "type", _slug(f"template_{m.group(6)}", f"L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(7)}_{m.group(8)[:20]}", f"L{i}"), st)
            elif m.group(9):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(9)}_{m.group(10)[:20]}", f"L{i}"), st)
            elif m.group(11) and indent == 0 and ext == "sxhkdrc":
                _append_anchor(anchors, i, "func", _slug(f"bind_{m.group(11)}", f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
