"""Skeleton extractors for Tier-81 universal OSS languages (stdlib only):
TypeSpec / Cadl API Schema Language (`.tsp`, `.cadl`),
Godot Engine Text Scenes & Resources (`.tscn`, `.tres`),
Yosys RTLIL / BLIF / BENCH Gate-Level Netlists (`.rtlil`, `.blif`, `.bench`),
Windows Resource Scripts & Side-by-Side Manifests (`.rc`, `.manifest`),
and OCamllex / Menhir / Flex / Bison Lexer-Parser Specs (`.mll`, `.mly`, `.flex`, `.bison`).

Expands Prism v12.8 to 391 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_typespec_skeleton",
    "extract_godot_scene_skeleton",
    "extract_rtlil_blif_skeleton",
    "extract_win_rc_manifest_skeleton",
    "extract_ocamllex_menhir_skeleton",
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
# 1. TypeSpec / Cadl API Definition Language (.tsp, .cadl)
# =============================================================================

_TSP_IMP_RX = re.compile(r"^\s*(?:import\s+|using\s+)")
_TSP_DECL_RX = re.compile(
    r"^\s*(?:(?:extern|internal)\s+)*(namespace|model|interface|enum|union|scalar|alias|op|dec|const)\s+([A-Za-z_][A-Za-z0-9_.]*)"
)


def extract_typespec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """TypeSpec / Cadl (`.tsp`, `.cadl`): `import`/`using`, `namespace`, `model`, `interface`, `enum`, `union`, `scalar`, `alias`, `op`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "*", "@")):
            continue
        if _TSP_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "tsp_imports", _sig_from_line(ln)))
            continue
        md = _TSP_DECL_RX.match(ln)
        if md:
            kw, nm = md.group(1), md.group(2)[:28]
            kind = "func" if kw in ("op", "dec") else ("const" if kw in ("alias", "const", "scalar") else "class")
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "tsp_header", b, _sig_from_line(lines[first_c]), unique)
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
# 2. Godot Engine Text Scenes & Resources (.tscn, .tres)
# =============================================================================

_GD_HDR_RX = re.compile(r'^\[(gd_scene|gd_resource|ext_resource|sub_resource|node|connection|resource|editable)\b([^\]]*)\]')
_GD_NAME_RX = re.compile(r'\b(?:name|type|id)\s*=\s*"([^"]+)"')


def extract_godot_scene_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Godot Text Scene & Resource (`.tscn`, `.tres`): `[gd_scene]`/`[ext_resource]`/`[sub_resource]`/`[node]`/`[connection]`/`[resource]` sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        mh = _GD_HDR_RX.match(ln.strip())
        if not mh:
            continue
        sec, rest = mh.group(1), mh.group(2)
        if sec in ("gd_scene", "gd_resource", "ext_resource"):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", f"gd:{sec}", _sig_from_line(ln)))
            continue
        if sec == "connection":
            if not anchors or anchors[-1][2] != "gd:connections":
                anchors.append((i, "func", "gd:connections", _sig_from_line(ln)))
            continue
        mn = _GD_NAME_RX.search(rest)
        nm = mn.group(1)[:26] if mn else sec
        kind = "const" if sec == "sub_resource" else "class"
        anchors.append((i, kind, f"{sec}:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "gd_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, (";", "#"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, (";", "#")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. Yosys RTLIL / BLIF / BENCH Gate-Level Netlists (.rtlil, .blif, .bench)
# =============================================================================

_RTLIL_BLK_RX = re.compile(r"^\s*(?:autoidx\b|(module|cell|process)\s+(\S+)|(\.(?:model|inputs|outputs|names|latch|subckt|gate|clock))\b(?:\s+(\S+))?)")
_BENCH_IO_RX = re.compile(r"^\s*(INPUT|OUTPUT)\s*\(")
_BENCH_GATE_RX = re.compile(r"^\s*([A-Za-z0-9_.\[\]-]+)\s*=\s*([A-Z0-9_]+)\s*\(")


def extract_rtlil_blif_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Yosys RTLIL / BLIF / BENCH (`.rtlil`, `.blif`, `.bench`): `module`/`cell`/`process`, `.model`/`.inputs`/`.names`/`.subckt`, or `INPUT`/`OUTPUT`/gate clusters."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_bench = path.lower().endswith(".bench")
    anchors: list[tuple[int, str, str, str]] = []
    if is_bench:
        last_gate_i = -1000
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            if _BENCH_IO_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "bench_io", _sig_from_line(ln)))
            elif _BENCH_GATE_RX.match(ln):
                if i - last_gate_i >= 45 or not anchors or anchors[-1][1] == "imports":
                    mg = _BENCH_GATE_RX.match(ln)
                    anchors.append((i, "func", f"gate:{mg.group(1)[:24]}", _sig_from_line(ln)))
                    last_gate_i = i
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            m = _RTLIL_BLK_RX.match(ln)
            if not m:
                continue
            if s.startswith("autoidx"):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "rtlil_header", _sig_from_line(ln)))
            elif m.group(1):
                kw, nm = m.group(1), m.group(2).lstrip("\\")[:26]
                kind = "class" if kw == "module" else ("func" if kw == "process" else "const")
                anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
            elif m.group(3):
                dirk, nm = m.group(3).lstrip("."), (m.group(4) or m.group(3).lstrip("."))[:26]
                if dirk in ("inputs", "outputs", "clock"):
                    if not anchors or anchors[-1][1] != "imports":
                        anchors.append((i, "imports", f"blif:{dirk}", _sig_from_line(ln)))
                else:
                    kind = "class" if dirk == "model" else "func"
                    anchors.append((i, kind, f"{dirk}:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "netlist_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "attribute "))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "attribute ")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Windows Resource Scripts & Side-by-Side Manifests (.rc, .manifest)
