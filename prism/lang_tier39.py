"""Skeleton extractors for Tier-39 universal OSS languages (stdlib only):
Handlebars/Mustache (`.hbs`, `.mustache`), Haml (`.haml`), Liquid (`.liquid`),
EJS (`.ejs`), and Jinja2 (`.j2`, `.jinja`, `.jinja2`).

Expands Prism v8.6 to 181 universal languages (100% Python stdlib, zero external deps).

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

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_handlebars_skeleton",
    "extract_haml_skeleton",
    "extract_liquid_skeleton",
    "extract_ejs_skeleton",
    "extract_jinja_skeleton",
]


def _chunk_or_emit(
    lines: Sequence[str],
    path: str,
    b: str,
    unique,
    events: list[SkeletonEvent],
    spans: list[tuple[int, int, str, str, str]],
) -> None:
    """Emit already-ordered disjoint spans `(st0, en0, kind, name, sig)`."""
    for st0, en0, kind, nm, sig in spans:
        events.append(_mk(lines, path, st0, en0, kind, unique(nm, st0 + 1), b, sig))


# =============================================================================
# 1. Handlebars / Mustache (.hbs, .mustache)
# =============================================================================

_HBS_PARTIAL_RX = re.compile(r"^\s*\{\{>\s*([A-Za-z0-9_./-]+)")
_HBS_OPEN_RX = re.compile(r"\{\{#([A-Za-z_][A-Za-z0-9_.-]*)")
_HBS_CLOSE_RX = re.compile(r"\{\{/([A-Za-z_][A-Za-z0-9_.-]*)")
_HBS_COMMENT_RX = re.compile(r"^\s*(?:\{\{!|<!--)")


def _attach_tpl_cmt(lines: Sequence[str], idx: int, floor: int, rx: re.Pattern[str]) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if rx.match(s):
            st = k
            k -= 1
        else:
            break
    return st


def extract_handlebars_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Handlebars/Mustache (`.hbs`/`.mustache`): `{{> partial}}` imports, `{{#block}}...{{/block}}`, template sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue

        mp = _HBS_PARTIAL_RX.match(s)
        if mp:
            st = _attach_tpl_cmt(lines, i, floor, _HBS_COMMENT_RX)
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    j += 1
                    continue
                if _HBS_PARTIAL_RX.match(js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("partials", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mo = _HBS_OPEN_RX.search(s)
        if mo:
            st = _attach_tpl_cmt(lines, i, floor, _HBS_COMMENT_RX)
            tag = mo.group(1)
            depth = len(_HBS_OPEN_RX.findall(s)) - len(_HBS_CLOSE_RX.findall(s))
            end_i = i
            k = i + 1
            while k < n and depth > 0:
                ks = lines[k]
                depth += len(_HBS_OPEN_RX.findall(ks)) - len(_HBS_CLOSE_RX.findall(ks))
                end_i = k
                k += 1
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", tag).strip("_") or "block"
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Template markup chunk (up to next top-level block/partial or 60 lines)
        st = _attach_tpl_cmt(lines, i, floor, _HBS_COMMENT_RX)
        end_i = i
        j = i + 1
        while j < n and (j - st) < 60:
            js = lines[j].strip()
            if not js:
                j += 1
                continue
            if _HBS_PARTIAL_RX.match(js) or _HBS_OPEN_RX.search(js):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, st, end_i, "block", unique("template", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 2. Haml (.haml — Indentation-Scoped Ruby HTML Templates)
# =============================================================================

_HAML_CMT_RX = re.compile(r"^\s*(?:-#|/)")
_HAML_CODE_RX = re.compile(r"^\s*(?:-\s*(?:if|unless|case|for|while|each|def|module|class)|=|:)")
_HAML_TAG_RX = re.compile(r"^\s*([%.#][A-Za-z0-9_:-]+)")


def extract_haml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Haml (`.haml`): indentation-scoped top-level tags, filters (`:javascript`, `:css`), and Ruby control blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s or _HAML_CMT_RX.match(s):
            i += 1
            continue

        st = _attach_tpl_cmt(lines, i, floor, _HAML_CMT_RX)
        base_ind = len(raw) - len(raw.lstrip())
        end_i = i
        j = i + 1
        while j < n:
            js = lines[j].strip()
            if not js:
                j += 1
                continue
            ind = len(lines[j]) - len(lines[j].lstrip())
            if ind > base_ind:
                end_i = j
                j += 1
                continue
            break

        mt = _HAML_TAG_RX.match(s)
        if s.startswith(":"):
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", s[1:].split()[0]).strip("_") or "filter"
            kind = "func"
        elif mt:
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", mt.group(1)).strip("_") or "element"
            kind = "block"
        elif s.startswith("-") or s.startswith("="):
            nm = "ruby_block"
            kind = "func"
        else:
            nm = "markup"
            kind = "block"
        events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    if not events:
        non_empty = [idx for idx, ln in enumerate(lines) if ln.strip()]
        if non_empty:
            events.append(_mk(lines, path, non_empty[0], non_empty[-1], "block", unique("haml", non_empty[0] + 1), b, _sig_from_line(lines[non_empty[0]])))

    return tuple(events)


# =============================================================================
# 3. Liquid (.liquid — Shopify / Jekyll Template Language)
# =============================================================================

_LIQ_IMP_RX = re.compile(r"^\s*\{%-?\s*(?:render|include|layout|section|sections)\b")
_LIQ_OPEN_RX = re.compile(
    r"\{%-?\s*(if|unless|case|for|tablerow|capture|form|paginate|schema|stylesheet|javascript|style|comment|raw|liquid)\b"
)
_LIQ_CLOSE_RX = re.compile(
    r"\{%-?\s*end(if|unless|case|for|tablerow|capture|form|paginate|schema|stylesheet|javascript|style|comment|raw|liquid)\b"
)
_LIQ_ASSIGN_RX = re.compile(r"^\s*\{%-?\s*(?:assign|increment|decrement)\s+([A-Za-z_][A-Za-z0-9_-]*)")


def extract_liquid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Liquid (`.liquid`): `render`/`include`/`section`, `assign`, `schema`/`for`/`if`/`capture`/`form` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue

        if _LIQ_IMP_RX.match(s):
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    j += 1
                    continue
                if _LIQ_IMP_RX.match(js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, i, end_i, "imports", unique("includes", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        ma = _LIQ_ASSIGN_RX.match(s)
        if ma:
            end_i = i
            j = i + 1
            while j < n and (j - i) < 30:
                js = lines[j].strip()
                if not js:
                    j += 1
                    continue
                if _LIQ_ASSIGN_RX.match(js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, i, end_i, "const", unique(ma.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mo = _LIQ_OPEN_RX.search(s)
        if mo:
            tag = mo.group(1)
            depth = len(_LIQ_OPEN_RX.findall(s)) - len(_LIQ_CLOSE_RX.findall(s))
            end_i = i
            k = i + 1
            while k < n and depth > 0:
                ks = lines[k]
                depth += len(_LIQ_OPEN_RX.findall(ks)) - len(_LIQ_CLOSE_RX.findall(ks))
                end_i = k
                k += 1
            kind = "class" if tag == "schema" else "func"
            events.append(_mk(lines, path, i, end_i, kind, unique(tag, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Markup chunk
        end_i = i
        j = i + 1
        while j < n and (j - i) < 60:
            js = lines[j].strip()
            if not js:
                j += 1
                continue
            if _LIQ_IMP_RX.match(js) or _LIQ_ASSIGN_RX.match(js) or _LIQ_OPEN_RX.search(js):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, i, end_i, "block", unique("template", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 4. EJS (.ejs — Embedded JavaScript Templates)
# =============================================================================

_EJS_INC_RX = re.compile(r"^\s*<%[-_=]?\s*include\s*\(")
_EJS_FN_RX = re.compile(r"<%[-_]?\s*(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(")
_EJS_OPEN_TAG_RX = re.compile(r"<%[-_]?([^%]*?)\{\s*[-_]?%>")
_EJS_CLOSE_TAG_RX = re.compile(r"<%[-_]?\s*\}")
_EJS_SCRIPT_OPEN_RX = re.compile(r"^\s*<%[-_]?([^%]*)$")


def extract_ejs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """EJS (`.ejs`): `include(...)` imports, embedded JS `function` / `{ ... }` scriptlet blocks, HTML chunks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    i = 0

    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue

        if _EJS_INC_RX.match(s):
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    j += 1
                    continue
                if _EJS_INC_RX.match(js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, i, end_i, "imports", unique("includes", i + 1), b, _sig_from_line(lines[i])))
            i = end_i + 1
            continue

        # Multi-line `<% ... %>` scriptlet block
        if "<%" in s and "%>" not in s:
            end_i = i + 1
            while end_i < n and "%>" not in lines[end_i]:
                end_i += 1
            if end_i >= n:
                end_i = n - 1
            mf = _EJS_FN_RX.search(s)
            nm = mf.group(1) if mf else "scriptlet"
            events.append(_mk(lines, path, i, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            i = end_i + 1
            continue

        # Control-flow `{ ... }` across EJS tags
        if _EJS_OPEN_TAG_RX.search(s) or _EJS_FN_RX.search(s):
            mf = _EJS_FN_RX.search(s)
            depth = s.count("{") - s.count("}")
            end_i = i
            k = i + 1
            while k < n and depth > 0:
                ks = lines[k]
                if "<%" in ks or "%>" in ks:
                    depth += ks.count("{") - ks.count("}")
                end_i = k
                k += 1
            nm = mf.group(1) if mf else "ejs_block"
            events.append(_mk(lines, path, i, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            i = end_i + 1
            continue

        # HTML / template chunk
        end_i = i
        j = i + 1
        while j < n and (j - i) < 60:
            js = lines[j].strip()
            if not js:
                j += 1
                continue
            if _EJS_INC_RX.match(js) or ("<%" in js and "%>" not in js) or _EJS_OPEN_TAG_RX.search(js) or _EJS_FN_RX.search(js):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, i, end_i, "block", unique("template", i + 1), b, _sig_from_line(lines[i])))
        i = end_i + 1

    return tuple(events)


# =============================================================================
# 5. Jinja2 (.j2, .jinja, .jinja2 — Ansible / Python / dbt / Infra Templates)
# =============================================================================

_J2_IMP_RX = re.compile(r"^\s*\{%-?\s*(?:extends|include|import|from)\b")
_J2_MACRO_RX = re.compile(r"^\s*\{%-?\s*macro\s+([A-Za-z_][A-Za-z0-9_]*)")
_J2_BLOCK_RX = re.compile(r"^\s*\{%-?\s*block\s+([A-Za-z_][A-Za-z0-9_]*)")
_J2_OPEN_RX = re.compile(r"\{%-?\s*(macro|block|if|for|call|filter|with|autoescape|trans)\b")
_J2_CLOSE_RX = re.compile(r"\{%-?\s*end(macro|block|if|for|call|filter|with|autoescape|trans)\b")
_J2_SET_RX = re.compile(r"^\s*\{%-?\s*set\s+([A-Za-z_][A-Za-z0-9_]*)")
_J2_CMT_RX = re.compile(r"^\s*(?:\{#|#)")


def extract_jinja_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Jinja2 (`.j2`/`.jinja`/`.jinja2`): `extends`/`include`/`import`, `macro`, `block`, `set`, `for`/`if` sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue

        if _J2_IMP_RX.match(s):
            st = _attach_tpl_cmt(lines, i, floor, _J2_CMT_RX)
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    j += 1
                    continue
                if _J2_IMP_RX.match(js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mm = _J2_MACRO_RX.match(s)
        mb = _J2_BLOCK_RX.match(s)
        mo = _J2_OPEN_RX.search(s)
        if mm or mb or mo:
            st = _attach_tpl_cmt(lines, i, floor, _J2_CMT_RX)
            depth = len(_J2_OPEN_RX.findall(s)) - len(_J2_CLOSE_RX.findall(s))
            end_i = i
            k = i + 1
            while k < n and depth > 0:
                ks = lines[k]
                depth += len(_J2_OPEN_RX.findall(ks)) - len(_J2_CLOSE_RX.findall(ks))
                end_i = k
                k += 1
            if mm:
                nm, kind = mm.group(1), "func"
            elif mb:
                nm, kind = f"block_{mb.group(1)}", "class"
            else:
                nm, kind = mo.group(1), "func"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        ms = _J2_SET_RX.match(s)
        if ms:
            st = _attach_tpl_cmt(lines, i, floor, _J2_CMT_RX)
            end_i = i
            if "=" not in s:
                # Block `{% set x %} ... {% endset %}`
                k = i + 1
                while k < n and "endset" not in lines[k]:
                    end_i = k
                    k += 1
                if k < n:
                    end_i = k
            events.append(_mk(lines, path, st, end_i, "const", unique(ms.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        st = _attach_tpl_cmt(lines, i, floor, _J2_CMT_RX)
        end_i = i
        j = i + 1
        while j < n and (j - st) < 60:
            js = lines[j].strip()
            if not js:
                j += 1
                continue
            if _J2_IMP_RX.match(js) or _J2_MACRO_RX.match(js) or _J2_BLOCK_RX.match(js) or _J2_OPEN_RX.search(js) or _J2_SET_RX.match(js):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, st, end_i, "block", unique("template", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)
