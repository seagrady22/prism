"""Prism Tier-231 zero-dependency skeleton extractors (#1137-#1141 -> 1,141 Universal Languages, Prism v27.8):
1. Debian Init, Substvars & Logcheck Ops Specs (.init/.substvars/.logcheck, #1137)
2. Code Coverage & Test Report Specs (.cover/.cov/.jacoco/.clover/.cobertura/.junit/.xunit, #1138)
3. SQLFluff & ASDF Runtime Tooling Specs (.sqlfluff/.asdf, #1139)
4. Component Pascal, Modula-2 & CLU Module Specs (.cp/.mod2/.equ/.spc, #1140)
5. IBM S/370 HLASM & ISPF Panel/Skeleton Specs (.s370/.pan/.skel, #1141)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "DEBIAN_INIT_LOGCHECK_SUFFIXES",
    "COVERAGE_TEST_REPORT_SUFFIXES",
    "SQLFLUFF_ASDF_CFG_SUFFIXES",
    "COMPPASCAL_MOD2_CLU_SUFFIXES",
    "IBM_S370_ISPF_SUFFIXES",
    "extract_debian_init_logcheck_skeleton",
    "extract_coverage_test_report_skeleton",
    "extract_sqlfluff_asdf_cfg_skeleton",
    "extract_comppascal_mod2_clu_skeleton",
    "extract_ibm_s370_ispf_skeleton",
]

DEBIAN_INIT_LOGCHECK_SUFFIXES: frozenset[str] = frozenset({
    ".init", ".substvars", ".logcheck",
})

COVERAGE_TEST_REPORT_SUFFIXES: frozenset[str] = frozenset({
    ".cover", ".cov", ".jacoco", ".clover", ".cobertura", ".junit", ".xunit",
})

SQLFLUFF_ASDF_CFG_SUFFIXES: frozenset[str] = frozenset({
    ".sqlfluff", ".asdf",
})

COMPPASCAL_MOD2_CLU_SUFFIXES: frozenset[str] = frozenset({
    ".cp", ".mod2", ".equ", ".spc",
})

IBM_S370_ISPF_SUFFIXES: frozenset[str] = frozenset({
    ".s370", ".pan", ".skel",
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


_INIT_RX = re.compile(
    r"^(?:###\s+(BEGIN|END)\s+INIT\s+INFO|"
    r"(?:function\s+)?([A-Za-z_][A-Za-z0-9_-]*)\s*\(\s*\)\s*\{?|"
    r"([A-Za-z0-9_.:-]+)\s*=\s*(.*)|"
    r"(\^\\w\+|^\^[^\s]{4,}))"
)


def extract_debian_init_logcheck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "init"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.rstrip()
        st = s.strip()
        if not st or (st.startswith("#") and not st.startswith("### ")):
            continue
        m = _INIT_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", f"init_info_{m.group(1).lower()}", st)
            elif m.group(2) and not s[0].isspace():
                _append_anchor(anchors, i, "func", _slug(m.group(2), f"fn_L{i}"), st)
            elif m.group(3) and not s[0].isspace():
                _append_anchor(anchors, i, "const", _slug(m.group(3), f"var_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "const", f"rule_L{i}", st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_COV_RX = re.compile(
    r"^(?:mode:\s*(\w+)|"
    r"([^\s:]+):(\d+)\.\d+,\d+\.\d+\s+\d+\s+\d+|"
    r"<(testsuite|testsuites|testcase|package|class|file|report|coverage|assembly|collection|test)\b[^>]*(?:name\s*=\s*['\"]([^'\"]+)['\"])?)"
)


def extract_coverage_test_report_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cover"
    anchors: list[tuple[int, str, str, str]] = []
    last_file = ""
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st:
            continue
        m = _COV_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "const", f"mode_{m.group(1)}", st)
            elif m.group(2):
                f = m.group(2)
                if f != last_file:
                    last_file = f
                    _append_anchor(anchors, i, "block", _slug(os.path.basename(f), f"f_L{i}"), st)
            elif m.group(4):
                tag = m.group(4)
                nm = m.group(5) or f"L{i}"
                kind = "class" if tag in ("testsuite", "package", "class", "assembly", "collection") else "block"
                _append_anchor(anchors, i, kind, _slug(f"{tag}_{nm}", f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_FLUFF_RX = re.compile(
    r"^(?:\[([^\]]+)\]\s*$|"
    r"([A-Za-z0-9_.-]+)\s*=\s*(.+)|"
    r"([a-z][a-z0-9_-]+)\s+([0-9][^\s]*))"
)


def extract_sqlfluff_asdf_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "sqlfluff"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", ";")):
            continue
        m = _FLUFF_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"sec_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "const", _slug(m.group(2), f"k_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(4)}_{m.group(5)}", f"t_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_CP_MOD2_RX = re.compile(
    r"^(?:(?:DEFINITION\s+|IMPLEMENTATION\s+)?(MODULE|PROGRAM)\s+([A-Za-z_][A-Za-z0-9_.]*)|"
    r"(PROCEDURE|FUNCTION)\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)|"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(cluster|proc|iter|proctype|itertype|record|oneof|struct)\b|"
    r"(IMPORT|CONST|TYPE|VAR|BEGIN)\b\s*([^;]*))"
)


def extract_comppascal_mod2_clu_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cp"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.rstrip()
        st = s.strip()
        if not st or st.startswith(("(*", "%", "//")):
            continue
        m = _CP_MOD2_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "class", _slug(m.group(2), f"mod_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "func", _slug(m.group(4), f"proc_L{i}"), st)
            elif m.group(5):
                kw = m.group(6)
                kind = "class" if kw in ("cluster", "record", "struct", "oneof") else "func"
                _append_anchor(anchors, i, kind, _slug(m.group(5), f"clu_L{i}"), st)
            elif m.group(7) and not s[0].isspace():
                kw = m.group(7)
                kind = "imports" if kw == "IMPORT" else ("const" if kw in ("CONST", "TYPE", "VAR") else "block")
                _append_anchor(anchors, i, kind, _slug(f"{kw.lower()}_L{i}", f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_S370_ISPF_RX = re.compile(
    r"^(?:\)(ATTR|BODY|INIT|REINIT|PROC|HELP|END|MODEL|AREA|PNTS|LIST|SEL|ENDSEL|DOT|ENDDOT|SET|IM|DEFAULT|BLANK)\b\s*(.*)|"
    r"([A-Z@#$][A-Z0-9@#$]{0,7})\s+(CSECT|DSECT|RSECT|START|MACRO|ENTRY|EXTRN|EQU|DC|DS|USING)\b|"
    r"\s+(MACRO|MEND|TITLE|EJECT|PRINT|COPY)\b\s*(.*))"
)


def extract_ibm_s370_ispf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "s370"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.rstrip()
        st = s.strip()
        if not st or st.startswith(("*", "/*", ")CM")):
            continue
        m = _S370_ISPF_RX.match(s)
        if m:
            if m.group(1):
                sec = m.group(1).lower()
                arg = (m.group(2) or "").split()[0] if (m.group(2) or "").split() else f"L{i}"
                _append_anchor(anchors, i, "block", _slug(f"{sec}_{arg}", f"L{i}"), st)
            elif m.group(3):
                sym, op = m.group(3), m.group(4)
                kind = "class" if op in ("CSECT", "DSECT", "RSECT", "START") else ("func" if op in ("MACRO", "ENTRY") else "const")
                _append_anchor(anchors, i, kind, _slug(f"{sym}_{op.lower()}", f"L{i}"), st)
            elif m.group(5):
                op = m.group(5).lower()
                _append_anchor(anchors, i, "func" if op == "macro" else "block", _slug(f"{op}_L{i}", f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
