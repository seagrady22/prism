"""Skeleton extractors for Tier-52 universal OSS languages (stdlib only):
SAS (`.sas`), Stata (`.ado`), PostScript (`.ps`),
Ninja Build (`.ninja`), and POV-Ray SDL (`.pov`).

Expands Prism v9.9 to 246 universal languages (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings attached to their declaration
  - Non-empty clipped `signature`
  - Container declarations emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_open_brace_or_semi, _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_sas_skeleton",
    "extract_stata_skeleton",
    "extract_postscript_skeleton",
    "extract_ninja_skeleton",
    "extract_povray_skeleton",
]


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    for ln in lines:
        s = ln.strip()
        if s:
            return (_mk(lines, path, 0, n - 1, kind, unique("file_doc", 1), band, _sig_from_line(s)),)
    return ()


def _attach_c_or_prefix(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    cur = idx
    k = idx - 1
    in_blk = False
    while k >= floor:
        s = lines[k].strip()
        if in_blk:
            cur = k
            if "/*" in s:
                in_blk = False
            k -= 1
            continue
        if not s:
            k -= 1
            continue
        if any(s.startswith(p) for p in prefixes):
            cur = k
            k -= 1
            continue
        if s.endswith("*/"):
            cur = k
            if "/*" not in s:
                in_blk = True
            k -= 1
            continue
        break
    return cur


# =============================================================================
# 1. SAS (.sas)
# =============================================================================

_SAS_INC_RX = re.compile(r"^\s*(?:%include|libname|filename|options)\b", re.I)
_SAS_MACRO_RX = re.compile(r"^\s*%macro\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_SAS_MEND_RX = re.compile(r"^\s*%mend\b", re.I)
_SAS_STEP_RX = re.compile(r"^\s*(data|proc)\s+([A-Za-z_][A-Za-z0-9_.-]*)", re.I)
_SAS_RUN_RX = re.compile(r"^\s*(?:run|quit)\s*;", re.I)
_SAS_LET_RX = re.compile(r"^\s*%let\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)


def extract_sas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SAS (`.sas`): `%include`/`libname`/`options`, `%macro ... %mend;`, `data`/`proc ... run;/quit;`, `%let`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        raw = lines[i]
        ms = masked[i].strip()
        if not ms or ms.startswith("*"):
            i += 1
            continue

        if _SAS_INC_RX.match(ms):
            st = _attach_c_or_prefix(lines, i, floor, ("*",))
            j = i + 1
            while j < n and (not masked[j].strip() or _SAS_INC_RX.match(masked[j].strip())):
                j += 1
            en = j - 1
            while en > i and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, st, en, "imports", unique("sas_setup", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = floor
            continue

        mm = _SAS_MACRO_RX.match(ms)
        if mm:
            st = _attach_c_or_prefix(lines, i, floor, ("*",))
            depth = 1
            k = i + 1
            while k < n:
                km = masked[k].strip()
                if _SAS_MACRO_RX.match(km):
                    depth += 1
                elif _SAS_MEND_RX.match(km):
                    depth -= 1
                    if depth <= 0:
                        break
                k += 1
            en = min(k, n - 1)
            events.append(_mk(lines, path, st, en, "func", unique(mm.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        ms_step = _SAS_STEP_RX.match(ms)
        if ms_step:
            kw, nm = ms_step.group(1).lower(), ms_step.group(2)
            st = _attach_c_or_prefix(lines, i, floor, ("*",))
            k = i + 1
            en = i
            while k < n:
                km = masked[k].strip()
                if _SAS_RUN_RX.match(km):
                    en = k
                    break
                if _SAS_MACRO_RX.match(km) or _SAS_STEP_RX.match(km):
                    en = k - 1
                    while en > i and not lines[en].strip():
                        en -= 1
                    break
                en = k
                k += 1
            events.append(_mk(lines, path, st, en, "func", unique(f"{kw}:{nm}", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        ml = _SAS_LET_RX.match(ms)
        if ml:
            st = _attach_c_or_prefix(lines, i, floor, ("*",))
            events.append(_mk(lines, path, st, i, "const", unique(ml.group(1), st + 1), b, _sig_from_line(raw)))
            floor = i + 1
            i = floor
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 2. Stata (.ado)
# =============================================================================

_ADO_PROG_RX = re.compile(r"^\s*pr(?:o(?:g(?:r(?:a(?:m)?)?)?)?)?\s+(?:define\s+)?([A-Za-z_][A-Za-z0-9_]*)", re.I)
_ADO_MATA_RX = re.compile(r"^\s*mata\s*:?\s*$", re.I)
_ADO_END_RX = re.compile(r"^\s*end\b", re.I)
_ADO_MATA_FN_RX = re.compile(r"^\s*(?:(?:real|complex|string|pointer|transmorphic|numeric|void|class|struct)\s+)*(?:scalar|vector|rowvector|colvector|matrix)?\s*function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def extract_stata_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Stata (`.ado`): `program define ... end` commands and embedded `mata ... end` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        raw = lines[i]
        ms = masked[i].strip()
        if not ms or ms.startswith("*"):
            i += 1
            continue

        # Ignore `program drop ...`
        if re.match(r"^\s*pr(?:o(?:g(?:r(?:a(?:m)?)?)?)?)?\s+drop\b", ms, re.I):
            i += 1
            continue

        mp = _ADO_PROG_RX.match(ms)
        if mp:
            st = _attach_c_or_prefix(lines, i, floor, ("*", "//"))
            k = i + 1
            while k < n and not _ADO_END_RX.match(masked[k].strip()):
                k += 1
            en = min(k, n - 1)
            events.append(_mk(lines, path, st, en, "func", unique(mp.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        if _ADO_MATA_RX.match(ms):
            st = _attach_c_or_prefix(lines, i, floor, ("*", "//"))
            k = i + 1
            while k < n and not _ADO_END_RX.match(masked[k].strip()):
                k += 1
            en = min(k, n - 1)
            events.append(_mk(lines, path, st, en, "class", unique(f"mata_L{i+1}", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        mf = _ADO_MATA_FN_RX.match(ms)
        if mf:
            st = _attach_c_or_prefix(lines, i, floor, ("*", "//"))
            ol, cl, has_b = _find_open_brace_or_semi(masked, i, n)
            en = cl if has_b and ol >= i else i
            events.append(_mk(lines, path, st, en, "func", unique(mf.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 3. PostScript (.ps)
# =============================================================================

_PS_DEF_RX = re.compile(r"^\s*/([A-Za-z0-9_.$@?!+-]+)\s*(\{|\[|<<)?")
_PS_DSC_RX = re.compile(r"^%%(BeginProlog|BeginSetup|BeginResource|BeginDocument|Page|Trailer)\b\s*(.*)")


def extract_postscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """PostScript (`.ps`): DSC section markers (`%%BeginProlog`, `%%Page`, `%%Trailer`) and `/name { ... } def` procedures."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _strip_ps_comment(ln: str) -> str:
        idx = ln.find("%")
        return ln[:idx] if idx >= 0 else ln

    def _find_ps_proc_end(start: int) -> int:
        depth = 0
        seen = False
        for k in range(start, n):
            code = _strip_ps_comment(lines[k])
            for ch in code:
                if ch == "{":
                    depth += 1
                    seen = True
                elif ch == "}":
                    depth -= 1
                    if seen and depth <= 0:
                        return k
            if not seen and re.search(r"\bdef\b", code):
                return k
        return n - 1

    while i < n:
        raw = lines[i]
        mdsc = _PS_DSC_RX.match(raw)
        if mdsc:
            tag = mdsc.group(1)
            arg = re.sub(r"[^A-Za-z0-9_.-]+", "_", mdsc.group(2).strip())[:24]
            nm = f"{tag}:{arg}" if arg else tag
            # Wait: only span to next DSC or `/name {` if it's a Page/Trailer block without inner `/defs`
            j = i + 1
            while j < n:
                if _PS_DSC_RX.match(lines[j]) or _PS_DEF_RX.match(_strip_ps_comment(lines[j])):
                    break
                j += 1
            en = max(i, j - 1)
            while en > i and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, i, en, "section", unique(nm, i + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        code = _strip_ps_comment(raw).strip()
        if not code:
            i += 1
            continue

        md = _PS_DEF_RX.match(code)
        nxt_has_brace = (
            i + 1 < n and _strip_ps_comment(lines[i + 1]).lstrip().startswith("{")
        )
        if md and ("{" in code or re.search(r"\bdef\b", code) or nxt_has_brace):
            nm = md.group(1)
            st = _attach_c_or_prefix(lines, i, floor, ("%",))
            en = _find_ps_proc_end(i)
            kind = "func" if ("{" in code or nxt_has_brace) else "const"
            events.append(_mk(lines, path, st, en, kind, unique(nm, st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    elif floor < n:
        # Capture trailing PostScript page/drawing body after the last `/name def` or DSC header
        tail_st = -1
        tail_en = -1
        for k in range(floor, n):
            c = _strip_ps_comment(lines[k]).strip()
            if c:
                if tail_st < 0:
                    tail_st = k
                tail_en = k
        if tail_st >= 0:
            st = _attach_c_or_prefix(lines, tail_st, floor, ("%",))
            events.append(_mk(lines, path, st, tail_en, "func", unique("ps_body", tail_st + 1), b, _sig_from_line(lines[tail_st])))
    return tuple(events)


# =============================================================================
# 4. Ninja Build (.ninja)
# =============================================================================

_NINJA_INC_RX = re.compile(r"^(include|subninja|ninja_required_version)\b")
_NINJA_BLK_RX = re.compile(r"^(rule|build|pool|default)\s+([^\s:=]+)")
_NINJA_VAR_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*=")


def extract_ninja_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ninja Build (`.ninja`): `include`/`subninja`, `rule`, `build`, `pool`, `default`, and top-level variable groups."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _indented_end(start: int) -> int:
        k = start + 1
        # Continue across `$`-escaped line continuations and indented variable bindings
        while k < n:
            if lines[k - 1].rstrip().endswith("$"):
                k += 1
                continue
            if lines[k].startswith((" ", "\t")):
                k += 1
                continue
            break
        en = k - 1
        while en > start and not lines[en].strip():
            en -= 1
        return en

    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s or s.startswith("#") or raw[0] in (" ", "\t"):
            i += 1
            continue

        if _NINJA_INC_RX.match(raw):
            st = _attach_c_or_prefix(lines, i, floor, ("#",))
            j = i + 1
            while j < n and (not lines[j].strip() or _NINJA_INC_RX.match(lines[j])):
                j += 1
            en = j - 1
            while en > i and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, st, en, "imports", unique("ninja_includes", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = floor
            continue

        mb = _NINJA_BLK_RX.match(raw)
        if mb:
            kw, target = mb.group(1), mb.group(2)
            st = _attach_c_or_prefix(lines, i, floor, ("#",))
            en = _indented_end(i)
            kind = "func" if kw in ("rule", "build") else "const"
            events.append(_mk(lines, path, st, en, kind, unique(f"{kw}:{target[:44]}", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        mv = _NINJA_VAR_RX.match(raw)
        if mv:
            st = _attach_c_or_prefix(lines, i, floor, ("#",))
            en = _indented_end(i)
            # Coalesce consecutive top-level variables into one config block if adjacent
            j = en + 1
            while j < n and (not lines[j].strip() or _NINJA_VAR_RX.match(lines[j])):
                if _NINJA_VAR_RX.match(lines[j]):
                    en = _indented_end(j)
                    j = en + 1
                else:
                    j += 1
            events.append(_mk(lines, path, st, en, "const", unique(mv.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 5. POV-Ray Scene Description Language (.pov)
# =============================================================================

_POV_INC_RX = re.compile(r"^\s*#\s*(include|version)\b")
_POV_MACRO_RX = re.compile(r"^\s*#\s*macro\s+([A-Za-z_][A-Za-z0-9_]*)")
_POV_DECL_RX = re.compile(r"^\s*#\s*(declare|local)\s+([A-Za-z_][A-Za-z0-9_]*)")
_POV_OBJ_RX = re.compile(
    r"^\s*(global_settings|camera|light_source|background|sky_sphere|fog|media|object|union|merge|intersection|difference|mesh|mesh2|sphere|box|cylinder|cone|torus|plane|isosurface|blob|polygon|prism|lathe|sor|bicubic_patch|height_field|text|light_group|radiosity)\b"
)


def extract_povray_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """POV-Ray (`.pov`): `#version`/`#include`, `#macro ... #end`, `#declare`/`#local`, and top-level scene/CSG blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        raw = lines[i]
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        if _POV_INC_RX.match(ms):
            st = _attach_c_or_prefix(lines, i, floor, ("//",))
            j = i + 1
            while j < n and (not masked[j].strip() or _POV_INC_RX.match(masked[j].strip())):
                j += 1
            en = j - 1
            while en > i and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, st, en, "imports", unique("includes", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = floor
            continue

        mm = _POV_MACRO_RX.match(ms)
        if mm:
            st = _attach_c_or_prefix(lines, i, floor, ("//",))
            depth = 1
            k = i + 1
            while k < n:
                km = masked[k].strip()
                if re.match(r"^#\s*(?:macro|if|ifdef|ifndef|for|while|switch)\b", km):
                    depth += 1
                elif re.match(r"^#\s*end\b", km):
                    depth -= 1
                    if depth <= 0:
                        break
                k += 1
            en = min(k, n - 1)
            events.append(_mk(lines, path, st, en, "func", unique(mm.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        md = _POV_DECL_RX.match(ms)
        if md:
            nm = md.group(2)
            st = _attach_c_or_prefix(lines, i, floor, ("//",))
            ol, cl, has_b = _find_open_brace_or_semi(masked, i, n)
            en = cl if cl >= i else i
            events.append(_mk(lines, path, st, en, "const", unique(nm, st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        mo = _POV_OBJ_RX.match(ms)
        if mo:
            kw = mo.group(1)
            st = _attach_c_or_prefix(lines, i, floor, ("//",))
            ol, cl, has_b = _find_open_brace_or_semi(masked, i, n)
            en = cl if has_b and ol >= i else i
            events.append(_mk(lines, path, st, en, "class", unique(f"{kw}_L{i+1}", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)
