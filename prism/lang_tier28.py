"""Skeleton extractors for Tier-28 universal OSS languages (stdlib only):
Wolfram Language (`.wl`, `.wls`), Gherkin BDD (`.feature`), BQN (`.bqn`),
Red / Red/System (`.red`, `.reds`), and Graphviz DOT (`.dot`, `.gv`).

Expands Prism v7.5 to 126 universal languages (100% Python stdlib, zero external deps).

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
    "extract_wolfram_skeleton",
    "extract_gherkin_skeleton",
    "extract_bqn_skeleton",
    "extract_red_skeleton",
    "extract_dot_skeleton",
]


# =============================================================================
# 1. Wolfram Language / Mathematica (.wl, .wls)
# =============================================================================

_WL_IMP_RX = re.compile(r"^\s*(?:BeginPackage|Needs|Get|EndPackage|Begin|End)\s*\[|^\s*<<")
_WL_FN_RX = re.compile(r"^([A-Za-z$`][A-Za-z0-9$`]*)\s*\[")
_WL_USAGE_RX = re.compile(r"^([A-Za-z$`][A-Za-z0-9$`]*)::([A-Za-z0-9_]+)\s*=")
_WL_ASSIGN_RX = re.compile(r"^([A-Za-z$`][A-Za-z0-9$`]*)\s*(?::=|=|\^:=|\^=)")


def _mask_wolfram_lines(lines: Sequence[str]) -> list[str]:
    """Mask Wolfram nested `(* ... *)` comments and `"..."` strings."""
    out: list[str] = []
    blk = 0
    in_dq = False
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            if blk:
                if line.startswith("(*", i):
                    blk += 1; buf.append("  "); i += 2
                elif line.startswith("*)", i):
                    blk -= 1; buf.append("  "); i += 2
                else:
                    buf.append(" "); i += 1
                continue
            if in_dq:
                if line[i] == "\\" and i + 1 < n:
                    buf.append("  "); i += 2
                elif line[i] == '"':
                    in_dq = False; buf.append(" "); i += 1
                else:
                    buf.append(" "); i += 1
                continue
            if line.startswith("(*", i):
                blk = 1; buf.append("  "); i += 2; continue
            if line[i] == '"':
                in_dq = True; buf.append(" "); i += 1; continue
            buf.append(line[i]); i += 1
        out.append("".join(buf))
    return out


def _attach_wl_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    while st > floor:
        prev = lines[st - 1].strip()
        if not prev:
            break
        if prev.endswith("*)"):
            k = st - 1
            while k >= floor and "(*" not in lines[k]:
                k -= 1
            if k >= floor and lines[k].lstrip().startswith("(*"):
                st = k
                continue
        break
    return st


def _find_wl_expr_end(masked: Sequence[str], start_i: int, n: int) -> int:
    """Find end of a Wolfram top-level expression balanced across `[]`, `()`, `{}`, and `<| |>`."""
    d_br = d_pa = d_cu = d_as = 0
    for j in range(start_i, n):
        m = masked[j]
        k, ml = 0, len(m)
        while k < ml:
            if m.startswith("<|", k):
                d_as += 1; k += 2; continue
            if m.startswith("|>", k) and d_as > 0:
                d_as -= 1; k += 2; continue
            ch = m[k]
            if ch == "[": d_br += 1
            elif ch == "]" and d_br > 0: d_br -= 1
            elif ch == "(": d_pa += 1
            elif ch == ")" and d_pa > 0: d_pa -= 1
            elif ch == "{": d_cu += 1
            elif ch == "}" and d_cu > 0: d_cu -= 1
            k += 1
        if d_br == 0 and d_pa == 0 and d_cu == 0 and d_as == 0:
            ms = m.strip()
            # Continue if line ends with infix/definition operator or next line is indented
            if ms.endswith((":=", "=", "->", ":>", "+", "-", "*", "/", "&", "&&", "||", "|", ",", ";", "\\")):
                if ms.endswith(";") and j + 1 < n and (not masked[j + 1].strip() or not masked[j + 1][0].isspace()):
                    return j
                if j + 1 < n and masked[j + 1].strip():
                    continue
            if j + 1 < n and masked[j + 1].strip() and masked[j + 1][0].isspace():
                continue
            return j
    return n - 1


def extract_wolfram_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Wolfram Language (`.wl`, `.wls`): `BeginPackage`/`Needs`, `::usage`, `f[x_] := ...`, and top-level symbols."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_wolfram_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        if _WL_IMP_RX.match(ms):
            st = _attach_wl_doc(lines, i, floor)
            end_i = _find_wl_expr_end(masked, i, n)
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1; continue
                if _WL_IMP_RX.match(jm):
                    end_i = _find_wl_expr_end(masked, j, n)
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mu = _WL_USAGE_RX.match(ms)
        if mu:
            st = _attach_wl_doc(lines, i, floor)
            end_i = _find_wl_expr_end(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "doc" if mu.group(2) == "usage" else "const", unique(f"{mu.group(1)}_{mu.group(2)}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mf = _WL_FN_RX.match(ms)
        if mf and not lines[i][0].isspace():
            st = _attach_wl_doc(lines, i, floor)
            end_i = _find_wl_expr_end(masked, i, n)
            chunk = "\n".join(masked[i : end_i + 1])
            kind = "func" if (":=" in chunk or "=" in chunk) else "block"
            events.append(_mk(lines, path, st, end_i, kind, unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        ma = _WL_ASSIGN_RX.match(ms)
        if ma and not lines[i][0].isspace():
            st = _attach_wl_doc(lines, i, floor)
            end_i = _find_wl_expr_end(masked, i, n)
            kind = "block" if (end_i - st >= 30) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(ma.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Anonymous top-level Wolfram data expression (`<| ... |>`, `{ ... }`) e.g. `LongNames.wl`
        if not lines[i][0].isspace() and ms.startswith(("<|", "{", "(")):
            st = _attach_wl_doc(lines, i, floor)
            end_i = _find_wl_expr_end(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "block", unique(f"data_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 2. Gherkin BDD (.feature — Cucumber / Behave / SpecFlow)
# =============================================================================

_GHK_HDR_RX = re.compile(
    r"^\s*(Feature|Rule|Background|Scenario Outline|Scenario Template|Scenario|Examples|Scenarios)\s*:\s*(.*)"
)
_GHK_I18N_HDR_RX = re.compile(r"^(\s{0,4})([^\W\d_][^\W\d_ \t'-]{1,28})\s*:\s*(.*)")


def extract_gherkin_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Gherkin (`.feature`): `Feature:`/`Rule:` sections and `Background:`/`Scenario:`/`Examples:` specs with `@tag` & i18n support."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    has_i18n = any(re.match(r"^\s*#\s*language\s*:", ln, re.I) for ln in lines[:5])

    # Locate all section headers outside `"""` docstrings
    headers: list[tuple[int, str, str, bool]] = []
    in_doc = False
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith(('"""', "```")):
            in_doc = not in_doc
            continue
        if in_doc:
            continue
        m = _GHK_HDR_RX.match(ln)
        if m:
            headers.append((i, m.group(1), m.group(2).strip(), m.group(1) in ("Feature", "Rule")))
        elif has_i18n:
            mi = _GHK_I18N_HDR_RX.match(ln)
            if mi:
                ind, kw, title = mi.group(1), mi.group(2).strip(), mi.group(3).strip()
                headers.append((i, kw, title, len(ind) == 0))

    if not headers:
        return ()

    events: list[SkeletonEvent] = []
    floor = 0
    for idx, (li, kw, title, is_container) in enumerate(headers):
        # Attach preceding `@tag` and `#` comment lines
        st = li
        while st > floor:
            prev = lines[st - 1].strip()
            if prev.startswith(("@", "#")):
                st -= 1
                continue
            break
        # End just before next header's attached tags/comments (or EOF)
        if idx + 1 < len(headers):
            nxt_li = headers[idx + 1][0]
            nxt_st = nxt_li
            while nxt_st > li + 1:
                prev = lines[nxt_st - 1].strip()
                if prev.startswith(("@", "#")):
                    nxt_st -= 1
                    continue
                break
            end_i = nxt_st - 1
        else:
            end_i = n - 1
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        if end_i < st:
            end_i = li
        slug = re.sub(r"[^A-Za-z0-9_]+", "_", title).strip("_")[:40] or f"{re.sub(r'[^A-Za-z0-9_]+', '_', kw).lower()}_L{li + 1}"
        kind = "class" if is_container else "func"
        events.append(_mk(lines, path, st, end_i, kind, unique(slug, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1

    return tuple(events)


# =============================================================================
# 3. BQN Array Language (.bqn)
# =============================================================================

_BQN_DEF_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(←|⇐|↩)")
_BQN_EXPORT_RX = re.compile(r"^[⟨\[].*⇐|^\s*⇐")


def _mask_bqn_lines(lines: Sequence[str]) -> list[str]:
    """Mask BQN `#` comments, `"..."` strings, and `'c'` character literals."""
    out: list[str] = []
    in_dq = False
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            ch = line[i]
            if in_dq:
                if ch == '"':
                    if i + 1 < n and line[i + 1] == '"':
                        buf.append("  "); i += 2
                    else:
                        in_dq = False; buf.append(" "); i += 1
                else:
                    buf.append(" "); i += 1
                continue
            if ch == "#":
                buf.append(" " * (n - i)); break
            if ch == '"':
                in_dq = True; buf.append(" "); i += 1; continue
            if ch == "'" and i + 2 < n and line[i + 2] == "'":
                buf.append("   "); i += 3; continue
            buf.append(ch); i += 1
        out.append("".join(buf))
    return out


def _find_bqn_end(masked: Sequence[str], start_i: int, n: int) -> int:
    d_cu = d_pa = d_br = d_an = 0
    for j in range(start_i, n):
        for ch in masked[j]:
            if ch == "{": d_cu += 1
            elif ch == "}" and d_cu > 0: d_cu -= 1
            elif ch == "(": d_pa += 1
            elif ch == ")" and d_pa > 0: d_pa -= 1
            elif ch == "[": d_br += 1
            elif ch == "]" and d_br > 0: d_br -= 1
            elif ch == "⟨": d_an += 1
            elif ch == "⟩" and d_an > 0: d_an -= 1
        if d_cu == 0 and d_pa == 0 and d_br == 0 and d_an == 0:
            return j
    return n - 1


def extract_bqn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """BQN (`.bqn`): `•Import` bindings, `Name ← { ... }` functions/modifiers, and `⇐` module exports."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_bqn_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        md = _BQN_DEF_RX.match(ms)
        if md and not lines[i][0].isspace():
            nm = md.group(1)
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _find_bqn_end(masked, i, n)
            raw_chunk = "\n".join(lines[i : end_i + 1])
            if "•Import" in raw_chunk:
                kind = "imports"
            elif "{" in "\n".join(masked[i : end_i + 1]) or nm[0].isupper() or nm.startswith("_"):
                kind = "func"
            else:
                kind = "block" if (end_i - st >= 30) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _BQN_EXPORT_RX.match(ms) or (not lines[i][0].isspace()):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _find_bqn_end(masked, i, n)
            kind = "imports" if ("•Import" in lines[i] or "⇐" in ms) else "block"
            events.append(_mk(lines, path, st, end_i, kind, unique(f"expr_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4. Red & Red/System (.red, .reds)
# =============================================================================

_RED_HDR_RX = re.compile(r"^\s*(?:Red(?:/System)?\s*\[|#(?:include|import|system|syscall)\b)")
_RED_DEF_RX = re.compile(r"^\s*#define\s+([A-Za-z0-9_/?!+*<>=-]+)")
_RED_SET_RX = re.compile(r"^([A-Za-z_.][A-Za-z0-9_./?!*<>=-]*):\s*(.*)")
_RED_FN_KW = frozenset({"func", "function", "does", "has", "routine", "action!", "native!"})
_RED_OBJ_KW = frozenset({"context", "object", "reactor", "deep-reactor", "make"})


def _mask_red_lines(lines: Sequence[str]) -> list[str]:
    """Mask Red `;` comments, `"..."` strings, and nested `{ ... }` multi-line strings."""
    out: list[str] = []
    str_brace = 0
    in_dq = False
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            ch = line[i]
            if str_brace:
                if ch == "^" and i + 1 < n:
                    buf.append("  "); i += 2
                elif ch == "{":
                    str_brace += 1; buf.append(" "); i += 1
                elif ch == "}":
                    str_brace -= 1; buf.append(" "); i += 1
                else:
                    buf.append(" "); i += 1
                continue
            if in_dq:
                if ch == "^" and i + 1 < n:
                    buf.append("  "); i += 2
                elif ch == '"':
                    in_dq = False; buf.append(" "); i += 1
                else:
                    buf.append(" "); i += 1
                continue
            if ch == ";":
                buf.append(" " * (n - i)); break
            if ch == '"':
                in_dq = True; buf.append(" "); i += 1; continue
            if ch == "{":
                str_brace = 1; buf.append(" "); i += 1; continue
            buf.append(ch); i += 1
        out.append("".join(buf))
    return out


def _find_red_bracket_end(masked: Sequence[str], start_i: int, n: int, blocks_needed: int = 1) -> int:
    """Find closing line after `blocks_needed` top-level `[...]` blocks in Red."""
    depth = 0
    closed = 0
    for j in range(start_i, n):
        for ch in masked[j]:
            if ch == "[":
                depth += 1
            elif ch == "]" and depth > 0:
                depth -= 1
                if depth == 0:
                    closed += 1
        if depth == 0 and closed >= blocks_needed:
            return j
    return start_i


def extract_red_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Red & Red/System (`.red`, `.reds`): `Red [...]`/`#include`, `context`/`object`, `func`/`function`/`does`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_red_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        if _RED_HDR_RX.match(ms):
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = _find_red_bracket_end(masked, i, n, 1) if "[" in ms else i
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1; continue
                if _RED_HDR_RX.match(jm):
                    end_i = _find_red_bracket_end(masked, j, n, 1) if "[" in jm else j
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mdef = _RED_DEF_RX.match(ms)
        if mdef:
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = _find_red_bracket_end(masked, i, n, 1) if "[" in ms else i
            nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mdef.group(1)).strip("_") or f"def_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "const", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mset = _RED_SET_RX.match(ms)
        if mset and not lines[i][0].isspace():
            raw_nm, rest = mset.group(1), mset.group(2).strip()
            tok0 = rest.split()[0] if rest else ""
            st = _attach_leading_comments(lines, i, floor, (";",))
            if tok0 in _RED_FN_KW:
                need = 1 if tok0 == "does" else 2
                end_i = _find_red_bracket_end(masked, i, n, need)
                kind = "func"
            elif tok0 in _RED_OBJ_KW:
                end_i = _find_red_bracket_end(masked, i, n, 1)
                kind = "class"
            elif "[" in rest:
                end_i = _find_red_bracket_end(masked, i, n, 1)
                kind = "block" if (end_i - st >= 30) else "const"
            else:
                end_i = i
                kind = "const"
            nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_nm).strip("_") or f"sym_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), band or ("TYPES" if kind == "class" else b), _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    # Fallback for Redcode (Core War `.red` assembly files sharing `.red` suffix) or bare Red scripts
    if not events:
        first_code = next((idx for idx in range(n) if masked[idx].strip()), None)
        if first_code is not None:
            st = _attach_leading_comments(lines, first_code, 0, (";",))
            end_i = n - 1
            while end_i > first_code and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, st, end_i, "block", unique("program", first_code + 1), b, _sig_from_line(lines[first_code])))

    return tuple(events)


# =============================================================================
# 5. Graphviz DOT (.dot, .gv)
# =============================================================================

_DOT_GRAPH_RX = re.compile(r"^\s*(?:strict\s+)?(digraph|graph)\b(?:\s+([A-Za-z0-9_\"-]+))?", re.I)
_DOT_SUB_RX = re.compile(r"^\s*subgraph\b(?:\s+([A-Za-z0-9_\"-]+))?", re.I)


def extract_dot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Graphviz DOT (`.dot`, `.gv`): `digraph`/`graph` containers with nested `subgraph` clusters."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk_sub(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms.startswith("#"):
                i += 1
                continue
            msub = _DOT_SUB_RX.match(ms)
            if msub:
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx = _find_matching_brace(masked, i, end_lim)
                if open_idx < 0:
                    end_idx = i
                raw_nm = (msub.group(1) or f"subgraph_L{i + 1}").strip('"')
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_nm).strip("_") or f"sub_L{i + 1}"
                events.append(_mk(lines, path, st, end_idx, "func", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue
            i += 1

    floor = 0
    i = 0
    while i < n:
        ms = masked[i].strip()
        if not ms or ms.startswith("#"):
            i += 1
            continue
        mg = _DOT_GRAPH_RX.match(ms)
        if mg:
            st = _attach_c_doc_ml(lines, i, floor)
            open_idx, end_idx = _find_matching_brace(masked, i, n)
            if open_idx < 0:
                end_idx = i
            raw_nm = (mg.group(2) or mg.group(1)).strip('"')
            nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_nm).strip("_") or f"graph_L{i + 1}"
            sym = unique(nm, i + 1)
            if open_idx >= 0 and end_idx > open_idx + 1:
                before = len(events)
                _walk_sub(open_idx + 1, end_idx, f"{sym}.")
                if len(events) > before:
                    head_end = max(open_idx, events[before].start_line - 2)
                    while head_end > open_idx and not lines[head_end].strip():
                        head_end -= 1
                    if head_end >= st and head_end < events[before].start_line - 1:
                        events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
            else:
                events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue
        i += 1

    return tuple(events)
