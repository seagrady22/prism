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
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
