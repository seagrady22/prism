"""Prism Tier-185 zero-dependency skeleton extractors (#907-#911 -> 911 Universal Languages, Prism v23.2):
1. Blackmagic Fusion Macros, RenderMan/OSL Compiled Headers & Houdini VCC (.setting/.vcc/.oso/.slo, #907)
2. PL/pgSQL Standalone Routines, Oracle Package .pck, API Blueprint MSON & Bebop (.plpgsql/.pck/.mson/.bop/.asam, #908)
3. CMake CTest/CPack Configs, Verilog-A .vloga, OpenCRG & IBIS Package (.ctest/.cpack/.vloga/.crg/.pkg/.ebd, #909)
4. FIGlet/TOIlet ASCII Font Specs, Svgbob Diagrams & Screenplay Markdown (.flf/.tlf/.svgbob/.spmd, #910)
5. KUKA/Industrial Robot .src Programs & GNU Radio .flowgraph (.src/.flowgraph, #911)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "FUSION_VFX_MACRO_SUFFIXES",
    "PLPGSQL_MSON_BEBOP_SUFFIXES",
    "CTEST_VLOGA_IBIS_SUFFIXES",
    "FIGLET_SVGBOB_SPMD_SUFFIXES",
    "KUKA_SRC_FLOWGRAPH_SUFFIXES",
    "extract_fusion_vfx_macro_skeleton",
    "extract_plpgsql_mson_bebop_skeleton",
    "extract_ctest_vloga_ibis_skeleton",
    "extract_figlet_svgbob_spmd_skeleton",
    "extract_kuka_src_flowgraph_skeleton",
]

FUSION_VFX_MACRO_SUFFIXES: frozenset[str] = frozenset({
    ".setting", ".vcc", ".oso", ".slo",
})

PLPGSQL_MSON_BEBOP_SUFFIXES: frozenset[str] = frozenset({
    ".plpgsql", ".pck", ".mson", ".bop", ".asam",
})

CTEST_VLOGA_IBIS_SUFFIXES: frozenset[str] = frozenset({
    ".ctest", ".cpack", ".vloga", ".crg", ".pkg", ".ebd",
})

FIGLET_SVGBOB_SPMD_SUFFIXES: frozenset[str] = frozenset({
    ".flf", ".tlf", ".svgbob", ".spmd",
})

KUKA_SRC_FLOWGRAPH_SUFFIXES: frozenset[str] = frozenset({
    ".src", ".flowgraph",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, pfx: str, band: str | None, max_chunk: int = 160) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    evs: list[SkeletonEvent] = []
    cur, idx = 1, 1
    while cur <= n:
        end = min(n, cur + max_chunk - 1)
        sig = next((lines[k - 1] for k in range(cur, end + 1) if lines[k - 1].strip()), f"{pfx} part {idx}")
        evs.append(_make_ev(lines, path, "block", f"{pfx}:part_{idx}", cur, end, sig, band))
        cur, idx = end + 1, idx + 1
    return tuple(evs)


def _emit_anchored(
    lines: list[str],
    path: str,
    pfx: str,
    band: str | None,
    anchors: list[tuple[int, str, str, str]],
) -> tuple[SkeletonEvent, ...]:
    if not anchors:
        return _chunk_fallback(lines, path, pfx, band)
    n = len(lines)
    evs: list[SkeletonEvent] = []
    seen: dict[str, int] = {}

    def _uniq(base: str) -> str:
        c = seen.get(base, 0) + 1
        seen[base] = c
        return base if c == 1 else f"{base}_{c}"

    if anchors[0][0] > 1:
        end_h = anchors[0][0] - 1
        while end_h > 1 and not lines[end_h - 1].strip():
            end_h -= 1
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sub, part = 1, 1
            while sub <= end_h:
                sub_e = min(end_h, sub + 240 - 1)
                sig = next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), f"{pfx} header")
                eid = _uniq(f"{pfx}:header" if part == 1 else f"{pfx}:header_p{part}")
                evs.append(_make_ev(lines, path, "imports" if part == 1 else "block", eid, sub, sub_e, sig, band))
                sub, part = sub_e + 1, part + 1

    for i, (start, kind, name, sig) in enumerate(anchors):
        end = (anchors[i + 1][0] - 1) if (i + 1 < len(anchors)) else n
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 > 420:
            sub, part = start, 1
            while sub <= end:
                sub_e = min(end, sub + 240 - 1)
                eid = _uniq(f"{pfx}:{name}" if part == 1 else f"{pfx}:{name}_p{part}")
                ssig = sig if part == 1 else next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), sig)
                evs.append(_make_ev(lines, path, kind if part == 1 else "block", eid, sub, sub_e, ssig, band))
                sub, part = sub_e + 1, part + 1
        else:
            evs.append(_make_ev(lines, path, kind, _uniq(f"{pfx}:{name}"), start, end, sig, band))
    return tuple(evs)


# ---------------------------------------------------------------------------
# 1. Blackmagic Fusion Macros, RenderMan/OSL Compiled Headers & Houdini VCC (#907)
# ---------------------------------------------------------------------------
_FUSION_NODE_RX = re.compile(r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:MacroOperator|GroupOperator|[A-Z][A-Za-z0-9_.]*)\s*\{|(Tools|Inputs|Outputs|UserControls)\s*=\s*ordered\(\)\s*\{)")
_OSO_RX = re.compile(r"^\s*(OpenShadingLanguage|surface|shader|displacement|volume|param|oparam|code)\s+([^\s]+)")


def extract_fusion_vfx_macro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "setting"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext == "setting":
        for idx, line in enumerate(lines, 1):
            m = _FUSION_NODE_RX.match(line)
            if m and len(anchors) < 120:
                nm = _slug(m.group(1) or m.group(2), f"node_{idx}")
                anchors.append((idx, "class" if m.group(1) else "block", nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        m = _OSO_RX.match(line)
        if m:
            kw, nm = m.group(1), _slug(m.group(2), f"{m.group(1)}_{idx}")
            anchors.append((idx, "func" if kw in {"code", "shader", "surface"} else "const", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. PL/pgSQL Standalone Routines, Oracle .pck, API Blueprint MSON & Bebop (#908)
# ---------------------------------------------------------------------------
_PLSQL_RX = re.compile(
    r"^\s*(?:CREATE\s+(?:OR\s+REPLACE\s+)?(?:PACKAGE(?:\s+BODY)?|FUNCTION|PROCEDURE|TRIGGER|TYPE|VIEW)|"
    r"(?:FUNCTION|PROCEDURE)\s+)([A-Za-z0-9_.\"`$]+)",
    re.I,
)
_BOP_RX = re.compile(r"^\s*(?:(import)\s+\"([^\"]+)\"|(?:readonly\s+)?(struct|message|enum|union|service|const)\s+([A-Za-z_][A-Za-z0-9_]*))")
_MSON_RX = re.compile(r"^\s*(?:#{1,4}\s+(.+)|-\s*([A-Za-z0-9_ -]+)\s*\([^)]+\)\s*$)")


def extract_plpgsql_mson_bebop_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "plpgsql"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    if ext == "bop":
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith(("//", "/*")):
                continue
            m = _BOP_RX.match(line)
            if m:
                if m.group(1):
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                else:
                    kw, nm = m.group(3), _slug(m.group(4), f"{m.group(3)}_{idx}")
                    anchors.append((idx, "const" if kw == "const" else "class", nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext == "mson":
        for idx, line in enumerate(lines, 1):
            m = _MSON_RX.match(line)
            if m:
                nm = _slug(m.group(1) or m.group(2), f"sec_{idx}")
                anchors.append((idx, "class" if m.group(1) else "const", nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("--", "/*")):
            continue
        m = _PLSQL_RX.match(line)
        if m:
            nm = _slug(m.group(1), f"routine_{idx}")
            anchors.append((idx, "class" if "package" in s.lower() or "type" in s.lower() else "func", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. CMake CTest/CPack Configs, Verilog-A .vloga, OpenCRG & IBIS Package (#909)
# ---------------------------------------------------------------------------
_CTEST_RX = re.compile(r"^\s*(function|macro|set|include|ctest_[a-z_]+|add_test)\s*\(\s*([A-Za-z0-9_.-]+)?", re.I)
_VLOGA_RX = re.compile(r"^\s*(?:(`include)\s+([^\s]+)|(module|discipline|nature|analog\s+function)\s+([A-Za-z_][A-Za-z0-9_]*))")
_IBIS_CRG_RX = re.compile(r"^\s*(?:\[([A-Za-z0-9_ -]+)\]|\$([A-Z0-9_]+))")


def extract_ctest_vloga_ibis_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ctest"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    if ext in {"ctest", "cpack"}:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            m = _CTEST_RX.match(line)
            if m:
                kw = m.group(1).lower()
                arg = _slug(m.group(2) or kw, f"{kw}_{idx}")
                if kw == "include":
                    if not imp_seen:
                        anchors.append((idx, "imports", "includes", line))
                        imp_seen = True
                elif kw in {"function", "macro"}:
                    anchors.append((idx, "func", arg, line))
                elif kw.startswith("ctest_") or kw == "add_test":
                    anchors.append((idx, "func", f"{kw}_{arg}", line))
                elif len(anchors) < 40:
                    anchors.append((idx, "const", arg, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext == "vloga":
        for idx, line in enumerate(lines, 1):
            m = _VLOGA_RX.match(line)
            if m:
                if m.group(1):
                    if not imp_seen:
                        anchors.append((idx, "imports", "includes", line))
                        imp_seen = True
                else:
                    kw, nm = m.group(3), _slug(m.group(4), f"mod_{idx}")
                    anchors.append((idx, "func" if "function" in kw else "class", nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        m = _IBIS_CRG_RX.match(line)
        if m and len(anchors) < 100:
            nm = _slug(m.group(1) or m.group(2), f"sec_{idx}")
            anchors.append((idx, "block", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. FIGlet/TOIlet ASCII Font Specs, Svgbob Diagrams & Screenplay Markdown (#910)
# ---------------------------------------------------------------------------
_SPMD_RX = re.compile(r"^\s*(?:#{1,4}\s+(.+)|(?:INT|EXT|INT/EXT|I/E)\.\s+(.+))")


def extract_figlet_svgbob_spmd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "flf"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext == "spmd":
        for idx, line in enumerate(lines, 1):
            m = _SPMD_RX.match(line)
            if m:
                anchors.append((idx, "block", _slug(m.group(1) or m.group(2), f"scene_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext in {"flf", "tlf"}:
        if lines and lines[0].startswith(("flf2a", "tlf2a")):
            anchors.append((1, "const", "font_header", lines[0]))
            if len(lines) > 2:
                anchors.append((2, "block", "glyph_table", lines[1]))
        return _emit_anchored(lines, path, ext, b, anchors)
    return _chunk_fallback(lines, path, ext, b)


# ---------------------------------------------------------------------------
# 5. KUKA/Industrial Robot .src Programs & GNU Radio .flowgraph (#911)
# ---------------------------------------------------------------------------
_KUKA_SRC_RX = re.compile(
    r"^\s*(?:(?:GLOBAL\s+)?(DEF|DEFFCT)\s+(?:[A-Za-z0-9_\[\]]+\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(|"
    r";\s*FOLD\s+([^\n;]{1,60})|"
    r"(?:&ACCESS|&REL|&PARAM)\b|"
    r"(?:subroutine|function|proc|module|section|block)\s+([A-Za-z_][A-Za-z0-9_]*))",
    re.I,
)
_FLOWGRAPH_RX = re.compile(r"^\s*(options|parameters|blocks|connections|metadata)\s*:")


def extract_kuka_src_flowgraph_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "src"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext == "flowgraph":
        for idx, line in enumerate(lines, 1):
            m = _FLOWGRAPH_RX.match(line)
            if m:
                anchors.append((idx, "class", _slug(m.group(1), f"sec_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        m = _KUKA_SRC_RX.match(line)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx, "func", _slug(m.group(2), f"def_{idx}"), line))
            elif m.group(3):
                anchors.append((idx, "block", f"fold_{_slug(m.group(3), str(idx))}", line))
            elif m.group(4):
                anchors.append((idx, "func", _slug(m.group(4), f"fn_{idx}"), line))
    return _emit_anchored(lines, path, ext, b, anchors)


