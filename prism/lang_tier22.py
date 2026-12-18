"""Skeleton extractors for Tier-22 universal OSS languages (stdlib only):
Bison/Yacc & Flex (`.y`, `.yy`, `.l`), Raku (`.raku`, `.rakumod`),
COBOL (`.cob`, `.cbl`, `.cpy`), Smalltalk (`.st`), and Forth (`.fth`, `.4th`).

Expands Prism v6.9 to 95 universal languages (100% Python stdlib, zero external deps).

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
    "extract_yacc_skeleton",
    "extract_raku_skeleton",
    "extract_cobol_skeleton",
    "extract_smalltalk_skeleton",
    "extract_forth_skeleton",
]


# =============================================================================
# 1. Bison / Yacc / Flex (.y, .yy, .l)
# =============================================================================

_YACC_DIR_RX = re.compile(r"^%(?:token|type|left|right|nonassoc|precedence|start|define|param|code|union|destructor|printer|expect|locations|parse-param|lex-param|option|x|s)\b")
_YACC_RULE_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*)\s*:")
_YACC_RULE_HEAD_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*)\s*$")


def extract_yacc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Bison/Yacc & Flex (`.y`, `.yy`, `.l`): prologue `%{ ... %}`, `%token`/`%type` decls, grammar rules, C epilogue."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    # Locate the two `%%` section dividers
    seps = [i for i, ln in enumerate(masked) if ln.strip() == "%%"]
    sec1_end = seps[0] if seps else n
    sec2_start = seps[0] + 1 if seps else n
    sec2_end = seps[1] if len(seps) >= 2 else n
    sec3_start = seps[1] + 1 if len(seps) >= 2 else n

    # Section 1: prologue & directives
    floor = 0
    i = 0
    while i < sec1_end:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith("%{"):
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            for j in range(i + 1, sec1_end):
                if lines[j].strip().startswith("%}"):
                    end_i = j
                    break
            else:
                end_i = sec1_end - 1
            events.append(_mk(lines, path, st, end_i, "imports", unique("prologue", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue
        if _YACC_DIR_RX.match(masked[i].strip()):
            st = _attach_c_doc_ml(lines, i, floor)
            kw = masked[i].strip().split()[0].lstrip("%")
            if "{" in masked[i] and kw in ("union", "code", "destructor", "printer"):
                _, end_i = _find_matching_brace(masked, i, sec1_end)
            else:
                end_i = i
                j = i + 1
                while j < sec1_end:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _YACC_DIR_RX.match(jm) and "{" not in masked[j]:
                        end_i = j
                        j += 1
                        continue
                    break
            events.append(_mk(lines, path, st, end_i, "const", unique(kw, i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue
        i += 1

    # Section 2: Grammar rules (col-0 `rule_name : ... ;`)
    if sec2_start < sec2_end:
        floor = sec2_start
        i = sec2_start
        anchors: list[tuple[int, str]] = []
        depth = 0
        for k in range(sec2_start, sec2_end):
            if depth == 0:
                mr = _YACC_RULE_RX.match(masked[k])
                if mr:
                    anchors.append((k, mr.group(1)))
                else:
                    mh = _YACC_RULE_HEAD_RX.match(masked[k])
                    if mh:
                        for j in range(k + 1, min(sec2_end, k + 4)):
                            js = masked[j].strip()
                            if not js:
                                continue
                            if js.startswith(":"):
                                anchors.append((k, mh.group(1)))
                            break
            for ch in masked[k]:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth = max(0, depth - 1)
        if anchors:
            for idx_a, (li, nm) in enumerate(anchors):
                st = _attach_c_doc_ml(lines, li, floor)
                nxt = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else sec2_end
                nxt_doc = _attach_c_doc_ml(lines, nxt, li + 1) if nxt < sec2_end else sec2_end
                end_i = max(li, nxt_doc - 1)
                while end_i > li and not lines[end_i].strip():
                    end_i -= 1
                events.append(_mk(lines, path, st, end_i, "func", unique(nm, li + 1), b, _sig_from_line(lines[li])))
                floor = end_i + 1
        else:
            # Flex regex rules block
            nonblank = [k for k in range(sec2_start, sec2_end) if lines[k].strip()]
            if nonblank:
                events.append(_mk(lines, path, nonblank[0], nonblank[-1], "func", unique("lexer_rules", nonblank[0] + 1), b, _sig_from_line(lines[nonblank[0]])))

    # Section 3: C epilogue (delegate C-like function extraction via simple brace scan)
    if sec3_start < n:
        nonblank = [k for k in range(sec3_start, n) if lines[k].strip()]
        if nonblank:
            # Emit individual C functions if present, else single epilogue block
            c_fn_rx = re.compile(r"^[A-Za-z_][A-Za-z0-9_*\s]*\b([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*$")
            floor = sec3_start
            i = sec3_start
            before = len(events)
            while i < n:
                ms = masked[i].strip()
                if not ms or masked[i][0].isspace():
                    i += 1
                    continue
                mf = c_fn_rx.match(masked[i])
                if mf and mf.group(1) not in ("if", "for", "while", "switch", "return"):
                    open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, n)
                    if has_b:
                        st = _attach_c_doc_ml(lines, i, floor)
                        events.append(_mk(lines, path, st, end_idx, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
                        floor = end_idx + 1
                        i = floor
                        continue
                i += 1
            if len(events) == before:
                events.append(_mk(lines, path, nonblank[0], nonblank[-1], "func", unique("epilogue", nonblank[0] + 1), b, _sig_from_line(lines[nonblank[0]])))

    return tuple(events)


# =============================================================================
# 2. Raku (.raku, .rakumod)
# =============================================================================

_RAKU_IMP_RX = re.compile(r"^\s*(?:use|need|import|unit\s+(?:module|class|role|grammar|package))\b")
_RAKU_CONT_RX = re.compile(r"^\s*(?:(?:my|our)\s+)?(class|role|grammar|module|package|enum)\s+([A-Za-z_][A-Za-z0-9_:-]*)")
_RAKU_FN_RX = re.compile(r"^\s*(?:(?:my|our|proto|multi|only)\s+)*(sub|method|submethod|token|rule|regex)\s+([A-Za-z_!][A-Za-z0-9_:-]*)")
_RAKU_CONST_RX = re.compile(r"^\s*(?:(?:my|our)\s+)?constant\s+([A-Za-z_$@%&][A-Za-z0-9_-]*)")


def _mask_raku_lines(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if ch in ('"', "'"):
                qch = ch
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == qch:
                        buf.append(" ")
                        i += 1
                        break
                    buf.append(" ")
                    i += 1
                continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def extract_raku_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Raku (`.raku`, `.rakumod`): use/unit, class/role/grammar/module containers, sub/method/token/rule/regex."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_raku_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, in_type: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if not prefix and _RAKU_IMP_RX.match(ms):
                st = _attach_leading_comments(lines, i, floor, ("#",))
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _RAKU_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _RAKU_CONT_RX.match(ms)
            if mc:
                kw, nm = mc.group(1), mc.group(2)
                st = _attach_leading_comments(lines, i, floor, ("#",))
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and kw in ("class", "role", "grammar", "module") and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.", in_type=True)
                    if len(events) > before:
                        head_end = events[before].start_line - 2
                        while head_end > open_idx and not lines[head_end].strip():
                            head_end -= 1
                        head_end = max(open_idx, head_end)
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(
                                before,
                                _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_idx + 1),
                            )
                    else:
                        events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _RAKU_FN_RX.match(ms)
            if mf:
                st = _attach_leading_comments(lines, i, floor, ("#",))
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "method" if (in_type or mf.group(1) in ("method", "submethod")) else "func"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{mf.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mco = _RAKU_CONST_RX.match(ms)
            if mco:
                st = _attach_leading_comments(lines, i, floor, ("#",))
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mco.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. COBOL (.cob, .cbl, .cpy)
# =============================================================================

_COB_DIV_RX = re.compile(r"^\s*(IDENTIFICATION|ENVIRONMENT|DATA|PROCEDURE)\s+DIVISION\b", re.I)
_COB_SEC_RX = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9-]*)\s+SECTION\s*\.", re.I)
_COB_PARA_RX = re.compile(r"^(?:\s{0,11})([A-Za-z][A-Za-z0-9-]*)\s*\.\s*$")
_COB_01_RX = re.compile(r"^\s*01\s+([A-Za-z][A-Za-z0-9-]*)")
_COB_SKIP_PARA = frozenset({"EXIT", "STOP", "GOBACK", "CONTINUE", "END-IF", "END-PERFORM", "END-EVALUATE", "NEXT"})


def _cobol_code(line: str) -> str:
    """Strip fixed-format sequence area (cols 1-6) if present and `*>` / col-7 `*` comments."""
    if len(line) >= 7 and line[6] in ("*", "/"):
        return ""
    body = line[6:] if len(line) >= 7 and (line[:6].isdigit() or line[:6].isspace()) else line
    if "*>" in body:
        body = body.split("*>", 1)[0]
    return body


def extract_cobol_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """COBOL (`.cob`, `.cbl`, `.cpy`): DIVISION headers, SECTIONs, 01-level records & PROCEDURE paragraphs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    in_proc = False
    in_data = False
    for i, raw in enumerate(lines):
        code = _cobol_code(raw)
        s = code.strip()
        if not s:
            continue
        md = _COB_DIV_RX.match(s)
        if md:
            div = md.group(1).upper()
            in_proc = div == "PROCEDURE"
            in_data = div == "DATA"
            anchors.append((i, "class", f"{div}_DIVISION"))
            continue
        ms = _COB_SEC_RX.match(s)
        if ms:
            anchors.append((i, "class", ms.group(1)))
            continue
        if in_data or not in_proc:
            m01 = _COB_01_RX.match(s)
            if m01:
                anchors.append((i, "const", m01.group(1)))
                continue
        if in_proc:
            mp = _COB_PARA_RX.match(code)
            if mp and mp.group(1).upper() not in _COB_SKIP_PARA:
                anchors.append((i, "func", mp.group(1)))

    floor = 0
    for idx_a, (li, k, nm) in enumerate(anchors):
        st = li
        while st > floor and not _cobol_code(lines[st - 1]).strip() and lines[st - 1].strip():
            st -= 1
        nxt = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else n
        end_i = max(li, nxt - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1

    return tuple(events)


# =============================================================================
# 4. Smalltalk (.st — Pharo / Squeak / GNU Smalltalk)
# =============================================================================

_ST_TONEL_CLS_RX = re.compile(r"^\s*Class\s*\{")
_ST_TONEL_METH_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)(?:\s+class)?\s*>>\s*([^\[\n]+?)\s*\[")
_ST_GNU_CLS_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+subclass:\s*#?([A-Za-z_][A-Za-z0-9_]*)")
_ST_CAT_RX = re.compile(r"^!([A-Za-z_][A-Za-z0-9_]*)(?:\s+class)?\s+methodsFor:")


def extract_smalltalk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Smalltalk (`.st`): Tonel `Class { ... }` & `Cls >> selector [ ... ]`, GNU Smalltalk `subclass:` & `!methodsFor:`."""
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

        # Tonel `Class { #name : #Foo, ... }`
        if _ST_TONEL_CLS_RX.match(s):
            st = i
            depth = 0
            end_i = i
            cls_name = f"Class_L{i + 1}"
            for j in range(i, n):
                m_nm = re.search(r"#name\s*:\s*#?([A-Za-z_][A-Za-z0-9_]*)", lines[j])
                if m_nm:
                    cls_name = m_nm.group(1)
                for ch in lines[j]:
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth = max(0, depth - 1)
                end_i = j
                if depth == 0:
                    break
            events.append(_mk(lines, path, st, end_i, "class", unique(cls_name, i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Tonel method `Foo >> bar: x [ ... ]`
        mtm = _ST_TONEL_METH_RX.match(s)
        if mtm:
            st = i
            while st > floor and lines[st - 1].strip().startswith(("{", '"')):
                st -= 1
            depth = 0
            end_i = i
            in_str = False
            for j in range(i, n):
                for ch in lines[j]:
                    if ch == "'":
                        in_str = not in_str
                        continue
                    if in_str:
                        continue
                    if ch == "[":
                        depth += 1
                    elif ch == "]":
                        depth = max(0, depth - 1)
                end_i = j
                if depth == 0:
                    break
            sel = re.sub(r"[^A-Za-z0-9_:]+", "_", mtm.group(2).strip()).strip("_") or f"msg_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "method", unique(f"{mtm.group(1)}.{sel}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # GNU Smalltalk `Object subclass: Foo [ ... ]`
        mgn = _ST_GNU_CLS_RX.match(s)
        if mgn:
            st = i
            end_i = i
            if "[" in s:
                depth = 0
                for j in range(i, n):
                    for ch in lines[j]:
                        if ch == "[":
                            depth += 1
                        elif ch == "]":
                            depth = max(0, depth - 1)
                    end_i = j
                    if depth == 0:
                        break
            else:
                for j in range(i, min(n, i + 20)):
                    end_i = j
                    if lines[j].rstrip().endswith(("!", ".")):
                        break
            events.append(_mk(lines, path, st, end_i, "class", unique(mgn.group(2), i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Squeak/Pharo chunk format `!Class methodsFor: 'cat'!`
        mcat = _ST_CAT_RX.match(s)
        if mcat:
            st = i
            end_i = i
            for j in range(i + 1, n):
                end_i = j
                if lines[j].strip() == "! !":
                    break
            events.append(_mk(lines, path, st, end_i, "method", unique(f"{mcat.group(1)}.methods", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 5. Forth (.fth, .4th)
# =============================================================================

_FORTH_IMP_RX = re.compile(r"^\s*(?:require|include|needs|fload|s\"\s+[^\"]+\"\s+included)\b", re.I)
_FORTH_COLON_RX = re.compile(r"^\s*:\s+(\S+)")
_FORTH_DATA_RX = re.compile(
    r"^\s*(?:(?:\S+\s+){0,2}(?:value|constant|2constant|buffer:|field|alias)\s+(\S+)"
    r"|(?:create|variable|2variable|defer|vocabulary|wordlist|field:|struct)\s+(\S+))",
    re.I,
)


def extract_forth_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Forth (`.fth`, `.4th`): `require`/`include`, `: word ... ;` colon definitions, `variable`/`constant`/`create`."""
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
        if not s or s.startswith("\\ ") or s == "\\":
            i += 1
            continue

        if _FORTH_IMP_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("\\", "("))
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    j += 1
                    continue
                if _FORTH_IMP_RX.match(js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mc = _FORTH_COLON_RX.match(lines[i])
        if mc:
            st = _attach_leading_comments(lines, i, floor, ("\\",))
            end_i = i
            for j in range(i, n):
                # Strip `\` line comment
                code = re.split(r"(?:^|\s)\\(?:\s|$)", lines[j], maxsplit=1)[0]
                end_i = j
                if re.search(r"(?:^|\s);(?:code)?(?:\s|$)", code, re.I):
                    break
            nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mc.group(1)).strip("_") or f"word_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _FORTH_DATA_RX.match(lines[i])
        if md:
            st = _attach_leading_comments(lines, i, floor, ("\\",))
            raw_nm = md.group(1) or md.group(2) or ""
            nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_nm).strip("_") or f"var_L{i + 1}"
            events.append(_mk(lines, path, st, i, "const", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = i + 1
            i = floor
            continue

        i += 1

    return tuple(events)
