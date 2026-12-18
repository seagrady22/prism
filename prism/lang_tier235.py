"""Prism Tier-235 zero-dependency skeleton extractors (#1157-#1161 -> 1,161 Universal Languages, Prism v28.2):
1. KDE Konsole/Kate/KDevelop Config & Keytab Specs (.colorscheme/.keytab/.kateconfig/.kateschema/.kdevelop/.katehlcolor, #1157)
2. .NET App/Web Config & Windows WPR/ETW Specs (.config/.wprp/.etw, #1158)
3. Sublime SBNF Syntax Grammar & B4 Specs (.sbnf/.b4, #1159)
4. Cito (Ć) Transpiler & CoreImage Kernel Specs (.ci, #1160)
5. Modern Linter, Spellcheck & TerraformIgnore Specs (.terraformignore/.cspell/.codespellrc/.taplo/.biome/.oxlint/.pytest/.black/.pre-commit, #1161)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_cont as _anchors_to_events,
    append_anchor_stride as _append_anchor,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "KDE_KONSOLE_KATE_SUFFIXES",
    "DOTNET_WPR_CONFIG_SUFFIXES",
    "SUBLIME_SBNF_B4_SUFFIXES",
    "CITO_COREIMAGE_SUFFIXES",
    "LINTER_IGNORE_POLICY_SUFFIXES",
    "extract_kde_konsole_kate_skeleton",
    "extract_dotnet_wpr_config_skeleton",
    "extract_sublime_sbnf_b4_skeleton",
    "extract_cito_coreimage_skeleton",
    "extract_linter_ignore_policy_skeleton",
]

KDE_KONSOLE_KATE_SUFFIXES: frozenset[str] = frozenset({
    ".colorscheme", ".keytab", ".kateconfig", ".kateschema", ".kdevelop", ".katehlcolor",
})

DOTNET_WPR_CONFIG_SUFFIXES: frozenset[str] = frozenset({
    ".config", ".wprp", ".etw",
})

SUBLIME_SBNF_B4_SUFFIXES: frozenset[str] = frozenset({
    ".sbnf", ".b4",
})

CITO_COREIMAGE_SUFFIXES: frozenset[str] = frozenset({
    ".ci",
})

LINTER_IGNORE_POLICY_SUFFIXES: frozenset[str] = frozenset({
    ".terraformignore", ".cspell", ".codespellrc", ".taplo", ".biome", ".oxlint", ".pytest", ".black", ".pre-commit",
})


_KDE_RX = re.compile(
    r"^(?:\[([^\]]+)\]\s*$|"
    r"(keyboard)\s+\"([^\"]+)\"|"
    r"(key)\s+([A-Za-z0-9_+*-]+)\s*:|"
    r"([A-Za-z0-9_.-]+)\s*=\s*(.+))"
)


def extract_kde_konsole_kate_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "colorscheme"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("#"):
            continue
        m = _KDE_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"sec_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "block", _slug(f"kbd_{m.group(3)}", f"L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(f"key_{m.group(5)}", f"L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"kv_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_NETCFG_RX = re.compile(
    r"^(?:<(configuration|configSections|appSettings|connectionStrings|startup|runtime|system\.web|system\.webServer|system\.serviceModel|system\.diagnostics|entityFramework|nlog|log4net|Profile|Profiles|EventProvider|EventCollector|SystemCollector|HeapCollector|WindowsPerformanceRecorder)\b[^>]*(?:(?:Name|Id)\s*=\s*['\"]([^'\"]+)['\"])?|"
    r"\[([^\]]+)\]\s*$|"
    r"([A-Za-z0-9_.-]+)\s*=\s*(.+))"
)


def extract_dotnet_wpr_config_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "config"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", ";", "<!--")):
            continue
        m = _NETCFG_RX.match(st)
        if m:
            if m.group(1):
                tag, nm = m.group(1), m.group(2) or f"L{i}"
                _append_anchor(anchors, i, "block", _slug(f"{tag}_{nm}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(3), f"sec_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(m.group(4), f"kv_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_SBNF_RX = re.compile(
    r"^(?:([A-Za-z_][A-Za-z0-9_-]*)\s*(?:\[[^\]]*\])?\s*:\s*(.*)|"
    r"([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(.+)|"
    r"([A-Za-z_][A-Za-z0-9_-]*)\s*\{)"
)


def extract_sublime_sbnf_b4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "sbnf"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.rstrip()
        st = s.strip()
        if not st or st.startswith(("#", "//")):
            continue
        m = _SBNF_RX.match(s)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "func", _slug(m.group(1), f"rule_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "const", _slug(m.group(3), f"var_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "block", _slug(m.group(5), f"blk_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_CITO_RX = re.compile(
    r"^(?:(?:public|internal|protected|private|abstract|sealed|static|virtual|override|const)\s+)*"
    r"(?:(class|enum|struct|interface)\s+([A-Za-z_][A-Za-z0-9_]*)|"
    r"(?:kernel\s+)?([A-Za-z_][A-Za-z0-9_<>\[\]?!*]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\()"
)


def extract_cito_coreimage_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ci"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "/*", "*", "#")):
            continue
        m = _CITO_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "class", _slug(m.group(2), f"cls_L{i}"), st)
            elif m.group(4) and m.group(4) not in ("if", "for", "while", "switch", "catch", "return", "sizeof"):
                _append_anchor(anchors, i, "func", _slug(m.group(4), f"fn_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_LINT_IGN_RX = re.compile(
    r"^(?:\[([^\]]+)\]\s*$|"
    r"\"([A-Za-z0-9_@./-]+)\"\s*:|"
    r"([A-Za-z0-9_.-]+)\s*[:=]\s*(.+)|"
    r"(!?[A-Za-z0-9_.*?/-]+))"
)


def extract_linter_ignore_policy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "terraformignore"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//", ";")):
            continue
        m = _LINT_IGN_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"sec_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "const", _slug(m.group(2), f"k_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "const", _slug(m.group(3), f"opt_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "const", _slug(m.group(5), f"pat_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
