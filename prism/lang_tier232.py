"""Prism Tier-232 zero-dependency skeleton extractors (#1142-#1146 -> 1,146 Universal Languages, Prism v27.9):
1. Terminal Multiplexer & Shell Config Specs (.zellij/.foot/.screen/.byobu/.urxvt/.pwsh/.nvim, #1142)
2. NBO Archive & PySCF Quantum Chemistry Specs (.47/.pyscf, #1143)
3. Code-Golf & Esoteric Array/Logic Languages (.vyxal/.jelly/.golfscript/.cjam/.05ab1e/.matl/.brachylog/.rockstar, #1144)
4. CI/CD & Frontend Tooling Specs (.jenkins/.tekton/.argo/.azure/.husky/.commitlint/.eslint/.prettier, #1145)
5. NZB XML, SyncTeX & Mail/Security Policy Specs (.nzb/.synctex/.forward/.cyrus/.security, #1146)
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
    "TERM_MUX_SHELL_CFG_SUFFIXES",
    "NBO_ARCHIVE_PYSCF_SUFFIXES",
    "GOLF_ESOLANG_ARRAY_SUFFIXES",
    "CICD_PIPELINE_TOOL_SUFFIXES",
    "NZB_SYNCTEX_POLICY_SUFFIXES",
    "extract_term_mux_shell_cfg_skeleton",
    "extract_nbo_archive_pyscf_skeleton",
    "extract_golf_esolang_array_skeleton",
    "extract_cicd_pipeline_tool_skeleton",
    "extract_nzb_synctex_policy_skeleton",
]

TERM_MUX_SHELL_CFG_SUFFIXES: frozenset[str] = frozenset({
    ".zellij", ".foot", ".screen", ".byobu", ".urxvt", ".pwsh", ".nvim",
})

NBO_ARCHIVE_PYSCF_SUFFIXES: frozenset[str] = frozenset({
    ".47", ".pyscf",
})

GOLF_ESOLANG_ARRAY_SUFFIXES: frozenset[str] = frozenset({
    ".vyxal", ".jelly", ".golfscript", ".cjam", ".05ab1e", ".matl", ".brachylog", ".rockstar",
})

CICD_PIPELINE_TOOL_SUFFIXES: frozenset[str] = frozenset({
    ".jenkins", ".tekton", ".argo", ".azure", ".husky", ".commitlint", ".eslint", ".prettier",
})

NZB_SYNCTEX_POLICY_SUFFIXES: frozenset[str] = frozenset({
    ".nzb", ".synctex", ".forward", ".cyrus", ".security",
})


_TERM_RX = re.compile(
    r"^(?:\[([^\]]+)\]\s*$|"
    r"(layout|keybinds|themes|plugins|ui|pane|tab|floating_panes|function|class|local\s+function)\b\s*([A-Za-z0-9_.-]*)|"
    r"(bind|bindkey|setenv|hardstatus|caption|defscrollback|escape|term|set|let|autocmd|nnoremap|inoremap|vnoremap|URxvt\.[A-Za-z0-9_.-]+)\b\s*(.*)|"
    r"([A-Za-z0-9_.-]+)\s*=\s*(.+))"
)


def extract_term_mux_shell_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "zellij"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.rstrip()
        st = s.strip()
        if not st or st.startswith(("#", "//", "!", '"')):
            continue
        m = _TERM_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"sec_L{i}"), st)
            elif m.group(2):
                kw, nm = m.group(2), m.group(3) or f"L{i}"
                kind = "func" if "function" in kw else ("class" if kw == "class" else "block")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{nm}", f"L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(m.group(4), f"opt_L{i}"), st)
            elif m.group(6) and not s[0].isspace():
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"kv_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_NBO_RX = re.compile(
    r"^(?:\$(GENNBO|NBO|COORD|BASIS|CONTRACT|OVERLAP|DENSITY|FOCK|LCAOMO|KINETIC|DIPOLE|ALPHA|BETA|END)\b|"
    r"(def|class)\s+([A-Za-z_][A-Za-z0-9_]*)|"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:gto|scf|dft|mp|cc|mcscf)\.)"
)


def extract_nbo_archive_pyscf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "47"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("#"):
            continue
        m = _NBO_RX.match(st)
        if m:
            if m.group(1):
                sec = m.group(1)
                if sec != "END":
                    _append_anchor(anchors, i, "block", f"nbo_{sec.lower()}", st)
            elif m.group(2):
                _append_anchor(anchors, i, "class" if m.group(2) == "class" else "func", _slug(m.group(3), f"L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(m.group(4), f"mol_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_GOLF_RX = re.compile(
    r"^(?:([A-Za-z_][A-Za-z0-9_ ]{1,24})\s+takes\s+([A-Za-z0-9_, ]+)|"
    r"([a-z][a-z0-9_]*)\s*(?:\([^)]*\))?\s*:-|:"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*;|"
    r"@[A-Za-z0-9_]+:|"
    r"def\s+([A-Za-z_][A-Za-z0-9_]*)|"
    r"%\s*([A-Za-z][A-Za-z0-9 _-]{2,40}))"
)


def extract_golf_esolang_array_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "vyxal"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st:
            continue
        m = _GOLF_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "func", _slug(m.group(1), f"fn_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "func", _slug(m.group(3), f"pred_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "func", _slug(m.group(4), f"def_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "func", _slug(m.group(5), f"fn_L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "block", _slug(m.group(6), f"sec_L{i}"), st)
            else:
                _append_anchor(anchors, i, "func", _slug(st[:24], f"op_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_CICD_RX = re.compile(
    r"^(?:(pipeline|agent|stages|stage|steps|post|environment|parameters|triggers|options|def)\b\s*(?:\(\s*['\"]([^'\"]+)['\"]\s*\)|([A-Za-z_][A-Za-z0-9_]*))?|"
    r"(apiVersion|kind|metadata|spec|tasks|templates|jobs|stages|trigger|pool|variables|resources)\s*:\s*(.*)|"
    r"\"([A-Za-z0-9_@/-]+)\"\s*:|"
    r"([a-z][a-z0-9_-]+)\s*\(\s*\)\s*\{)"
)


def extract_cicd_pipeline_tool_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "jenkins"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//")):
            continue
        m = _CICD_RX.match(st)
        if m:
            if m.group(1):
                kw = m.group(1)
                nm = m.group(2) or m.group(3) or f"L{i}"
                kind = "func" if kw in ("def", "stage") else "block"
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{nm}", f"L{i}"), st)
            elif m.group(4):
                kw = m.group(4)
                val = (m.group(5) or "").strip()
                _append_anchor(anchors, i, "block", _slug(f"{kw}_{val[:24]}" if val else kw, f"L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"cfg_L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "func", _slug(m.group(7), f"hook_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_NZB_RX = re.compile(
    r"^(?:<(nzb|head|meta|file|groups|segments)\b[^>]*(?:subject\s*=\s*['\"]([^'\"]{1,36})['\"])?|"
    r"(SyncTeX\s+Version|Input|Output|Magnification|Unit|X\s+Offset|Y\s+Offset)\s*:\s*(.*)|"
    r"(START|SERVICES|EVENTS|DAEMON)\s*\{|"
    r"(Contact|Expires|Encryption|Acknowledgments|Preferred-Languages|Canonical|Policy|Hiring)\s*:\s*(.+)|"
    r"([|\"\\/][^\s]+|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+))"
)


def extract_nzb_synctex_policy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "nzb"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("#"):
            continue
        m = _NZB_RX.match(st)
        if m:
            if m.group(1):
                tag, subj = m.group(1), m.group(2) or f"L{i}"
                _append_anchor(anchors, i, "block", _slug(f"{tag}_{subj}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(3)}_{m.group(4)[:20]}", f"L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "block", m.group(5).lower(), st)
            elif m.group(6):
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"sec_L{i}"), st)
            elif m.group(8):
                _append_anchor(anchors, i, "const", _slug(m.group(8), f"fwd_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
