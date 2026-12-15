"""Prism Tier-234 zero-dependency skeleton extractors (#1152-#1156 -> 1,156 Universal Languages, Prism v28.1):
1. Line-Delimited JSON & Structured Log Specs (.ldjson/.log, #1152)
2. EDA Electrical Rules Check & SPICE3 Netlist Specs (.erc/.spice3, #1153)
3. JS/TS Bundler & Linter Config Specs (.webpack/.rollup/.vite/.esbuild/.babel/.stylelint/.grunt/.gulp/.parcel, #1154)
4. Molecular & Electronic-Structure Simulation Decks (.gromacs/.openmm/.hoomd/.dlpoly/.gaussian/.mrcc/.bagel/.octopus, #1155)
5. L-System, Packrat, FamiTracker Text & Magefile Specs (.lindenmayer/.packrat/.famitracker/.magefile/.whitespace, #1156)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "LDJSON_STRUCT_LOG_SUFFIXES",
    "EDA_ERC_SPICE3_SUFFIXES",
    "JS_BUNDLER_LINTER_CFG_SUFFIXES",
    "MOL_ELEC_SIM_DECK_SUFFIXES",
    "LSYS_PACKRAT_TRACKER_SUFFIXES",
    "extract_ldjson_struct_log_skeleton",
    "extract_eda_erc_spice3_skeleton",
    "extract_js_bundler_linter_cfg_skeleton",
    "extract_mol_elec_sim_deck_skeleton",
    "extract_lsys_packrat_tracker_skeleton",
]

LDJSON_STRUCT_LOG_SUFFIXES: frozenset[str] = frozenset({
    ".ldjson", ".log",
})

EDA_ERC_SPICE3_SUFFIXES: frozenset[str] = frozenset({
    ".erc", ".spice3",
})

JS_BUNDLER_LINTER_CFG_SUFFIXES: frozenset[str] = frozenset({
    ".webpack", ".rollup", ".vite", ".esbuild", ".babel", ".stylelint", ".grunt", ".gulp", ".parcel",
})

MOL_ELEC_SIM_DECK_SUFFIXES: frozenset[str] = frozenset({
    ".gromacs", ".openmm", ".hoomd", ".dlpoly", ".gaussian", ".mrcc", ".bagel", ".octopus",
})

LSYS_PACKRAT_TRACKER_SUFFIXES: frozenset[str] = frozenset({
    ".lindenmayer", ".packrat", ".famitracker", ".magefile", ".whitespace",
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
        part = 0
        while cur <= e:
            ce = min(e, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_L{cur}"
            cnt = seen.get(base_id, 0)
            seen[base_id] = cnt + 1
            eid = base_id if cnt == 0 else f"{base_id}_{cnt + 1}"
            psig = sig if part == 0 else f"{sig} (cont L{cur})"
            out.append(_make_ev(lines, path, kind, eid, cur, ce, psig, band))
            cur = ce + 1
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
    stride: int = 120,
) -> None:
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < stride:
        return
    anchors.append((line_no, kind, name, sig))


_LDJ_LOG_RX = re.compile(
    r"^(?:\{\s*\"([A-Za-z0-9_.-]+)\"\s*:\s*\"?([^\",}\s]{1,32})|"
    r"===+\s*([^=]{2,40})\s*===+|"
    r"\[?(ERROR|FATAL|WARN|WARNING|INFO|PHASE|STEP|STAGE|TEST|PASS|FAIL|SUMMARY)\]?[:\s]+(.{1,40})|"
    r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[^\s]*)\s+(\w+))"
)


def extract_ldjson_struct_log_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ldjson"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st:
            continue
        m = _LDJ_LOG_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(1)}_{m.group(2)}", f"rec_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(3), f"sec_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(4).lower()}_L{i}", f"L{i}"), st)
            elif m.group(6) and (not anchors or (i - anchors[-1][0]) >= 40):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(7).lower()}_L{i}", f"ts_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_ERC_SP3_RX = re.compile(
    r"^(?:\.(SUBCKT|MODEL|PARAM|FUNC|INCLUDE|LIB|TRAN|AC|DC|OP|NOISE|CONTROL|OPTIONS|END|ENDS)\b\s*([^\s]*)|"
    r"(ERC\s+report|Sheet|ErrType|ERROR|WARNING|\*{3,}\s*[A-Za-z]+)\b\s*[:(]?\s*([^\n]{0,36}))",
    re.I,
)


def extract_eda_erc_spice3_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "erc"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or (st.startswith("*") and not st.startswith("***")):
            continue
        m = _ERC_SP3_RX.match(st)
        if m:
            if m.group(1):
                kw = m.group(1).lower()
                if kw not in ("end", "ends"):
                    nm = m.group(2) or f"L{i}"
                    kind = "func" if kw in ("subckt", "func") else ("const" if kw in ("model", "param", "include", "lib") else "block")
                    _append_anchor(anchors, i, kind, _slug(f"{kw}_{nm}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(3)}_{m.group(4)[:20]}", f"erc_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_JS_CFG_RX = re.compile(
    r"^(?:(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function|const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)|"
    r"module\.exports\s*=|"
    r"\"([A-Za-z0-9_@/-]+)\"\s*:|"
    r"([A-Za-z_$][A-Za-z0-9_$]*)\s*:\s*(?:\{|\[|function|\())"
)


def extract_js_bundler_linter_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "webpack"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "/*", "*", "#")):
            continue
        m = _JS_CFG_RX.match(st)
        if m:
            if m.group(1):
                kind = "func" if "function" in st or "=>" in st else "const"
                _append_anchor(anchors, i, kind, _slug(m.group(1), f"sym_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "const", _slug(m.group(2), f"k_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(3), f"sec_L{i}"), st)
            else:
                _append_anchor(anchors, i, "block", f"exports_L{i}", st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_MOL_DECK_RX = re.compile(
    r"^(?:%([A-Za-z][A-Za-z0-9_]*)\b|"
    r"#[pPtTnN]?\s+([A-Za-z0-9_/+-]+)|"
    r"\[\s*([A-Za-z0-9_ -]+)\s*\]|"
    r"(title|cutoff|timestep|steps|ensemble|integrator|temperature|pressure|vdw|coulomb|finish|CalculationMode|Coordinates|Species|Radius|Spacing)\b\s*[:=]?\s*(.*))"
)


def extract_mol_elec_sim_deck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "gromacs"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith((";", "!")):
            continue
        m = _MOL_DECK_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"blk_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "block", _slug(f"route_{m.group(2)}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(3), f"sec_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(m.group(4), f"opt_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_LSYS_RX = re.compile(
    r"^(?:(TRACK|ORDER|PATTERN|INST2A03|MACRO|TITLE|AUTHOR|COPYRIGHT)\b\s*(.*)|"
    r"(axiom|angle|iterations|depth|length|scale)\s*[:=]\s*(.+)|"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:<-|->|::=)\s*(.+)|"
    r"func\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\()"
)


def extract_lsys_packrat_tracker_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "packrat"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//", ";")):
            continue
        m = _LSYS_RX.match(st)
        if m:
            if m.group(1):
                kw = m.group(1).lower()
                arg = (m.group(2) or "").split()[0] if (m.group(2) or "").split() else f"L{i}"
                _append_anchor(anchors, i, "block" if kw in ("track", "pattern", "order") else "const", _slug(f"{kw}_{arg}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "const", _slug(m.group(3), f"p_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "func", _slug(m.group(5), f"rule_L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "func", _slug(m.group(7), f"fn_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
