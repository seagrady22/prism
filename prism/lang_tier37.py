"""Skeleton extractors for Tier-37 universal OSS languages (stdlib only):
BitBake (`.bb`, `.bbclass`), ASN.1 (`.asn`, `.asn1`), Stylus (`.styl`),
Pug/Jade (`.pug`, `.jade`), and Twig/Nunjucks (`.twig`, `.njk`).

Expands Prism v8.4 to 171 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier12 import _find_matching_brace
from prism.lang_tier13 import _attach_c_doc_ml
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_bitbake_skeleton",
    "extract_asn1_skeleton",
    "extract_stylus_skeleton",
    "extract_pug_skeleton",
    "extract_twig_skeleton",
]


def _ind_end(lines: Sequence[str], start_i: int, base_ind: int, hi: int) -> int:
    last = start_i
    for j in range(start_i + 1, hi):
        s = lines[j].strip()
        if not s: continue
        if (len(lines[j]) - len(lines[j].lstrip(" \t"))) > base_ind:
            last = j; continue
        break
    return last


# =============================================================================
# 1. BitBake (.bb, .bbclass — Yocto / OpenEmbedded Linux Recipe DSL)
# =============================================================================

_BB_IMP_RX = re.compile(r"^\s*(?:inherit|require|include|EXPORT_FUNCTIONS|addtask|deltask|addhandler)\b")
_BB_PY_FN_RX = re.compile(r"^\s*(?:python\s+([A-Za-z_][A-Za-z0-9_:-]*)\s*\(\s*\)|def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\()")
_BB_SH_FN_RX = re.compile(r"^\s*(?:fakeroot\s+)?([A-Za-z_][A-Za-z0-9_:-]*)\s*\(\s*\)\s*\{")
_BB_VAR_RX = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.:/\[\]${}-]*)\s*(?:\?=|\?\?=|:=|\+=|=\+|\.=|=\.|=)")


def extract_bitbake_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """BitBake (`.bb`, `.bbclass`): `inherit`/`require`/`include`, `python do_*()` / `def` / shell `do_*()`, recipe variables."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _brace_end(start_i: int) -> int:
        d = 0
        seen = False
        for j in range(start_i, n):
            s = lines[j].split("#", 1)[0]
            for ch in s:
                if ch == "{": d += 1; seen = True
                elif ch == "}" and d > 0: d -= 1
            if seen and d <= 0:
                return j
        return n - 1

    def _var_end(start_i: int) -> int:
        # Handle trailing backslash continuation or multi-line quoted values
        j = start_i
        in_q = False
        for ch in lines[j]:
            if ch == '"': in_q = not in_q
        while j + 1 < n and (in_q or lines[j].rstrip().endswith("\\")):
            j += 1
            for ch in lines[j]:
                if ch == '"': in_q = not in_q
        return j

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1; continue

        if _BB_IMP_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _var_end(i)
            j = end_i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("#"): j += 1; continue
                if _BB_IMP_RX.match(js):
                    end_i = _var_end(j); j = end_i + 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("directives", i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mp = _BB_PY_FN_RX.match(s)
        if mp:
            nm = mp.group(1) or mp.group(2)
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _brace_end(i) if "{" in s else _ind_end(lines, i, len(ln) - len(ln.lstrip(" \t")), n)
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        ms = _BB_SH_FN_RX.match(s)
        if ms:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _brace_end(i)
            events.append(_mk(lines, path, st, end_i, "func", unique(ms.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mv = _BB_VAR_RX.match(s)
        if mv:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _var_end(i)
            kind = "block" if (end_i - st >= 25) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(mv.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        i += 1

    return tuple(events)


# =============================================================================
# 2. ASN.1 (.asn, .asn1 — Telecom / X.509 / 5G Protocol Schema Language)
# =============================================================================

_ASN_MOD_RX = re.compile(r"^\s*([A-Za-z][A-Za-z0-9-]*)\b.*\bDEFINITIONS\b")
_ASN_IMP_RX = re.compile(r"^\s*(?:IMPORTS|EXPORTS)\b")
_ASN_DEF_RX = re.compile(r"^\s*([A-Za-z][A-Za-z0-9-]*)(?:\s*\{[^}]*\})?(?:\s+[A-Za-z0-9\s-]{0,40})?\s*::=")


def _mask_asn1_lines(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    blk = False
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            if blk:
                if line.startswith("*/", i): blk = False; buf.append("  "); i += 2
                else: buf.append(" "); i += 1
                continue
            if line.startswith("/*", i): blk = True; buf.append("  "); i += 2; continue
            if line.startswith("--", i): buf.append(" " * (n - i)); break
            if line[i] == '"':
                buf.append(" "); i += 1
                while i < n:
                    if line[i] == '"': buf.append(" "); i += 1; break
                    buf.append(" "); i += 1
                continue
            buf.append(line[i]); i += 1
        out.append("".join(buf))
    return out


def extract_asn1_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ASN.1 (`.asn`, `.asn1`): `DEFINITIONS ::= BEGIN`, `IMPORTS`/`EXPORTS`, `Type ::= SEQUENCE/CHOICE/ENUMERATED`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_asn1_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _attach_asn(idx: int, fl: int) -> int:
        st = _attach_leading_comments(lines, idx, fl, ("--",))
        return _attach_c_doc_ml(lines, st, fl)

    def _find_asn_def_end(start_i: int) -> int:
        d_cu = d_pa = 0
        seen_cu = False
        for j in range(start_i, n):
            ms = masked[j].strip()
            if j > start_i and d_cu == 0 and d_pa == 0 and ms:
                if _ASN_DEF_RX.match(ms) or _ASN_MOD_RX.match(ms) or _ASN_IMP_RX.match(ms) or ms == "END":
                    k = j - 1
                    while k > start_i and not lines[k].strip(): k -= 1
                    return k
            for ch in masked[j]:
                if ch == "{": d_cu += 1; seen_cu = True
                elif ch == "}" and d_cu > 0: d_cu -= 1
                elif ch == "(": d_pa += 1
                elif ch == ")" and d_pa > 0: d_pa -= 1
            if seen_cu and d_cu == 0 and d_pa == 0:
                # Look ahead 1 line for constraint `(SIZE(...))` or `WITH SYNTAX`
                if j + 1 < n and masked[j + 1].lstrip().startswith("("):
                    continue
                return j
        k = n - 1
        while k > start_i and not lines[k].strip(): k -= 1
        return k

    while i < n:
        ms = masked[i].strip()
        if not ms or ms in ("BEGIN", "END"):
            i += 1; continue

        if _ASN_IMP_RX.match(ms):
            st = _attach_asn(i, floor)
            end_i = i
            for k in range(i, n):
                end_i = k
                if ";" in masked[k]:
                    break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        mm = _ASN_MOD_RX.match(ms)
        if mm:
            st = _attach_asn(i, floor)
            end_i = i
            for k in range(i, min(n, i + 6)):
                end_i = k
                if "BEGIN" in masked[k]:
                    break
            events.append(_mk(lines, path, st, end_i, "imports", unique(mm.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        md = _ASN_DEF_RX.match(ms)
        if md:
            nm = md.group(1)
            st = _attach_asn(i, floor)
            end_i = _find_asn_def_end(i)
            hdr = " ".join(masked[i : min(end_i + 1, i + 2)])
            kind = "class" if any(k in hdr for k in ("SEQUENCE", "SET", "CHOICE", "ENUMERATED", "CLASS")) else "type"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        i += 1

    return tuple(events)


# =============================================================================
# 3. Stylus (.styl — Indentation-Based CSS Preprocessor)
# =============================================================================

_STYL_IMP_RX = re.compile(r"^\s*@(?:import|require|charset|css)\b")
_STYL_FN_RX = re.compile(r"^([A-Za-z_$-][A-Za-z0-9_-]*)\s*\([^)]*\)\s*(?:\{|$)")
_STYL_VAR_RX = re.compile(r"^([A-Za-z_$-][A-Za-z0-9_-]*)\s*(?:\?=|=)")


def extract_stylus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Stylus (`.styl`): `@import`/`@require`, mixins/functions, `$var = ...`, top-level selector blocks."""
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
        ln = lines[i]
        ms = masked[i].strip()
        if not ms or ln[0].isspace():
            i += 1; continue

        if _STYL_IMP_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            j = i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm: j += 1; continue
                if _STYL_IMP_RX.match(jm): end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mf = _STYL_FN_RX.match(ms)
        if mf:
            st = _attach_c_doc_ml(lines, i, floor)
            if "{" in ms:
                _, end_i = _find_matching_brace(masked, i, n)
            else:
                end_i = _ind_end(lines, i, 0, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mv = _STYL_VAR_RX.match(ms)
        if mv:
            st = _attach_c_doc_ml(lines, i, floor)
            if "{" in ms:
                _, end_i = _find_matching_brace(masked, i, n)
            else:
                end_i = _ind_end(lines, i, 0, n)
            kind = "block" if (end_i - st >= 25) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(mv.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        # Top-level selector / @media / @keyframes rule block
        st = _attach_c_doc_ml(lines, i, floor)
        if "{" in ms:
            _, end_i = _find_matching_brace(masked, i, n)
        else:
            # Multi-line comma-separated selectors before indented body
            j = i
            while j + 1 < n and masked[j].rstrip().endswith(","):
                j += 1
            end_i = _ind_end(lines, j, 0, n)
        nm = re.sub(r"[^A-Za-z0-9_@.-]+", "_", ms.split("{", 1)[0]).strip("_")[:48] or f"rule_L{i + 1}"
        events.append(_mk(lines, path, st, end_i, "block", unique(nm, i + 1), b, _sig_from_line(ln)))
        floor = end_i + 1; i = floor

    return tuple(events)


# =============================================================================
# 4. Pug / Jade (.pug, .jade — Indentation-Based HTML Template Engine)
# =============================================================================

_PUG_IMP_RX = re.compile(r"^(?:extends|include)\s+")
_PUG_MIXIN_RX = re.compile(r"^mixin\s+([A-Za-z_][A-Za-z0-9_-]*)")
_PUG_BLK_RX = re.compile(r"^(?:block(?:\s+(?:append|prepend))?|append|prepend)\s+([A-Za-z_][A-Za-z0-9_-]*)")


def extract_pug_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Pug/Jade (`.pug`, `.jade`): `extends`/`include`, `mixin`, `block`/`append`/`prepend`, top-level template trees."""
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
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("//") or ln[0].isspace():
            i += 1; continue

        if _PUG_IMP_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("//",))
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("//"): j += 1; continue
                if not lines[j][0].isspace() and _PUG_IMP_RX.match(js):
                    end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("includes", i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mm = _PUG_MIXIN_RX.match(s)
        if mm:
            st = _attach_leading_comments(lines, i, floor, ("//",))
            end_i = _ind_end(lines, i, 0, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mm.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mb = _PUG_BLK_RX.match(s)
        if mb:
            st = _attach_leading_comments(lines, i, floor, ("//",))
            end_i = _ind_end(lines, i, 0, n)
            events.append(_mk(lines, path, st, end_i, "class", unique(f"block_{mb.group(1)}", i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        st = _attach_leading_comments(lines, i, floor, ("//",))
        end_i = _ind_end(lines, i, 0, n)
        nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", s.split("(", 1)[0].split()[0]).strip("_")[:40] or f"tag_L{i + 1}"
        events.append(_mk(lines, path, st, end_i, "block", unique(nm, i + 1), b, _sig_from_line(ln)))
        floor = end_i + 1; i = floor

    return tuple(events)


# =============================================================================
# 5. Twig / Nunjucks (.twig, .njk — Server Template Engine DSL)
# =============================================================================

_TW_IMP_RX = re.compile(r"^\s*\{%-?\s*(?:extends|import|from|include|use)\b")
_TW_BLK_OPEN = re.compile(r"^\s*\{%-?\s*(block|macro)\s+([A-Za-z_][A-Za-z0-9_]*)")
_TW_SET_RX = re.compile(r"^\s*\{%-?\s*set\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_twig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Twig/Nunjucks (`.twig`, `.njk`): `{% extends/import/include %}`, `{% block %}`, `{% macro %}`, `{% set %}`, markup."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _find_end_tag(start_i: int, kw: str) -> int:
        open_rx = re.compile(r"\{%-?\s*" + kw + r"\b")
        close_rx = re.compile(r"\{%-?\s*end" + kw + r"\b")
        depth = 0
        for j in range(start_i, n):
            depth += len(open_rx.findall(lines[j]))
            depth -= len(close_rx.findall(lines[j]))
            if depth <= 0:
                return j
        return n - 1

    def _attach_twig_doc(idx: int, cur_floor: int) -> int:
        cur = idx
        k = idx - 1
        in_cmt = False
        while k >= cur_floor:
            ks = lines[k].strip()
            if in_cmt:
                cur = k
                if "{#" in ks:
                    in_cmt = False
                k -= 1
                continue
            if not ks:
                k -= 1
                continue
            if ks.endswith("#}"):
                cur = k
                if "{#" not in ks:
                    in_cmt = True
                k -= 1
                continue
            break
        return cur

    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("{#"):
            if s.startswith("{#"):
                while i < n and "#}" not in lines[i]:
                    i += 1
            i += 1; continue

        if _TW_IMP_RX.match(s):
            st = _attach_twig_doc(i, floor)
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js: j += 1; continue
                if _TW_IMP_RX.match(js): end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        mb = _TW_BLK_OPEN.match(s)
        if mb:
            kw, nm = mb.group(1), mb.group(2)
            st = _attach_twig_doc(i, floor)
            end_i = _find_end_tag(i, kw)
            kind = "func" if kw == "macro" else "class"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        ms = _TW_SET_RX.match(s)
        if ms:
            st = _attach_twig_doc(i, floor)
            end_i = _find_end_tag(i, "set") if "=" not in s else i
            events.append(_mk(lines, path, st, end_i, "const", unique(ms.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        # Contiguous template markup block until next top-level block/macro/import
        st = _attach_twig_doc(i, floor)
        end_i = i
        j = i + 1
        while j < n:
            js = lines[j].strip()
            if not js: j += 1; continue
            if _TW_IMP_RX.match(js) or _TW_BLK_OPEN.match(js) or _TW_SET_RX.match(js):
                break
            end_i = j; j += 1
        events.append(_mk(lines, path, st, end_i, "block", unique(f"template_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1; i = floor

    return tuple(events)
