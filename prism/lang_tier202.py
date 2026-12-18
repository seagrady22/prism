"""Prism Tier-202 zero-dependency skeleton extractors (#992-#996 -> 996 Universal Languages, Prism v24.9):
1. CoffeeScript Object Notation (.cson, #992)
2. JavaScript Underscore/EJS JST Templates (.jst, #993)
3. Ada GNAT Library Interface & Config Pragmas (.ali/.adc, #994)
4. Procmail Mail Filters & Exim4 Router Specs (.procmail/.exim4, #995)
5. Radare2 Reverse-Engineering Scripts & Valgrind/Perf Logs (.radare2/.valgrind/.pprof/.prof, #996)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    chunk_fallback_part as _chunk_fallback,
    emit_anchored as _emit_anchored,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "CSON_CONFIG_SUFFIXES",
    "JS_JST_TEMPLATE_SUFFIXES",
    "ADA_GNAT_ALI_ADC_SUFFIXES",
    "PROCMAIL_EXIM4_SUFFIXES",
    "RADARE2_VALGRIND_PROF_SUFFIXES",
    "extract_cson_config_skeleton",
    "extract_js_jst_template_skeleton",
    "extract_ada_gnat_ali_adc_skeleton",
    "extract_procmail_exim4_skeleton",
    "extract_radare2_valgrind_prof_skeleton",
]

CSON_CONFIG_SUFFIXES: frozenset[str] = frozenset({
    ".cson",
})

JS_JST_TEMPLATE_SUFFIXES: frozenset[str] = frozenset({
    ".jst",
})

ADA_GNAT_ALI_ADC_SUFFIXES: frozenset[str] = frozenset({
    ".ali", ".adc",
})

PROCMAIL_EXIM4_SUFFIXES: frozenset[str] = frozenset({
    ".procmail", ".exim4",
})

RADARE2_VALGRIND_PROF_SUFFIXES: frozenset[str] = frozenset({
    ".radare2", ".valgrind", ".pprof", ".prof",
})


# ---------------------------------------------------------------------------
# 1. CoffeeScript Object Notation (.cson, #992)
# ---------------------------------------------------------------------------
_CSON_KEY_RX = re.compile(r"""^(?:  )?(?:'([^']+)'|"([^"]+)"|([A-Za-z0-9_.*-]+))\s*:""")


def extract_cson_config_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        m = _CSON_KEY_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2) or m.group(3)
            is_top = not ln[0].isspace()
            if is_top or not anchors or (idx - anchors[-1][0]) >= 6:
                anchors.append((idx, "class" if is_top else "config", f"key_{_slug(nm)}", s))
    return _emit_anchored(lines, path, "cson", band or "CONFIG", anchors)


# ---------------------------------------------------------------------------
# 2. JavaScript Underscore/EJS JST Templates (.jst, #993)
# ---------------------------------------------------------------------------
_JST_BLK_RX = re.compile(r"^\s*(?:<%[-=]?\s*(function|if|for|while|switch|var|let|const)\b|<([a-zA-Z][a-zA-Z0-9-]*)\b[^>]*\b(?:id|class)=[\"']([^\"']+)[\"'])")


def extract_js_jst_template_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("<!--", "<%#")):
            continue
        m = _JST_BLK_RX.match(ln)
        if m:
            if m.group(1):
                if m.group(1) == "function" or not anchors or (idx - anchors[-1][0]) >= 8:
                    anchors.append((idx, "function" if m.group(1) == "function" else "block", f"jst_{m.group(1)}_L{idx}", s))
            elif m.group(2) and (not anchors or (idx - anchors[-1][0]) >= 10):
                anchors.append((idx, "block", f"el_{_slug(m.group(2))}_{_slug(m.group(3))}", s))
    return _emit_anchored(lines, path, "jst", band or "WEB", anchors)


