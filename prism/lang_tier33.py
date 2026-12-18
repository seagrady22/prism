"""Skeleton extractors for Tier-33 universal OSS languages (stdlib only):
LiveScript (`.ls`), Grain (`.gr`), Gnuplot (`.gp`, `.gnuplot`), REXX (`.rex`, `.rexx`), and D2 (`.d2`).

Expands Prism v8.0 to 151 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier12 import _find_matching_brace, _find_open_brace_or_semi
from prism.lang_tier13 import _attach_c_doc_ml
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_livescript_skeleton",
    "extract_grain_skeleton",
    "extract_gnuplot_skeleton",
    "extract_rexx_skeleton",
    "extract_d2_skeleton",
]


def _indent_end(lines: Sequence[str], start_i: int, base_ind: int, hi: int, cmt: str = "#") -> int:
    last = start_i
    for j in range(start_i + 1, hi):
        s = lines[j].strip()
        if not s:
            continue
        ind = len(lines[j]) - len(lines[j].lstrip(" \t"))
        if ind > base_ind:
            last = j
            continue
        if s.startswith(cmt):
            break
        break
    return last


# =============================================================================
# 1. LiveScript (.ls — Functional Compile-to-JS)
# =============================================================================

_LS_IMP_RX = re.compile(r"^(?:require!|import\b|.*=\s*require\b)")
_LS_CLS_RX = re.compile(r"^(?:export\s+)?class\s+([A-Za-z_$][A-Za-z0-9_$-]*)")
_LS_FN_RX = re.compile(r"^(?:(?:export|function)\s+)?([A-Za-z_$][A-Za-z0-9_$.-]*)\s*(?:=|:)\s*(?:(?:\([^)]*\)\s*)?[!~]?[-=]{1,2}>|function\b)")
_LS_NAMED_FN_RX = re.compile(r"^(?:export\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$-]*)")
_LS_METH_RX = re.compile(r"^\s*(@?[A-Za-z_$][A-Za-z0-9_$-]*)\s*:\s*(?:\([^)]*\)\s*)?[!~]?[-=]{1,2}>")
_LS_ASSIGN_RX = re.compile(r"^(?:export\s+)?([A-Za-z_$][A-Za-z0-9_$.-]*)\s*=")


def extract_livescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """LiveScript (`.ls`): `require!`/`import`, `class` containers with methods, arrow/named functions, top-level bindings."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _attach_ls(idx: int, fl: int) -> int:
        st = _attach_leading_comments(lines, idx, fl, ("#",))
        return _attach_c_doc_ml(lines, st, fl)

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1; continue
        if s.startswith("/*"):
            while i < n and "*/" not in lines[i]:
                i += 1
            i += 1; continue
        if ln[0].isspace():
            i += 1; continue

        if _LS_IMP_RX.match(s) and "->" not in s and "=>" not in s:
            st = _attach_ls(i, floor)
            end_i = _indent_end(lines, i, 0, n, "#")
            j = end_i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("#"):
                    j += 1; continue
                if not lines[j][0].isspace() and _LS_IMP_RX.match(js) and "->" not in js and "=>" not in js:
                    end_i = _indent_end(lines, j, 0, n, "#")
                    j = end_i + 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mc = _LS_CLS_RX.match(s)
        if mc:
            nm = mc.group(1)
            st = _attach_ls(i, floor)
            end_i = _indent_end(lines, i, 0, n, "#")
            sym = unique(nm, i + 1)
            inner_inds = [
                len(lines[k]) - len(lines[k].lstrip(" \t"))
                for k in range(i + 1, end_i + 1)
                if lines[k].strip() and not lines[k].lstrip().startswith("#")
            ]
            methods: list[SkeletonEvent] = []
            if inner_inds:
                m_ind = min(inner_inds)
                m_floor = i + 1
                k = i + 1
                while k <= end_i:
                    ks = lines[k].strip()
                    if not ks or ks.startswith("#"):
                        k += 1; continue
                    kind_ind = len(lines[k]) - len(lines[k].lstrip(" \t"))
                    if kind_ind == m_ind:
                        mm = _LS_METH_RX.match(lines[k])
                        if mm:
                            mst = _attach_ls(k, m_floor)
                            mend = _indent_end(lines, k, m_ind, end_i + 1, "#")
                            methods.append(_mk(lines, path, mst, mend, "method", unique(f"{sym}.{mm.group(1)}", k + 1), b, _sig_from_line(lines[k])))
                            m_floor = mend + 1; k = m_floor; continue
                    k += 1
            if methods:
                hdr_end = max(i, methods[0].start_line - 2)
                events.append(_mk(lines, path, st, hdr_end, "class", sym, band or "TYPES", _sig_from_line(ln), container_end_line=end_i + 1))
                events.extend(methods)
            else:
                events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        mnf = _LS_NAMED_FN_RX.match(s) or _LS_FN_RX.match(s)
        if mnf:
            st = _attach_ls(i, floor)
            end_i = _indent_end(lines, i, 0, n, "#")
            events.append(_mk(lines, path, st, end_i, "func", unique(mnf.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        ma = _LS_ASSIGN_RX.match(s)
        if ma:
            st = _attach_ls(i, floor)
            end_i = _indent_end(lines, i, 0, n, "#")
            kind = "block" if (end_i - st >= 25) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(ma.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1; i = floor; continue

        # Top-level expression block (e.g. module.exports / switch / do)
        st = _attach_ls(i, floor)
        end_i = _indent_end(lines, i, 0, n, "#")
        events.append(_mk(lines, path, st, end_i, "block", unique(f"expr_L{i + 1}", i + 1), b, _sig_from_line(ln)))
        floor = end_i + 1; i = floor

    return tuple(events)


# =============================================================================
# 2. Grain (.gr — Strongly-Typed WebAssembly Systems FP Language)
# =============================================================================

_GR_IMP_RX = re.compile(r"^\s*(?:module\s+|from\s+|include\s+|import\s+|provide\s*\{|provide\s+foreign)")
_GR_TYPE_RX = re.compile(r"^\s*(?:provide\s+)?(enum|record|type|exception)\s+([A-Za-z_][A-Za-z0-9_]*)")
_GR_LET_RX = re.compile(r"^\s*(?:provide\s+)?(?:foreign\s+wasm\s+)?let\s+(?:rec\s+|mut\s+)?([A-Za-z_][A-Za-z0-9_']*|\([^)]+\))")
_GR_ATTR_RX = re.compile(r"^\s*@[A-Za-z_][A-Za-z0-9_.]*")


def extract_grain_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Grain (`.gr`): `module`/`from..include`/`import`, `enum`/`record`/`type`/`exception`, `let`/`let rec` functions & values."""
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

    def _attach_gr(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        while st > fl and _GR_ATTR_RX.match(masked[st - 1].strip()):
            st -= 1
            st = _attach_c_doc_ml(lines, st, fl)
        return st

    def _find_gr_end(start_i: int) -> int:
        d_cu = d_pa = d_br = 0
        seen_brace = False
        for j in range(start_i, n):
            ms = masked[j].strip()
            if j > start_i and d_cu == 0 and d_pa == 0 and d_br == 0 and ms and not lines[j][0].isspace():
                if (
                    _GR_IMP_RX.match(ms)
                    or _GR_TYPE_RX.match(ms)
                    or _GR_LET_RX.match(ms)
                    or _GR_ATTR_RX.match(ms)
                    or lines[j].lstrip().startswith(("//", "/*"))
                ):
                    k = j - 1
                    while k > start_i and not lines[k].strip():
                        k -= 1
                    return k
            for ch in masked[j]:
                if ch == "{": d_cu += 1; seen_brace = True
                elif ch == "}" and d_cu > 0: d_cu -= 1
                elif ch == "(": d_pa += 1
                elif ch == ")" and d_pa > 0: d_pa -= 1
                elif ch == "[": d_br += 1
                elif ch == "]" and d_br > 0: d_br -= 1
            if seen_brace and d_cu == 0 and d_pa == 0 and d_br == 0:
                return j
        k = n - 1
        while k > start_i and not lines[k].strip():
            k -= 1
        return k

    while i < n:
        ms = masked[i].strip()
        if not ms or _GR_ATTR_RX.match(ms):
            i += 1; continue

        if _GR_IMP_RX.match(ms):
            st = _attach_gr(i, floor)
            end_i = i
            if "{" in ms and "}" not in ms:
                _, end_i = _find_matching_brace(masked, i, n)
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1; continue
                if _GR_IMP_RX.match(jm):
                    end_i = j
                    if "{" in jm and "}" not in jm:
                        _, end_i = _find_matching_brace(masked, j, n)
                    j = end_i + 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        mt = _GR_TYPE_RX.match(ms)
        if mt:
            kw, nm = mt.group(1), mt.group(2)
            st = _attach_gr(i, floor)
            end_i = _find_gr_end(i)
            kind = "class" if kw in ("enum", "record") else "type"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        ml = _GR_LET_RX.match(ms)
        if ml:
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", ml.group(1)).strip("_") or f"let_L{i + 1}"
            st = _attach_gr(i, floor)
            end_i = _find_gr_end(i)
            hdr = " ".join(masked[i:min(end_i + 1, i + 3)])
            kind = "func" if ("=>" in hdr or re.search(r"let\s+(?:rec\s+)?[A-Za-z_]\w*\s*\(", hdr)) else ("block" if (end_i - st >= 25) else "const")
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        i += 1

    return tuple(events)


# =============================================================================
# 3. Gnuplot (.gp, .gnuplot — Scientific Plotting & Curve Fitting DSL)
# =============================================================================

_GP_FN_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*=")
_GP_ASSIGN_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=")
_GP_DATA_RX = re.compile(r"^\s*(\$[A-Za-z_][A-Za-z0-9_]*)\s*<<\s*(\S+)")
_GP_CMD_RX = re.compile(r"^\s*(set|unset|reset|load|call|plot|splot|replot|fit|stats|do\s+for|if|while|print|system|bind|array)\b", re.I)


def extract_gnuplot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Gnuplot (`.gp`, `.gnuplot`): `load`/`set` setup blocks, `$DATA << EOD`, `f(x)=...` functions, `plot`/`splot`/`fit` commands."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _cont_end(start_i: int) -> int:
        j = start_i
        while j < n - 1 and lines[j].rstrip().endswith("\\"):
            j += 1
        if "{" in lines[j] and "}" not in lines[j]:
            d = 0
            for k in range(start_i, n):
                s = lines[k].split("#", 1)[0]
                d += s.count("{") - s.count("}")
                j = k
                if d <= 0:
                    break
        return j

    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("#"):
            i += 1; continue

        md = _GP_DATA_RX.match(s)
        if md:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            nm, marker = md.group(1), md.group(2)
            end_i = i + 1
            while end_i < n and lines[end_i].strip() != marker:
                end_i += 1
            end_i = min(end_i, n - 1)
            events.append(_mk(lines, path, st, end_i, "block", unique(nm.lstrip("$"), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        mf = _GP_FN_RX.match(s)
        if mf:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _cont_end(i)
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        # Group consecutive `set` / `unset` / `reset` / `load` configuration statements cleanly
        mc = _GP_CMD_RX.match(s)
        if mc:
            kw = mc.group(1).lower()
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _cont_end(i)
            if kw in ("set", "unset", "reset", "load", "call"):
                j = end_i + 1
                while j < n:
                    js = lines[j].strip()
                    if not js or js.startswith("#"):
                        j += 1; continue
                    jm = _GP_CMD_RX.match(js)
                    if jm and jm.group(1).lower() in ("set", "unset", "reset", "load", "call"):
                        end_i = _cont_end(j); j = end_i + 1; continue
                    break
                kind = "imports" if kw in ("load", "call") else "block"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{kw}_cfg", i + 1), b, _sig_from_line(lines[i])))
            else:
                events.append(_mk(lines, path, st, end_i, "block", unique(f"{kw.replace(' ', '_')}_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        ma = _GP_ASSIGN_RX.match(s)
        if ma:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _cont_end(i)
            events.append(_mk(lines, path, st, end_i, "const", unique(ma.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        st = _attach_leading_comments(lines, i, floor, ("#",))
        end_i = _cont_end(i)
        events.append(_mk(lines, path, st, end_i, "block", unique(f"stmt_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1; i = floor

    return tuple(events)


# =============================================================================
# 4. REXX / ooRexx (.rex, .rexx)
# =============================================================================

_RX_DIR_IMP = re.compile(r"^\s*::requires\b", re.I)
_RX_DIR_CLS = re.compile(r"^\s*::class\s+[\"']?([A-Za-z_][A-Za-z0-9_.$!-]*)[\"']?", re.I)
_RX_DIR_METH = re.compile(r"^\s*::(?:method|attribute|routine|constant|resource)\s+[\"']?([A-Za-z_][A-Za-z0-9_.$!-]*)[\"']?", re.I)
_RX_LABEL = re.compile(r"^([A-Za-z_@#$!?][A-Za-z0-9_@#$!?.]*):(?:\s|$)")


def _mask_rexx_lines(lines: Sequence[str]) -> list[str]:
    """Mask nested `/* ... */` block comments, `--` line comments, and strings in REXX."""
    out: list[str] = []
    blk = 0
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            if blk > 0:
                if line.startswith("/*", i):
                    blk += 1; buf.append("  "); i += 2
                elif line.startswith("*/", i):
                    blk -= 1; buf.append("  "); i += 2
                else:
                    buf.append(" "); i += 1
                continue
            if line.startswith("--", i):
                buf.append(" " * (n - i)); break
            if line.startswith("/*", i):
                blk = 1; buf.append("  "); i += 2; continue
            if line[i] in ('"', "'"):
                q = line[i]; buf.append(" "); i += 1
                while i < n:
                    if line[i] == q:
                        if i + 1 < n and line[i + 1] == q:
                            buf.append("  "); i += 2
                        else:
                            buf.append(" "); i += 1; break
                    else:
                        buf.append(" "); i += 1
                continue
            buf.append(line[i]); i += 1
        out.append("".join(buf))
    return out


def extract_rexx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """REXX / ooRexx (`.rex`, `.rexx`): `::requires`, `::class`, `::method`/`::routine`, and classic `label:` subroutines."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_rexx_lines(lines)
    unique = _make_unique()
    n = len(lines)

    # Collect all section/directive/label anchors in file order
    anchors: list[tuple[int, str, str]] = []
    cur_cls = ""
    for i in range(n):
        ms = masked[i].strip()
        if not ms:
            continue
        if _RX_DIR_IMP.match(ms):
            anchors.append((i, "imports", "imports"))
            continue
        mc = _RX_DIR_CLS.match(lines[i])
        if mc and masked[i].lstrip().lower().startswith("::class"):
            cur_cls = mc.group(1)
            anchors.append((i, "class", cur_cls))
            continue
        mm = _RX_DIR_METH.match(lines[i])
        if mm and masked[i].lstrip().startswith("::"):
            kw = masked[i].lstrip().split()[0].lower()
            nm = mm.group(1)
            if kw in ("::method", "::attribute") and cur_cls:
                anchors.append((i, "method", f"{cur_cls}.{nm}"))
            elif kw == "::constant":
                anchors.append((i, "const", f"{cur_cls}.{nm}" if cur_cls else nm))
            else:
                cur_cls = ""
                anchors.append((i, "func", nm))
            continue
        if not lines[i][0].isspace():
            ml = _RX_LABEL.match(ms)
            if ml:
                anchors.append((i, "func", ml.group(1)))

    def _attach_rx(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        return _attach_leading_comments(lines, st, fl, ("--",))

    events: list[SkeletonEvent] = []
    if not anchors:
        # Pure script without labels/directives
        first_c = next((k for k in range(n) if lines[k].strip()), 0)
        last_c = n - 1
        while last_c > first_c and not lines[last_c].strip():
            last_c -= 1
        events.append(_mk(lines, path, first_c, last_c, "block", unique("main", first_c + 1), b, _sig_from_line(lines[first_c])))
        return tuple(events)

    # Emit prologue main code before first anchor if any non-comment code exists
    floor = 0
    first_st = _attach_rx(anchors[0][0], 0)
    first_code = next((k for k in range(0, first_st) if masked[k].strip()), -1)
    if first_code >= 0:
        end_m = first_st - 1
        while end_m > first_code and not lines[end_m].strip():
            end_m -= 1
        events.append(_mk(lines, path, 0, end_m, "block", unique("main", 1), b, _sig_from_line(lines[first_code])))
        floor = end_m + 1

    idx = 0
    while idx < len(anchors):
        li, kind, nm = anchors[idx]
        st = _attach_rx(li, floor)
        if kind == "imports":
            last_idx = idx
            while last_idx + 1 < len(anchors) and anchors[last_idx + 1][1] == "imports":
                last_idx += 1
            end_i = anchors[last_idx][0]
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = end_i + 1
            idx = last_idx + 1
            continue
        nxt_li = anchors[idx + 1][0] if idx + 1 < len(anchors) else n
        end_i = _attach_rx(nxt_li, li + 1) - 1 if idx + 1 < len(anchors) else n - 1
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        end_i = max(li, end_i)
        events.append(_mk(lines, path, st, end_i, kind, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1
        idx += 1

    return tuple(events)


# =============================================================================
# 5. D2 (.d2 — Modern Declarative Architecture Diagram DSL)
# =============================================================================

_D2_EDGE_RX = re.compile(r"^\s*([^\s:{#]+(?:\s*<->|\s*->|\s*<-|\s*--)\s*[^\s:{#]+)")
_D2_NODE_RX = re.compile(r'^\s*(?:"([^"]+)"|\'([^\']+)\'|([A-Za-z0-9_.*$-]+))\s*:')


def _mask_d2_lines(lines: Sequence[str]) -> list[str]:
    """Mask D2 `#` comments, `\"\"\"...\"\"\"` block comments, and `|md ... |` code blocks."""
    out: list[str] = []
    in_blk = False
    pipe_end = ""
    for line in lines:
        s = line.strip()
        if pipe_end:
            if s == pipe_end or s.endswith(pipe_end):
                pipe_end = ""
            out.append(" " * len(line))
            continue
        if in_blk:
            if '"""' in line:
                in_blk = False
            out.append(" " * len(line))
            continue
        if s.startswith('"""'):
            if s.count('"""') == 1:
                in_blk = True
            out.append(" " * len(line))
            continue
        mp = re.search(r"(\|[a-zA-Z0-9]*)\s*$", line)
        if mp and not s.startswith("#"):
            # Block string like `|md` terminated by `|`
            pipe_end = "|"
            out.append(line[: mp.start()] + " " * (len(line) - mp.start()))
            continue
        # Strip inline `#` comment outside quotes
        buf: list[str] = []
        in_q = ""
        i, n = 0, len(line)
        while i < n:
            ch = line[i]
            if in_q:
                if ch == "\\" and i + 1 < n:
                    buf.append("  "); i += 2; continue
                if ch == in_q:
                    in_q = ""
                buf.append(" "); i += 1; continue
            if ch in ('"', "'"):
                in_q = ch; buf.append(" "); i += 1; continue
            if ch == "#":
                buf.append(" " * (n - i)); break
            buf.append(ch); i += 1
        out.append("".join(buf))
    return out


def extract_d2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """D2 (`.d2`): `vars`/`classes` containers, nested `{ ... }` diagram shapes, and grouped connections/edges."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_d2_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1; continue

        if "{" in ms:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            _, end_i = _find_matching_brace(masked, i, n)
            mn = _D2_NODE_RX.match(lines[i])
            nm = (mn.group(1) or mn.group(2) or mn.group(3)) if mn else re.sub(r"[^A-Za-z0-9_.-]+", "_", ms.split("{", 1)[0]).strip("_") or f"group_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "class", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        # Group consecutive flat statements/edges cleanly
        st = _attach_leading_comments(lines, i, floor, ("#",))
        end_i = i
        j = i + 1
        while j < n:
            jm = masked[j].strip()
            if not jm:
                j += 1; continue
            if "{" in jm:
                break
            end_i = j; j += 1
        mn = _D2_NODE_RX.match(lines[i])
        me = _D2_EDGE_RX.match(ms)
        nm = (mn.group(1) or mn.group(2) or mn.group(3)) if mn else ("edges" if me else f"decl_L{i + 1}")
        kind = "block" if (end_i - st >= 10) else "const"
        events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1; i = floor

    return tuple(events)