# =============================================================================

_RC_IMP_RX = re.compile(r"^\s*(?:#\s*(?:include|define|pragma)\b|LANGUAGE\b)")
_RC_RES_RX = re.compile(
    r"^\s*(?:([A-Za-z0-9_.\"]+)[ \t]+)?(DIALOGEX|DIALOG|MENU|MENUEX|STRINGTABLE|VERSIONINFO|ACCELERATORS|TOOLBAR|BITMAP|ICON|CURSOR|RCDATA|TYPELIB|DESIGNINFO)\b",
    re.IGNORECASE,
)
_MAN_TAG_RX = re.compile(r"^\s*<(?:[A-Za-z0-9_-]+:)?(assembly|assemblyIdentity|dependency|trustInfo|compatibility|application|windowsSettings|file|comClass)\b")


def extract_win_rc_manifest_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Windows Resource Scripts & Manifests (`.rc`, `.manifest`): `#include`/`LANGUAGE`, `DIALOGEX`/`MENU`/`STRINGTABLE`/`VERSIONINFO`, or `<assembly>`/`<dependency>`/`<trustInfo>`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_man = path.lower().endswith(".manifest")
    anchors: list[tuple[int, str, str, str]] = []
    if is_man:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("<!--"):
                continue
            if s.startswith("<?xml"):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "xml_decl", _sig_from_line(ln)))
                continue
            mt = _MAN_TAG_RX.match(ln)
            if mt:
                tag = mt.group(1)
                anchors.append((i, "imports" if tag == "assemblyIdentity" else "class", f"manifest:{tag}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith(("//", "/*", "*")):
                continue
            if _RC_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "rc_header", _sig_from_line(ln)))
                continue
            mr = _RC_RES_RX.match(ln)
            if mr:
                rid = (mr.group(1) or mr.group(2)).strip('"')[:24]
                rtype = mr.group(2).upper()
                kind = "const" if rtype in ("BITMAP", "ICON", "CURSOR", "RCDATA", "TYPELIB") else "class"
                anchors.append((i, kind, f"{rtype.lower()}:{rid}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "rc_doc", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    pfx = ("<!--",) if is_man else ("//", "/*", "*")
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
# 5. OCamllex / Menhir / Flex / Bison Lexer-Parser Specs (.mll, .mly, .flex, .bison)
# =============================================================================

_MLL_HDR_RX = re.compile(r"^\s*(?:%(?:token|type|start|left|right|nonassoc|public|parameter|inline|option|define|code|union)\b|%%|%\s*\{)")
_MLL_RULE_RX = re.compile(r"^\s*(?:(rule|and|let)\s+([a-z_][A-Za-z0-9_']*)\b|(%public\s+)?([a-z_][A-Za-z0-9_']*(?:\([^)]*\))?)\s*:)")


def extract_ocamllex_menhir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """OCamllex / Menhir / Flex / Bison (`.mll`, `.mly`, `.flex`, `.bison`): `%token`/`%start`/`%%`, `rule`/`and`/`let` lexers, and `prod:` grammar rules."""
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
        if not s or s.startswith(("(*", "//", "/*", "*")):
            continue
        if brace == 0:
            if _MLL_HDR_RX.match(ln):
                if s == "%%":
                    anchors.append((i, "class", f"grammar_sec_{len(anchors)+1}", _sig_from_line(ln)))
                elif not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "parser_decls", _sig_from_line(ln)))
            else:
                mr = _MLL_RULE_RX.match(ln)
                if mr:
                    if mr.group(1):
                        kw, nm = mr.group(1), mr.group(2)[:28]
                        kind = "const" if kw == "let" else "func"
                        anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
                    elif mr.group(4):
                        nm = mr.group(4).split("(", 1)[0][:28]
                        anchors.append((i, "func", f"prod:{nm}", _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "lex_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("(*", "//", "/*", "*"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("(*", "//", "/*", "*")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