# ---------------------------------------------------------------------------
# 3. Ada GNAT Library Interface & Config Pragmas (.ali/.adc, #994)
# ---------------------------------------------------------------------------
_ALI_REC_RX = re.compile(r"^([VUMWPDX])\s+(\S+)")
_ADC_PRAGMA_RX = re.compile(r"^\s*pragma\s+([A-Za-z0-9_]+)\s*(?:\(([^)]*)\))?", re.IGNORECASE)


def extract_ada_gnat_ali_adc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "ali"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("--"):
            continue
        if ext == ".adc":
            m = _ADC_PRAGMA_RX.match(ln)
            if m and (not anchors or (idx - anchors[-1][0]) >= 6 or m.group(1).lower() in ("restrictions", "profile", "assertion_policy")):
                anchors.append((idx, "config", f"pragma_{_slug(m.group(1))}", s))
            continue
        m_a = _ALI_REC_RX.match(ln)
        if m_a and m_a.group(1) in ("V", "U", "D", "X"):
            tag, arg = m_a.group(1), m_a.group(2)
            if tag in ("V", "U", "X") or not anchors or (idx - anchors[-1][0]) >= 15:
                anchors.append((idx, "class" if tag == "U" else "block", f"rec_{tag}_{_slug(arg)}", s))
    return _emit_anchored(lines, path, pfx, band or "BUILD", anchors)


# ---------------------------------------------------------------------------
# 4. Procmail Mail Filters & Exim4 Router Specs (.procmail/.exim4, #995)
# ---------------------------------------------------------------------------
_PROCMAIL_REC_RX = re.compile(r"^\s*(:0\S*|INCLUDERC\s*=|[A-Z_][A-Z0-9_]*\s*=)")
_EXIM_SEC_RX = re.compile(r"^\s*(begin\s+\w+|[a-z][a-z0-9_]*\s*:)\s*$")


def extract_procmail_exim4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "procmail"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if ext == ".exim4":
            m = _EXIM_SEC_RX.match(ln)
            if m:
                tok = m.group(1).strip().rstrip(":")
                anchors.append((idx, "class" if tok.startswith("begin") else "config", f"{_slug(tok)}", s))
            continue
        m_p = _PROCMAIL_REC_RX.match(ln)
        if m_p:
            tok = m_p.group(1)
            if tok.startswith(":0") or tok.startswith("INCLUDERC") or not anchors or (idx - anchors[-1][0]) >= 8:
                kind = "imports" if tok.startswith("INCLUDERC") else ("function" if tok.startswith(":0") else "config")
                anchors.append((idx, kind, f"{_slug(tok)}_L{idx}", s))
    return _emit_anchored(lines, path, pfx, band or "NET", anchors)


# ---------------------------------------------------------------------------
# 5. Radare2 Reverse-Engineering Scripts & Valgrind/Perf Logs (#996)
# ---------------------------------------------------------------------------
_R2_CMD_RX = re.compile(r"^\s*(s\s+\S+|af\w*\s+\S+|f\s+\S+|pdf\b|wa\b|wx\b|eco\b|e\s+[a-z0-9_.]+=)")
_VG_HDR_RX = re.compile(r"^==\d+==\s+(Invalid\s+\w+|Conditional\s+jump|HEAP\s+SUMMARY|LEAK\s+SUMMARY|ERROR\s+SUMMARY|definitely\s+lost|Memcheck)")


def extract_radare2_valgrind_prof_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "radare2"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if ext != ".radare2":
            m = _VG_HDR_RX.match(s)
            if m:
                anchors.append((idx, "block", f"vg_{_slug(m.group(1))}_L{idx}", s))
            continue
        m_r = _R2_CMD_RX.match(ln)
        if m_r and (not anchors or (idx - anchors[-1][0]) >= 6 or s.startswith(("af", "pdf"))):
            anchors.append((idx, "function" if s.startswith(("af", "pdf")) else "config", f"r2_{_slug(m_r.group(1))}_L{idx}", s))
    return _emit_anchored(lines, path, pfx, band or "DEBUG", anchors)
