"""Skeleton extractors for Tier-35 universal OSS languages (stdlib only):
AutoHotkey (`.ahk`), Clarity (`.clar`), ABAP (`.abap`), NVIDIA PTX GPU ISA (`.ptx`), and XSLT (`.xsl`, `.xslt`).

Expands Prism v8.2 to 161 universal languages (100% Python stdlib, zero external deps).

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
    "extract_ahk_skeleton",
    "extract_clarity_skeleton",
    "extract_abap_skeleton",
    "extract_ptx_skeleton",
    "extract_xslt_skeleton",
]


# =============================================================================
# 1. AutoHotkey (.ahk — v1/v2 Systems Automation Scripting)
# =============================================================================

_AHK_DIR_RX = re.compile(r"^\s*#(Include\w*|Requires|SingleInstance|NoTrayIcon|Persistent|Warn|HotIf\w*|If\w*|UseHook|MaxThreads\w*)\b", re.I)
_AHK_CLS_RX = re.compile(r"^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_AHK_FN_RX = re.compile(r"^\s*(?:static\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*(?:\{|=>|$)")
_AHK_HOTKEY_RX = re.compile(r"^\s*([#!^+<>~$*a-zA-Z0-9_ &:-]+)::")
_AHK_LABEL_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*):\s*$")
_AHK_SKIP = frozenset({"if", "else", "while", "for", "loop", "switch", "case", "catch", "try", "return", "until", "throw", "global", "local", "static"})


def _mask_ahk_lines(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    blk = False
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            if blk:
                if line.startswith("*/", i):
                    blk = False; buf.append("  "); i += 2
                else:
                    buf.append(" "); i += 1
                continue
            if line.startswith("/*", i):
                blk = True; buf.append("  "); i += 2; continue
            if line[i] == ";" and (i == 0 or line[i - 1].isspace()):
                buf.append(" " * (n - i)); break
            if line[i] in ('"', "'"):
                q = line[i]; buf.append(" "); i += 1
                while i < n:
                    if line[i] == "`" and i + 1 < n:
                        buf.append("  "); i += 2
                    elif line[i] == q:
                        buf.append(" "); i += 1; break
                    else:
                        buf.append(" "); i += 1
                continue
            buf.append(line[i]); i += 1
        out.append("".join(buf))
    return out


def extract_ahk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """AutoHotkey (`.ahk`): `#Include`/`#Requires` directives, `class` containers with methods, functions, hotkeys/labels."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_ahk_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_ahk(idx: int, fl: int) -> int:
        st = _attach_leading_comments(lines, idx, fl, (";",))
        return _attach_c_doc_ml(lines, st, fl)

    def _walk(lo: int, hi: int, pfx: str, in_cls: bool) -> None:
        floor = lo
        i = lo
        while i < hi:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}"):
                i += 1; continue

            if not in_cls and _AHK_DIR_RX.match(ms):
                st = _attach_ahk(i, floor)
                end_i = i
                j = i + 1
                while j < hi:
                    jm = masked[j].strip()
                    if not jm: j += 1; continue
                    if _AHK_DIR_RX.match(jm):
                        end_i = j; j += 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("directives", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            mc = _AHK_CLS_RX.match(ms)
            if mc:
                nm = f"{pfx}{mc.group(1)}"
                st = _attach_ahk(i, floor)
                open_l, end_i = _find_matching_brace(masked, i, hi)
                if open_l >= 0 and open_l <= i + 2:
                    sym = unique(nm, i + 1)
                    before = len(events)
                    _walk(open_l + 1, end_i, f"{sym}.", True)
                    if len(events) > before:
                        h_end = max(open_l, events[before].start_line - 2)
                        events.insert(before, _mk(lines, path, st, h_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_i + 1))
                    else:
                        events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                    floor = end_i + 1; i = floor; continue

            mf = _AHK_FN_RX.match(ms)
            if mf and mf.group(1).lower() not in _AHK_SKIP:
                open_l, end_i = _find_matching_brace(masked, i, hi)
                if (open_l >= 0 and open_l <= i + 2) or "=>" in ms:
                    st = _attach_ahk(i, floor)
                    fin = end_i if (open_l >= 0 and open_l <= i + 2) else i
                    events.append(_mk(lines, path, st, fin, "method" if in_cls else "func", unique(f"{pfx}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                    floor = fin + 1; i = floor; continue

            if not in_cls:
                mh = _AHK_HOTKEY_RX.match(lines[i])
                if mh and "::" in ms:
                    st = _attach_ahk(i, floor)
                    open_l, end_i = _find_matching_brace(masked, i, hi)
                    if open_l >= 0 and open_l <= i + 1:
                        fin = end_i
                    else:
                        # Single-line hotkey or until `return`
                        rest = ms.split("::", 1)[1].strip()
                        if rest:
                            fin = i
                        else:
                            fin = i
                            for k in range(i + 1, hi):
                                km = masked[k].strip().lower()
                                fin = k
                                if km == "return" or km.startswith("return "):
                                    break
                    nm = re.sub(r"[^A-Za-z0-9_]+", "_", mh.group(1)).strip("_") or f"hotkey_L{i + 1}"
                    events.append(_mk(lines, path, st, fin, "func", unique(f"hotkey_{nm}", i + 1), b, _sig_from_line(lines[i])))
                    floor = fin + 1; i = floor; continue

                ml = _AHK_LABEL_RX.match(ms)
                if ml and ml.group(1).lower() not in _AHK_SKIP:
                    st = _attach_ahk(i, floor)
                    fin = i
                    for k in range(i + 1, hi):
                        km = masked[k].strip()
                        if k > i + 1 and (_AHK_LABEL_RX.match(km) or _AHK_CLS_RX.match(km) or _AHK_FN_RX.match(km) or _AHK_HOTKEY_RX.match(lines[k])):
                            break
                        fin = k
                        kl = km.lower()
                        if kl == "return" or kl.startswith("return "):
                            break
                    while fin > i and not lines[fin].strip():
                        fin -= 1
                    events.append(_mk(lines, path, st, fin, "func", unique(ml.group(1), i + 1), b, _sig_from_line(lines[i])))
                    floor = fin + 1; i = floor; continue

            i += 1

    _walk(0, n, "", False)
    return tuple(events)


# =============================================================================
# 2. Clarity (.clar — Stacks / Bitcoin Smart-Contract Lisp)
# =============================================================================

_CL_IMP_RX = re.compile(r"^\s*\(\s*(?:use-trait|impl-trait)\b")
_CL_FORM_RX = re.compile(
    r"^\s*\(\s*(define-public|define-read-only|define-private|define-trait|"
    r"define-map|define-data-var|define-constant|define-fungible-token|define-non-fungible-token)\s+"
    r"(?:\(\s*)?([A-Za-z_][A-Za-z0-9_?!-]*)"
)


def _mask_clarity_lines(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            ch = line[i]
            if ch == ";":
                buf.append(" " * (n - i)); break
            if ch == '"':
                buf.append(" "); i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  "); i += 2
                    elif line[i] == '"':
                        buf.append(" "); i += 1; break
                    else:
                        buf.append(" "); i += 1
                continue
            buf.append(ch); i += 1
        out.append("".join(buf))
    return out


def extract_clarity_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Clarity (`.clar`): `use-trait`/`impl-trait`, `define-public`/`define-read-only`/`define-private`, `define-map`/`define-data-var`/`define-trait`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_clarity_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _sexp_end(start_i: int) -> int:
        depth = 0
        seen = False
        for j in range(start_i, n):
            for ch in masked[j]:
                if ch == "(": depth += 1; seen = True
                elif ch == ")": depth -= 1
            if seen and depth <= 0:
                return j
        return n - 1

    while i < n:
        ms = masked[i].strip()
        if not ms or not ms.startswith("("):
            i += 1; continue

        if _CL_IMP_RX.match(ms):
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = _sexp_end(i)
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm: j += 1; continue
                if _CL_IMP_RX.match(jm):
                    end_i = _sexp_end(j); j = end_i + 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("traits", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        mf = _CL_FORM_RX.match(ms)
        if mf:
            kw, nm = mf.group(1), mf.group(2)
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = _sexp_end(i)
            if kw in ("define-public", "define-read-only", "define-private"):
                kind = "func"
            elif kw == "define-trait":
                kind = "class"
            else:
                kind = "block" if (end_i - st >= 25) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        st = _attach_leading_comments(lines, i, floor, (";",))
        end_i = _sexp_end(i)
        events.append(_mk(lines, path, st, end_i, "block", unique(f"expr_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1; i = floor

    return tuple(events)


# =============================================================================
# 3. ABAP (.abap — SAP Enterprise Systems Language)
# =============================================================================

_AB_HDR_RX = re.compile(r"^\s*(?:REPORT|PROGRAM|FUNCTION-POOL|INCLUDE|TYPE-POOLS)\b", re.I)
_AB_CLS_OPEN = re.compile(r"^\s*(CLASS|INTERFACE)\s+([A-Za-z0-9_/-]+)", re.I)
_AB_CLS_CLOSE = re.compile(r"^\s*(ENDCLASS|ENDINTERFACE)\b", re.I)
_AB_METH_OPEN = re.compile(r"^\s*(METHOD|FORM|FUNCTION)\s+([A-Za-z0-9_~/-]+)", re.I)
_AB_METH_CLOSE = re.compile(r"^\s*(ENDMETHOD|ENDFORM|ENDFUNCTION)\b", re.I)
_AB_DECL_RX = re.compile(r"^\s*(?:TYPES|DATA|CONSTANTS|CLASS-DATA|STATICS|FIELD-SYMBOLS)\s*:?\s*([A-Za-z0-9_/-]+)?", re.I)


def extract_abap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ABAP (`.abap`): `REPORT`/`INCLUDE`, `CLASS`/`INTERFACE ... ENDCLASS`, `METHOD`/`FORM`/`FUNCTION ... END*`, `TYPES`/`DATA`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _is_cmt(ln: str) -> bool:
        return ln.startswith("*") or ln.lstrip().startswith('"')

    def _attach_ab(idx: int, fl: int) -> int:
        st = idx
        while st > fl and _is_cmt(lines[st - 1]):
            st -= 1
        return st

    def _stmt_end(start_i: int, hi: int) -> int:
        for j in range(start_i, hi):
            s = lines[j].split('"', 1)[0].rstrip()
            if s.endswith("."):
                return j
        return start_i

    def _walk(lo: int, hi: int, pfx: str) -> None:
        floor = lo
        i = lo
        while i < hi:
            ln = lines[i]
            s = ln.strip()
            if not s or _is_cmt(ln):
                i += 1; continue

            if not pfx and _AB_HDR_RX.match(s):
                st = _attach_ab(i, floor)
                end_i = _stmt_end(i, hi)
                j = end_i + 1
                while j < hi:
                    if not lines[j].strip() or _is_cmt(lines[j]): j += 1; continue
                    if _AB_HDR_RX.match(lines[j]):
                        end_i = _stmt_end(j, hi); j = end_i + 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("header", i + 1), b, _sig_from_line(ln)))
                floor = end_i + 1; i = floor; continue

            mc = _AB_CLS_OPEN.match(s)
            if mc:
                kw, nm = mc.group(1).upper(), mc.group(2).rstrip(".")
                st = _attach_ab(i, floor)
                # `CLASS foo DEFINITION DEFERRED.` is a single-statement forward decl
                hdr_end = _stmt_end(i, hi)
                hdr_txt = " ".join(lines[i : hdr_end + 1]).upper()
                if "DEFERRED" in hdr_txt or "LOAD" in hdr_txt:
                    events.append(_mk(lines, path, st, hdr_end, "type", unique(nm, i + 1), band or "TYPES", _sig_from_line(ln)))
                    floor = hdr_end + 1; i = floor; continue
                end_kw = "END" + kw
                end_i = hi - 1
                for k in range(hdr_end + 1, hi):
                    if not _is_cmt(lines[k]) and lines[k].lstrip().upper().startswith(end_kw):
                        end_i = k; break
                sym = unique(f"{nm}_impl" if "IMPLEMENTATION" in hdr_txt else nm, i + 1)
                before = len(events)
                _walk(hdr_end + 1, end_i, f"{sym}.")
                if len(events) > before:
                    h_e = max(hdr_end, events[before].start_line - 2)
                    events.insert(before, _mk(lines, path, st, h_e, "class", sym, band or "TYPES", _sig_from_line(ln), container_end_line=end_i + 1))
                else:
                    events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(ln)))
                floor = end_i + 1; i = floor; continue

            mm = _AB_METH_OPEN.match(s)
            if mm:
                kw, nm = mm.group(1).upper(), mm.group(2).rstrip(".")
                st = _attach_ab(i, floor)
                end_kw = "END" + kw
                end_i = hi - 1
                for k in range(i + 1, hi):
                    if not _is_cmt(lines[k]) and lines[k].lstrip().upper().startswith(end_kw):
                        end_i = k; break
                events.append(_mk(lines, path, st, end_i, "method" if pfx else "func", unique(f"{pfx}{nm}", i + 1), b, _sig_from_line(ln)))
                floor = end_i + 1; i = floor; continue

            md = _AB_DECL_RX.match(s)
            if md:
                st = _attach_ab(i, floor)
                end_i = _stmt_end(i, hi)
                nm = (md.group(1) or f"decl_L{i + 1}").rstrip(".")
                kind = "block" if (end_i - st >= 25) else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{pfx}{nm}", i + 1), b, _sig_from_line(ln)))
                floor = end_i + 1; i = floor; continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 4. NVIDIA PTX (.ptx — CUDA Parallel Thread Execution GPU ISA)
# =============================================================================

_PTX_HDR_RX = re.compile(r"^\s*\.(?:version|target|address_size|file|pragma|extern)\b")
_PTX_FN_RX = re.compile(
    r"^\s*(?:\.(?:visible|extern|weak|common)\s+)*\.(entry|func)\b"
    r"(?:\s*\([^)]*\))?\s+([A-Za-z0-9_.$%]+)"
)
_PTX_VAR_RX = re.compile(r"^\s*(?:\.(?:visible|extern|weak|common)\s+)*\.(global|const|shared|tex|surf|sampler)\b")
_PTX_SEC_RX = re.compile(r"^\s*\.section\s+([A-Za-z0-9_.$]+)")


def extract_ptx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """NVIDIA PTX (`.ptx`): `.version`/`.target`/`.address_size`, `.visible .entry`/`.func` GPU kernels, `.global`/`.const` tables."""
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
        if not ms:
            i += 1; continue

        if _PTX_HDR_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            j = i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm: j += 1; continue
                if _PTX_HDR_RX.match(jm):
                    end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("ptx_header", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        # Multi-line `.entry` / `.func` header (e.g. return param on next line)
        look = " ".join(masked[k].strip() for k in range(i, min(n, i + 4)) if masked[k].strip())
        mf = _PTX_FN_RX.match(look) if re.match(r"^\s*(?:\.(?:visible|extern|weak|common)\s+)*\.(?:entry|func)\b", ms) else None
        if mf:
            nm = mf.group(2)
            st = _attach_c_doc_ml(lines, i, floor)
            # Check if brace body or prototype ending in `;`
            open_l = -1
            semi_l = -1
            for k in range(i, n):
                if "{" in masked[k]:
                    open_l = k; break
                if ";" in masked[k] and k >= i:
                    # Ignore parameter semicolons inside `(...)`
                    if ")" in masked[k] or (k > i and "(" not in masked[k] and ".param" not in masked[k]):
                        semi_l = k; break
            if open_l >= 0:
                _, end_i = _find_matching_brace(masked, open_l, n)
            elif semi_l >= 0:
                end_i = semi_l
            else:
                end_i = i
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        if _PTX_VAR_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            for k in range(i, n):
                end_i = k
                if ";" in masked[k]:
                    break
            m_id = re.search(r"([A-Za-z_][A-Za-z0-9_.$]*)\s*(?:\[|=|;)", ms)
            nm = m_id.group(1) if m_id else f"global_L{i + 1}"
            kind = "block" if (end_i - st >= 25) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        msec = _PTX_SEC_RX.match(ms)
        if msec:
            st = _attach_c_doc_ml(lines, i, floor)
            open_l, end_i = _find_matching_brace(masked, i, n)
            fin = end_i if open_l >= 0 else i
            nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", msec.group(1)).strip("_") or f"section_L{i + 1}"
            events.append(_mk(lines, path, st, fin, "block", unique(f"section_{nm}", i + 1), b, _sig_from_line(lines[i])))
            floor = fin + 1; i = floor; continue

        i += 1

    return tuple(events)


# =============================================================================
# 5. XSLT (.xsl, .xslt — Functional XML Transformation Language)
# =============================================================================

_XSL_TAG_RX = re.compile(r"^\s*<xsl:(import|include|output|strip-space|preserve-space|namespace-alias|template|function|variable|param|key|attribute-set|decimal-format|mode)\b([^>]*)")


def extract_xslt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """XSLT (`.xsl`, `.xslt`): `<xsl:import>`/`<xsl:include>`, `<xsl:template>`, `<xsl:function>`, `<xsl:variable>`/`<xsl:key>`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _attach_xml_cmt(idx: int, fl: int) -> int:
        st = idx
        while st > fl:
            prev = lines[st - 1].strip()
            if prev.endswith("-->"):
                k = st - 1
                while k >= fl and "<!--" not in lines[k]:
                    k -= 1
                if k >= fl and lines[k].lstrip().startswith("<!--"):
                    st = k; continue
            break
        return st

    def _find_tag_end(start_i: int, tag: str) -> int:
        # First check self-closing `<xsl:tag ... />` across possibly multiple header lines
        for j in range(start_i, min(n, start_i + 10)):
            if "/>" in lines[j]:
                return j
            if ">" in lines[j]:
                break
        close_tok = f"</xsl:{tag}>"
        open_tok = f"<xsl:{tag}"
        depth = 0
        for j in range(start_i, n):
            ln = lines[j]
            depth += ln.count(open_tok)
            # Subtract self-closing occurrences on same line
            if open_tok in ln and "/>" in ln:
                depth -= 1
            depth -= ln.count(close_tok)
            if depth <= 0 and (close_tok in ln or "/>" in ln):
                return j
        return n - 1

    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("<!--"):
            if s.startswith("<!--"):
                while i < n and "-->" not in lines[i]:
                    i += 1
            i += 1; continue

        mt = _XSL_TAG_RX.match(s)
        if mt:
            tag = mt.group(1)
            attrs = mt.group(2)
            st = _attach_xml_cmt(i, floor)
            end_i = _find_tag_end(i, tag)
            if tag in ("import", "include", "output", "strip-space", "preserve-space", "namespace-alias"):
                j = end_i + 1
                while j < n:
                    js = lines[j].strip()
                    if not js: j += 1; continue
                    jm = _XSL_TAG_RX.match(js)
                    if jm and jm.group(1) in ("import", "include", "output", "strip-space", "preserve-space", "namespace-alias"):
                        end_i = _find_tag_end(j, jm.group(1)); j = end_i + 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("xsl_imports", i + 1), b, _sig_from_line(lines[i])))
            else:
                m_nm = re.search(r'(?:name|match)\s*=\s*["\']([^"\']+)["\']', " ".join(lines[i : min(n, i + 3)]))
                raw_nm = m_nm.group(1) if m_nm else f"{tag}_L{i + 1}"
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_nm).strip("_") or f"{tag}_L{i + 1}"
                kind = "func" if tag in ("template", "function") else ("block" if (end_i - st >= 25) else "const")
                events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        i += 1

    return tuple(events)
