"""Skeleton extractors for Tier-76 universal OSS languages (stdlib only):
Debian Source Control (`.dsc`),
Ruby/DevOps Bare-Filename DSLs (`Gemfile`, `Rakefile`, `Vagrantfile`, `Brewfile`, `Fastfile`, `Procfile`),
Scala sbt Build Definitions (`.sbt`),
CNC RS-274D G-Code Toolpaths (`.nc`, `.tap`),
and NPM / Yarn / Git Mailmap Configs (`.npmrc`, `.yarnrc`, `.mailmap`).

Expands Prism v12.3 to 366 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_debian_dsc_skeleton",
    "extract_ruby_devops_dsl_skeleton",
    "extract_sbt_skeleton",
    "extract_cnc_nc_skeleton",
    "extract_npmrc_mailmap_skeleton",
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
# 1. Debian Source Control (.dsc)
# =============================================================================

_DSC_HDR_RX = re.compile(r"^(-----BEGIN PGP SIGNED MESSAGE-----|Format:|Source:|Binary:|Version:|Maintainer:|Architecture:)")
_DSC_SEC_RX = re.compile(r"^(Build-Depends[^:]*|Package-List|Checksums-[A-Za-z0-9]+|Files|-----BEGIN PGP SIGNATURE-----):?")


def extract_debian_dsc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Debian Source Control (`.dsc`): PGP header, RFC-822 metadata fields, `Build-Depends`, `Package-List`, `Checksums-*`, `Files`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _DSC_HDR_RX.match(ln):
            if not anchors:
                anchors.append((i, "imports", "dsc_header", _sig_from_line(ln)))
            continue
        ms = _DSC_SEC_RX.match(ln)
        if ms:
            tag = re.sub(r"[^A-Za-z0-9_-]+", "_", ms.group(1)).strip("_")[:28]
            kind = "doc" if "PGP" in tag else "const"
            anchors.append((i, kind, f"dsc:{tag}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = max(floor, idx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = nxt - 1
        while en > st and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. Ruby / DevOps Bare-Filename DSLs (Gemfile, Rakefile, Vagrantfile, Brewfile, Fastfile, Procfile)
# =============================================================================

_RDSL_IMP_RX = re.compile(r"^\s*(source|ruby|require|require_relative|load|tap|default_platform)\b")
_RDSL_BLK_RX = re.compile(
    r"""^\s*(group|namespace|platform|lane|private_lane|task|desc|def|class|module|Vagrant\.configure)\b(?:\s*\(?\s*[:'"]?([A-Za-z0-9_./:-]+))?"""
)
_PROC_RX = re.compile(r"^([A-Za-z0-9_.-]+)\s*:\s*\S")


def extract_ruby_devops_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ruby/DevOps DSLs (`Gemfile`, `Rakefile`, `Vagrantfile`, `Brewfile`, `Fastfile`, `Procfile`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_procfile = path.lower().endswith("procfile")
    anchors: list[tuple[int, str, str, str]] = []
    if is_procfile:
        for i, ln in enumerate(lines):
            mp = _PROC_RX.match(ln)
            if mp:
                anchors.append((i, "func", f"proc:{mp.group(1)[:28]}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            if _RDSL_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "dsl_header", _sig_from_line(ln)))
                continue
            mb = _RDSL_BLK_RX.match(ln)
            if mb:
                kw, nm = mb.group(1), (mb.group(2) or "").strip("'\":")[:26]
                kind = "func" if kw in ("task", "lane", "private_lane", "def") else "class"
                lbl = f"{kw}:{nm}" if nm else kw
                anchors.append((i, kind, lbl, _sig_from_line(ln)))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "dsl_doc", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. Scala sbt Build Definitions (.sbt)
# =============================================================================

_SBT_IMP_RX = re.compile(r"^\s*(?:import\s+|addSbtPlugin|addCompilerPlugin|enablePlugins|ThisBuild\s*/)")
_SBT_VAL_RX = re.compile(r"^\s*(?:lazy\s+)?(val|def|object|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_SBT_KEY_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?::=|\+=|\+\+=)")


def extract_sbt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Scala sbt Build (`.sbt`): `import`/`addSbtPlugin`/`ThisBuild`, `lazy val` subprojects, `def` tasks, and settings."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    depth = 0
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "*")):
            continue
        if depth == 0:
            if _SBT_IMP_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "sbt_imports", _sig_from_line(ln)))
            else:
                mv = _SBT_VAL_RX.match(ln)
                if mv:
                    kw, nm = mv.group(1), mv.group(2)[:28]
                    kind = "func" if kw == "def" else "class"
                    anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
                else:
                    mk = _SBT_KEY_RX.match(ln)
                    if mk:
                        anchors.append((i, "const", f"set:{mk.group(1)[:28]}", _sig_from_line(ln)))
        code = re.sub(r'"(?:\\.|[^"\\])*"', '""', s.split("//", 1)[0])
        depth = max(0, depth + code.count("{") + code.count("(") - code.count("}") - code.count(")"))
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
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "sbt_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "/*", "*"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "/*", "*")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. CNC RS-274D G-Code Toolpaths (.nc, .tap)
# =============================================================================

_NC_PROG_RX = re.compile(r"^\s*(O[0-9]{1,6}|%(?:\s|$))", re.I)
_NC_TOOL_RX = re.compile(r"^\s*(?:N\d+\s+)?(T\d+\s*M0?6|M0?6\s*T\d+|T\d+\b)", re.I)


def extract_cnc_nc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """CNC G-Code (`.nc`, `.tap`): `O<num>` subprograms, `T<n> M06` toolchanges, and chunked toolpath blocks (<=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        mp = _NC_PROG_RX.match(ln)
        if mp:
            tok = mp.group(1).strip()
            if tok == "%" and anchors:
                continue
            anchors.append((i, "imports" if tok == "%" else "func", f"prog:{tok[:20]}", _sig_from_line(s)))
            continue
        mt = _NC_TOOL_RX.match(ln)
        if mt:
            tok = re.sub(r"\s+", "_", mt.group(1).strip())[:20]
            anchors.append((i, "const", f"tool:{tok}", _sig_from_line(s)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "imports", "nc_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("(", ";"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("(", ";")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. NPM / Yarn / Git Mailmap Configs (.npmrc, .yarnrc, .mailmap)
# =============================================================================

_NPM_SEC_RX = re.compile(r"^\s*#\s*(.+)$")


def extract_npmrc_mailmap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """NPM/Yarn/Mailmap (`.npmrc`, `.yarnrc`, `.mailmap`): `#` section blocks or chunked entries (<=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    i = 0
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith(("#", ";")) and (i == 0 or not lines[i - 1].strip()):
            lbl = re.sub(r"[^A-Za-z0-9_.-]+", "_", s.lstrip("#;").strip()).strip("_")[:28] or "cfg"
            anchors.append((i, "imports" if not anchors else "const", f"sec:{lbl}", _sig_from_line(s)))
            while i < n and lines[i].strip().startswith(("#", ";")):
                i += 1
            continue
        if not anchors:
            anchors.append((i, "const", "entries", _sig_from_line(s)))
        i += 1
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = max(floor, idx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = nxt - 1
        while en > st and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
