"""Prism Tier-238 zero-dependency skeleton extractors (#1172-#1176 -> 1,176 Universal Languages, Prism v28.5):
1. Zephyr RTOS Board/Shield & ARM Scatter Linker Specs (.zephyr/.board/.shield/.scatter, #1172)
2. Shell Login & Editor Startup RC Scripts (.emacs/.nvimrc/.bash_profile/.zprofile/.zlogin/.zlogout/.hilbish, #1173)
3. HPC Environment Modulefile, Pixi & Packaging Specs (.modulefile/.lua-mod/.pixi/.winget/.flatpak, #1174)
4. Please Build (plz), Podman & Pure Term-Rewriting Specs (.plz/.please/.kompose/.podman/.pure, #1175)
5. Pegasus PDL, Emacs Muse, Scroll & TeX/Metafont Specs (.pdl/.muse/.txt2tags/.pmwiki/.moin/.spartan/.scroll/.particles/.luatex/.xetex/.metafont, #1176)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_part as _anchors_to_events,
    append_anchor_dedup as _append_anchor,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "ZEPHYR_ARM_SCATTER_SUFFIXES",
    "SHELL_EDITOR_LOGIN_RC_SUFFIXES",
    "HPC_MODULEFILE_PKG_SUFFIXES",
    "PLEASE_PODMAN_PURE_SUFFIXES",
    "PDL_MUSE_SCROLL_TEX_SUFFIXES",
    "extract_zephyr_arm_scatter_skeleton",
    "extract_shell_editor_login_rc_skeleton",
    "extract_hpc_modulefile_pkg_skeleton",
    "extract_please_podman_pure_skeleton",
    "extract_pdl_muse_scroll_tex_skeleton",
]

ZEPHYR_ARM_SCATTER_SUFFIXES: frozenset[str] = frozenset({
    ".zephyr", ".board", ".shield", ".scatter",
})

SHELL_EDITOR_LOGIN_RC_SUFFIXES: frozenset[str] = frozenset({
    ".emacs", ".nvimrc", ".bash_profile", ".zprofile", ".zlogin", ".zlogout", ".hilbish",
})

HPC_MODULEFILE_PKG_SUFFIXES: frozenset[str] = frozenset({
    ".modulefile", ".lua-mod", ".pixi", ".winget", ".flatpak",
})

PLEASE_PODMAN_PURE_SUFFIXES: frozenset[str] = frozenset({
    ".plz", ".please", ".kompose", ".podman", ".pure",
})

PDL_MUSE_SCROLL_TEX_SUFFIXES: frozenset[str] = frozenset({
    ".pdl", ".muse", ".txt2tags", ".pmwiki", ".moin", ".spartan",
    ".scroll", ".particles", ".luatex", ".xetex", ".metafont",
})


_SCATTER_RX = re.compile(
    r"^\s*(?:"
    r"#define\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|([A-Za-z_][A-Za-z0-9_]*)\s+(?:0x[0-9A-Fa-f]+|\+[0-9A-Fa-fx]+|[A-Za-z_][A-Za-z0-9_]*)\s*(?:[^\r\n]*)\{"
    r"|(CONFIG_[A-Za-z0-9_]+)\s*="
    r"|(board|shield|socs|runners|variants|config|menu|choice)\b\s*[: ]*\s*([A-Za-z0-9_./-]*)"
    r")"
)


def extract_zephyr_arm_scatter_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1172 Zephyr RTOS board/shield specs & ARM Compiler scatter-loading linker scripts."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "scatter"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith((";", "//", "/*")) or (st.startswith("#") and not st.startswith("#define")):
            continue
        m = _SCATTER_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "const", _slug(m.group(1), f"def_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "block", _slug(m.group(2), f"reg_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "const", _slug(m.group(3), f"cfg_L{i}"), st)
            elif m.group(4):
                nm = f"{m.group(4)}_{m.group(5)}" if m.group(5) else m.group(4)
                _append_anchor(anchors, i, "block", _slug(nm, f"sec_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_RC_LOGIN_RX = re.compile(
    r"^\s*(?:"
    r"\(\s*(defun|defmacro|defvar|defcustom|use-package|require|setq|add-hook|define-key|global-set-key)\s+['\"]?([A-Za-z0-9_/*+-]+)"
    r"|(?:function\s+)?([A-Za-z_][A-Za-z0-9_:-]*)\s*\(\s*\)\s*\{"
    r"|function\s+([A-Za-z_][A-Za-z0-9_.:-]*)\s*\("
    r"|(export|alias|setopt|bindkey|autoload|source|local|command!|augroup|autocmd)\s+([A-Za-z_][A-Za-z0-9_./:-]*)"
    r")"
)


def extract_shell_editor_login_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1173 Emacs, Neovim, Bash/Zsh login & Hilbish shell RC startup scripts."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "emacs"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", ";", '"', "--")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _RC_LOGIN_RX.match(raw)
        if m:
            if m.group(1):
                kw = m.group(1)
                kind = "func" if kw in ("defun", "defmacro") else ("block" if kw == "use-package" else "const")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(2)}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "func", _slug(m.group(3), f"fn_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "func", _slug(m.group(4), f"fn_L{i}"), st)
            elif m.group(5) and indent <= 2:
                _append_anchor(anchors, i, "const", _slug(f"{m.group(5)}_{m.group(6)}", f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_MODFILE_RX = re.compile(
    r"^\s*(?:"
    r"(proc)\s+([A-Za-z_][A-Za-z0-9_:-]*)"
    r"|(prepend-path|append-path|setenv|set-alias|conflict|prereq|module-whatis|module|family|load|always_load|prepend_path|append_path|pushenv|whatis|help)\b\s*\(?[\"']?([A-Za-z0-9_./:-]*)"
    r"|\[([A-Za-z0-9_.:/-]+)\]\s*$"
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*:\s*(.*)"
    r")"
)


def extract_hpc_modulefile_pkg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1174 HPC Tcl/Lua environment modulefiles, Pixi, Winget & Flatpak packaging specs."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "modulefile"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", "--", "//")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _MODFILE_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "func", _slug(m.group(2), f"proc_L{i}"), st)
            elif m.group(3):
                nm = f"{m.group(3)}_{m.group(4)}" if m.group(4) else m.group(3)
                _append_anchor(anchors, i, "const", _slug(nm, f"mod_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "block", _slug(m.group(5), f"sec_L{i}"), st)
            elif m.group(6) and indent == 0:
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"key_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_PLZ_PURE_RX = re.compile(
    r"^\s*(?:"
    r"def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r"|([a-z_][a-z0-9_]*)\s*\(\s*(?:name\s*=\s*[\"']([^\"']+)[\"'])?"
    r"|(using|namespace|type|extern|let|const|public|private|infix[lr]?|prefix|postfix)\s+([A-Za-z_][A-Za-z0-9_.:-]*)"
    r"|\[([A-Za-z0-9_.:/-]+)\]\s*$"
    r"|([a-z_][A-Za-z0-9_]*)\s+[^=\r\n]*="
    r")"
)


def extract_please_podman_pure_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1175 Please build (.plz/.please), Podman/Kompose & Pure term-rewriting specs."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "plz"
    anchors: list[tuple[int, str, str, str]] = []
    seen_pure: set[str] = set()
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", "//", "/*")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _PLZ_PURE_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "func", _slug(m.group(1), f"def_L{i}"), st)
            elif m.group(2) and indent == 0 and ext in ("plz", "please"):
                nm = f"{m.group(2)}_{m.group(3)}" if m.group(3) else f"{m.group(2)}_L{i}"
                _append_anchor(anchors, i, "block", _slug(nm, f"rule_L{i}"), st)
            elif m.group(4):
                kw = m.group(4)
                kind = "type" if kw in ("type", "namespace") else ("func" if kw == "extern" else "const")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(5)}", f"L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "block", _slug(m.group(6), f"sec_L{i}"), st)
            elif m.group(7) and indent == 0 and ext == "pure":
                fn = m.group(7)
                if fn not in seen_pure:
                    seen_pure.add(fn)
                    _append_anchor(anchors, i, "func", _slug(fn, f"eq_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_PDL_MUSE_RX = re.compile(
    r"^\s*(?:"
    r"(namespace|package|import|record|enum|typeref|fixed|union|message|packet|struct|checksum|custom_field)\s+([A-Za-z_][A-Za-z0-9_.:-]*)"
    r"|(\*{1,4})\s+([^\r\n]+)"
    r"|(={1,5})\s+([^=\r\n]+?)\s*\5\s*$"
    r"|\\(chapter|section|subsection|newcommand|def|begin)\*?(?:\[[^\]]*\])?\{([^}]+)\}"
    r"|(beginchar|def|vardef|primarydef|secondarydef|tertiarydef|mode_def)\s*\(?([A-Za-z0-9_\"'.-]+)"
    r"|(title|header|date|author|permalink|tags|import|groups|concept|nodeType)\s+([^\r\n]+)"
    r")"
)


def extract_pdl_muse_scroll_tex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1176 Pegasus/Bluetooth PDL, Emacs Muse, Txt2tags, Scroll/Particles & TeX/Metafont."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pdl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("//", "/*", "%", ";", "#!")):
            continue
        m = _PDL_MUSE_RX.match(raw)
        if m:
            if m.group(1):
                kw = m.group(1)
                kind = "type" if kw in ("record", "enum", "typeref", "fixed", "union", "message", "packet", "struct") else "const"
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(2)}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(4)[:32], f"h_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "block", _slug(m.group(6)[:32], f"h_L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(7)}_{m.group(8)[:24]}", f"tex_L{i}"), st)
            elif m.group(9):
                _append_anchor(anchors, i, "func", _slug(f"{m.group(9)}_{m.group(10)}", f"mf_L{i}"), st)
            elif m.group(11) and ext in ("scroll", "particles"):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(11)}_{m.group(12)[:20]}", f"sc_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
