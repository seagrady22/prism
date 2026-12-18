"""Skeleton extractors for Tier-43 universal OSS languages (stdlib only):
Noir (`.nr`), SuperCollider (`.scd`), Godot Shader (`.gdshader`),
NSIS (`.nsi`, `.nsh`), and jq (`.jq`).

Expands Prism v9.0 to 201 UNIVERSAL LANGUAGES (100% Python stdlib, zero external deps).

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

from prism.lang_script_sci import _attach_leading_comments
from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_open_brace_or_semi
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_noir_skeleton",
    "extract_supercollider_skeleton",
    "extract_gdshader_skeleton",
    "extract_nsis_skeleton",
    "extract_jq_skeleton",
]


def _attach_c_doc_blank(lines: Sequence[str], idx: int, floor: int) -> int:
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
        if s.startswith("//"):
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
# 1. Noir (.nr — Aztec Zero-Knowledge Rust-Like Proof Language)
# =============================================================================

_NR_IMP_RX = re.compile(r"^\s*(?:pub\s+)?(?:use|mod|dep)\b")
_NR_ATTR_RX = re.compile(r"^\s*#\[")
_NR_CONT_RX = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(struct|trait|impl|mod|contract)\s+(?:<[^>]*>\s+)?([A-Za-z_][A-Za-z0-9_:]*)")
_NR_FN_RX = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:unconstrained\s+|comptime\s+)*fn\s+([A-Za-z_][A-Za-z0-9_]*)")
_NR_TYPE_RX = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(type|global|comptime)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_noir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Noir (`.nr`): `use`/`mod`, `struct`/`trait`/`impl`/`contract` containers, `fn`/`unconstrained fn`, `global`/`type`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_nr(idx: int, floor: int) -> int:
        cur = idx
        k = idx - 1
        while k >= floor:
            ks = lines[k].strip()
            if not ks:
                break
            if ks.startswith("//") or ks.endswith("*/") or _NR_ATTR_RX.match(ks):
                if ks.endswith("*/") and "/*" not in ks:
                    while k > floor and "/*" not in lines[k]:
                        k -= 1
                cur = k
                k -= 1
                continue
            break
        return cur

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or _NR_ATTR_RX.match(lines[i]):
                i += 1
                continue

            if not prefix and _NR_IMP_RX.match(ms) and "{" not in ms:
                st = _attach_nr(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _NR_IMP_RX.match(jm) and "{" not in jm:
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _NR_CONT_RX.match(ms)
            if mc:
                kw, raw_nm = mc.group(1), mc.group(2)
                cname = re.sub(r"[^A-Za-z0-9_]+", "_", raw_nm).strip("_") or kw
                qname = f"{prefix}{cname}"
                st = _attach_nr(i, floor)
                open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                if has_b and kw in ("impl", "trait", "mod", "contract") and close_l > open_l + 1:
                    events.append(
                        _mk(lines, path, st, open_l, "class", unique(qname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1)
                    )
                    _walk(open_l + 1, close_l, f"{qname}.")
                else:
                    events.append(_mk(lines, path, st, close_l, "class", unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            mf = _NR_FN_RX.match(ms)
            if mf:
                st = _attach_nr(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "method" if prefix else "func"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mt = _NR_TYPE_RX.match(ms)
            if mt:
                st = _attach_nr(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "type" if mt.group(1) == "type" else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{mt.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 2. SuperCollider (.scd — Live Audio Synthesis & Algorithmic Composition)
# =============================================================================

_SCD_DEF_RX = re.compile(r"^\s*(SynthDef|Pdef|Tdef|Ndef|Fdef|MIDIdef|OSCdef|ProxySpace)\s*(?:\.new)?\s*\(\s*([\\':A-Za-z0-9_\"-]+)")
_SCD_VAR_RX = re.compile(r"^\s*(~[A-Za-z_][A-Za-z0-9_]*)\s*=")


def extract_supercollider_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SuperCollider (`.scd`): `SynthDef`/`Pdef`/`Tdef`/`Ndef`/`OSCdef`, `~envvar = { ... }`, top-level `(...)` eval blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _balanced_end(start_i: int) -> int:
        depth = 0
        opened = False
        for k in range(start_i, n):
            for ch in masked[k]:
                if ch in "([{":
                    depth += 1
                    opened = True
                elif ch in ")]}" and depth > 0:
                    depth -= 1
                elif ch == ";" and depth == 0:
                    return k
            if opened and depth == 0:
                return k
        return n - 1

    while i < n:
        ms = masked[i].strip()
        if not ms or ms in (";", ")", "}", "]"):
            i += 1
            continue

        md = _SCD_DEF_RX.match(lines[i])
        if md:
            st = _attach_c_doc_blank(lines, i, floor)
            end_i = _balanced_end(i)
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", md.group(2)).strip("_") or md.group(1)
            events.append(_mk(lines, path, st, end_i, "func", unique(f"{md.group(1)}_{nm}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mv = _SCD_VAR_RX.match(ms)
        if mv:
            st = _attach_c_doc_blank(lines, i, floor)
            end_i = _balanced_end(i)
            nm = mv.group(1).lstrip("~")
            kind = "func" if "{" in "".join(masked[i : min(i + 2, end_i + 1)]) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        st = _attach_c_doc_blank(lines, i, floor)
        end_i = _balanced_end(i)
        # Try to name `(...)` block after first SynthDef or ~var inside it
        nm = "eval_block"
        for k in range(i, min(i + 6, end_i + 1)):
            m1 = _SCD_DEF_RX.match(lines[k])
            if m1:
                nm = f"{m1.group(1)}_{re.sub(r'[^A-Za-z0-9_]+', '_', m1.group(2)).strip('_')}"
                break
            m2 = _SCD_VAR_RX.match(masked[k].strip())
            if m2:
                nm = m2.group(1).lstrip("~")
                break
        events.append(_mk(lines, path, st, end_i, "block", unique(nm, i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    if not events:
        ne = [idx for idx, ln in enumerate(lines) if ln.strip()]
        if ne:
            events.append(_mk(lines, path, ne[0], ne[-1], "doc", unique("__comments__", ne[0] + 1), b, _sig_from_line(lines[ne[0]])))
    return tuple(events)


# =============================================================================
# 3. Godot Shader (.gdshader — Godot Engine PBR / Canvas / Particle Shaders)
# =============================================================================

_GDS_HDR_RX = re.compile(r"^\s*(?:shader_type|render_mode|#include|#define|#pragma)\b")
_GDS_UNI_RX = re.compile(r"^\s*(?:global\s+|instance\s+)?(?:uniform|varying|const|group_uniforms)\b")
_GDS_STRUCT_RX = re.compile(r"^\s*struct\s+([A-Za-z_][A-Za-z0-9_]*)")
_GDS_FN_RX = re.compile(r"^\s*(?:[A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def extract_gdshader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Godot Shader (`.gdshader`): `shader_type`/`render_mode`, `uniform`/`varying`, `struct`, `vertex`/`fragment`/`light` funcs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms or ms in ("{", "}", ";"):
            i += 1
            continue

        if _GDS_HDR_RX.match(ms):
            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            if ms.startswith("#"):
                end_i = i
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _GDS_HDR_RX.match(jm):
                    end_i = j if jm.startswith("#") else _find_open_brace_or_semi(masked, j, n)[1]
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("header", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _GDS_UNI_RX.match(ms):
            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            j = end_i + 1
            while j < n and (j - st) < 60:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _GDS_UNI_RX.match(jm):
                    _, end_i, _ = _find_open_brace_or_semi(masked, j, n)
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "const", unique("uniforms", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mst = _GDS_STRUCT_RX.match(ms)
        if mst:
            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "type", unique(mst.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mf = _GDS_FN_RX.match(ms)
        if mf:
            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        st = _attach_c_doc_blank(lines, i, floor)
        _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
        events.append(_mk(lines, path, st, end_i, "const", unique("decl", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 4. NSIS (.nsi, .nsh — Nullsoft Scriptable Install System)
# =============================================================================

_NSI_IMP_RX = re.compile(r"^\s*!(?:include|addincludedir|addplugindir|define|undef|insertmacro)\b", re.I)
_NSI_OPEN_RX = re.compile(
    r"^\s*(Function|Section|SectionGroup|PageEx|!macro)\s*(?:/[A-Za-z]+\s+)*([^\r\n;#]*)",
    re.I,
)
_NSI_END_MAP = {
    "function": re.compile(r"^\s*FunctionEnd\b", re.I),
    "section": re.compile(r"^\s*SectionEnd\b", re.I),
    "sectiongroup": re.compile(r"^\s*SectionGroupEnd\b", re.I),
    "pageex": re.compile(r"^\s*PageExEnd\b", re.I),
    "!macro": re.compile(r"^\s*!macroend\b", re.I),
}


def extract_nsis_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """NSIS (`.nsi`/`.nsh`): `!include`/`!define`, `Function`, `Section`, `SectionGroup`, `!macro`, `PageEx`."""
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
        if not s or s.startswith((";", "#")):
            i += 1
            continue

        mo = _NSI_OPEN_RX.match(s)
        if mo:
            kw = mo.group(1).lower()
            raw_nm = mo.group(2).strip().strip('"').strip("'")
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", raw_nm).strip("_")[:40] or kw.lstrip("!")
            st = _attach_leading_comments(lines, i, floor, (";", "#"))
            end_rx = _NSI_END_MAP[kw]
            end_i = i
            for j in range(i + 1, n):
                end_i = j
                if end_rx.match(lines[j]):
                    break
            kind = "class" if kw in ("section", "sectiongroup", "pageex") else "func"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _NSI_IMP_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, (";", "#"))
            end_i = i
            j = i + 1
            while j < n and (j - st) < 60:
                js = lines[j].strip()
                if not js or js.startswith((";", "#")):
                    j += 1
                    continue
                if _NSI_IMP_RX.match(js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("directives", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Top-level installer attributes (`Name`, `OutFile`, `Var`, `LangString`, etc.)
        st = _attach_leading_comments(lines, i, floor, (";", "#"))
        end_i = i
        j = i + 1
        while j < n and (j - st) < 50:
            js = lines[j].strip()
            if not js or js.startswith((";", "#")):
                j += 1
                continue
            if _NSI_OPEN_RX.match(js) or _NSI_IMP_RX.match(js):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, st, end_i, "const", unique("attributes", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 5. jq (.jq — Functional Streaming JSON Query & Transformation Language)
# =============================================================================

_JQ_IMP_RX = re.compile(r"^\s*(?:module|import|include)\b")
_JQ_DEF_RX = re.compile(r"^\s*def\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*:")


def _mask_jq_lines(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    for raw in lines:
        buf: list[str] = []
        i = 0
        L = len(raw)
        in_str = False
        while i < L:
            ch = raw[i]
            if in_str:
                if ch == "\\" and i + 1 < L:
                    buf.append("  ")
                    i += 2
                elif ch == '"':
                    buf.append('"')
                    in_str = False
                    i += 1
                else:
                    buf.append(" ")
                    i += 1
            else:
                if ch == "#":
                    buf.append(" " * (L - i))
                    break
                if ch == '"':
                    buf.append('"')
                    in_str = True
                    i += 1
                else:
                    buf.append(ch)
                    i += 1
        out.append("".join(buf))
    return out


def extract_jq_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """jq (`.jq`): `module`/`import`/`include`, `def name(...): ...;`, top-level filter pipelines."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_jq_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _jq_def_end(start_i: int) -> int:
        # Track nested `def ... ;`, `if ... end`, `try`, parens/brackets/braces until matching top-level `;`
        pdepth = 0
        def_depth = 0
        for k in range(start_i, n):
            s = masked[k]
            # Count nested `def ` on subsequent lines (or after first `:` on start line)
            scan_s = s[s.find(":") + 1 :] if k == start_i and ":" in s else s
            def_depth += len(re.findall(r"\bdef\b", scan_s))
            for ch in scan_s:
                if ch in "([{":
                    pdepth += 1
                elif ch in ")]}" and pdepth > 0:
                    pdepth -= 1
                elif ch == ";" and pdepth == 0:
                    if def_depth > 0:
                        def_depth -= 1
                    else:
                        return k
        return n - 1

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        if _JQ_IMP_RX.match(ms):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = i
            while end_i < n and ";" not in masked[end_i]:
                end_i += 1
            end_i = min(end_i, n - 1)
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _JQ_IMP_RX.match(jm):
                    end_i = j
                    while end_i < n and ";" not in masked[end_i]:
                        end_i += 1
                    end_i = min(end_i, n - 1)
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _JQ_DEF_RX.match(ms)
        if md:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _jq_def_end(i)
            events.append(_mk(lines, path, st, end_i, "func", unique(md.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Top-level jq filter expression
        st = _attach_leading_comments(lines, i, floor, ("#",))
        end_i = i
        j = i + 1
        while j < n and (j - st) < 80:
            jm = masked[j].strip()
            if not jm:
                j += 1
                continue
            if _JQ_IMP_RX.match(jm) or _JQ_DEF_RX.match(jm):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, st, end_i, "func", unique("filter", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)
