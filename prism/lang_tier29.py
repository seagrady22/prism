"""Skeleton extractors for Tier-29 universal OSS languages (stdlib only):
Uiua (`.ua`), J Array Language (`.ijs`), Pike (`.pike`, `.pmod`),
Eiffel (`.e`), and Io (`.io`).

Expands Prism v7.6 to 131 universal languages (100% Python stdlib, zero external deps).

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
    "extract_uiua_skeleton",
    "extract_j_skeleton",
    "extract_pike_skeleton",
    "extract_eiffel_skeleton",
    "extract_io_skeleton",
]


# =============================================================================
# 1. Uiua (.ua — Stack-Based Tacit Array Language)
# =============================================================================

_UA_IMP_RX = re.compile(r"^\s*[^#\n]*~\s*\"")
_UA_MOD_OPEN_RX = re.compile(r"^\s*┌─╴\s*([A-Za-z_][A-Za-z0-9_]*)?")
_UA_MOD_CLOSE_RX = re.compile(r"^\s*└─╴")
_UA_DEF_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_!]*)\s*(←|↚)")


def extract_uiua_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Uiua (`.ua`): `~ "..."` imports, `┌─╴Mod ... └─╴` modules, and `Name ← ...` tacit bindings."""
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
        if not s or s.startswith("#"):
            i += 1
            continue

        if _UA_IMP_RX.match(lines[i]):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("#"):
                    j += 1; continue
                if _UA_IMP_RX.match(lines[j]):
                    end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mm = _UA_MOD_OPEN_RX.match(lines[i])
        if mm:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            depth = 1
            end_i = i
            for j in range(i + 1, n):
                if _UA_MOD_OPEN_RX.match(lines[j]):
                    depth += 1
                elif _UA_MOD_CLOSE_RX.match(lines[j]):
                    depth -= 1
                    if depth <= 0:
                        end_i = j
                        break
                end_i = j
            nm = mm.group(1) or f"mod_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "class", unique(nm, i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _UA_DEF_RX.match(lines[i])
        if md:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = i
            j = i + 1
            while j < n and lines[j].startswith((" ", "\t")) and lines[j].strip() and not _UA_DEF_RX.match(lines[j]):
                end_i = j
                j += 1
            nm = md.group(1).replace("!", "_bang")
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Fallback top-level Uiua test/expression block
        st = _attach_leading_comments(lines, i, floor, ("#",))
        end_i = i
        j = i + 1
        while j < n:
            js = lines[j].strip()
            if not js:
                break
            if js.startswith("#") or _UA_IMP_RX.match(lines[j]) or _UA_MOD_OPEN_RX.match(lines[j]) or _UA_DEF_RX.match(lines[j]):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, st, end_i, "block", unique(f"expr_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor
        continue

    return tuple(events)


# =============================================================================
# 2. J Array Language (.ijs)
# =============================================================================

_J_IMP_RX = re.compile(r"^\s*(?:load|require|coclass|cocurrent|coinsert)\b")
_J_DEF_RX = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*(=[:.])\s*(.*)")
_J_EXPL_RX = re.compile(r"\b(?:(?:0|1|2|3|4|13)\s*:\s*0|(?:noun|adverb|conjunction|verb|monad|dyad)\s+define)\b")
_J_NOTE_RX = re.compile(r"^\s*Note\b")


def _strip_j_comment(line: str) -> str:
    """Strip J `NB.` comments outside single-quoted `'...'` strings."""
    in_sq = False
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if in_sq:
            if ch == "'":
                if i + 1 < n and line[i + 1] == "'":
                    i += 2; continue
                in_sq = False
            i += 1
            continue
        if ch == "'":
            in_sq = True; i += 1; continue
        if line.startswith("NB.", i) and (i == 0 or not line[i - 1].isalnum()):
            return line[:i]
        i += 1
    return line


def extract_j_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """J Array Language (`.ijs`): `load`/`require`/`coclass`, explicit `3 : 0 ... )`, `{{ ... }}`, and tacit `=:` defs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _attach_j_doc(idx: int, fl: int) -> int:
        st = idx
        while st > fl:
            prev = lines[st - 1].strip()
            if prev.startswith("NB."):
                st -= 1
                continue
            break
        return st

    def _find_j_paren_end(start_i: int) -> int:
        for j in range(start_i + 1, n):
            if lines[j].strip() == ")":
                return j
        return n - 1

    def _find_j_dd_end(start_i: int) -> int:
        depth = 0
        for j in range(start_i, n):
            code = _strip_j_comment(lines[j])
            k, m = 0, len(code)
            while k < m:
                if code.startswith("{{", k):
                    depth += 1; k += 2
                elif code.startswith("}}", k):
                    depth -= 1; k += 2
                    if depth <= 0:
                        return j
                else:
                    k += 1
        return n - 1

    while i < n:
        code = _strip_j_comment(lines[i]).strip()
        if not code:
            i += 1
            continue

        if _J_NOTE_RX.match(code):
            st = _attach_j_doc(i, floor)
            end_i = _find_j_paren_end(i) if code.endswith(("0", "''", "Note")) or "'" not in code else i
            events.append(_mk(lines, path, st, end_i, "doc", unique(f"note_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _J_IMP_RX.match(code):
            st = _attach_j_doc(i, floor)
            end_i = i
            j = i + 1
            while j < n:
                jc = _strip_j_comment(lines[j]).strip()
                if not jc:
                    j += 1; continue
                if _J_IMP_RX.match(jc):
                    end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _J_DEF_RX.match(code)
        if md:
            nm, rhs = md.group(1), md.group(3)
            st = _attach_j_doc(i, floor)
            if _J_EXPL_RX.search(rhs):
                end_i = _find_j_paren_end(i)
                kind = "doc" if rhs.startswith(("0 :", "noun ")) else "func"
            elif "{{" in rhs:
                end_i = _find_j_dd_end(i)
                kind = "func"
            else:
                end_i = i
                kind = "const" if re.match(r"^(?:['0-9_]|a\.|i\.)", rhs) else "func"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Fallback top-level J command/script run
        st = _attach_j_doc(i, floor)
        end_i = i
        j = i + 1
        while j < n:
            jc = _strip_j_comment(lines[j]).strip()
            if not jc:
                break
            if _J_IMP_RX.match(jc) or _J_DEF_RX.match(jc) or _J_NOTE_RX.match(jc):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, st, end_i, "block", unique(f"stmt_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor
        continue

    return tuple(events)


# =============================================================================
# 3. Pike (.pike, .pmod — C-Like Dynamic Systems Language)
# =============================================================================

_PIKE_IMP_RX = re.compile(r"^\s*(?:#\s*include\b|import\b|inherit\b)")
_PIKE_DEF_RX = re.compile(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)")
_PIKE_CLS_RX = re.compile(r"^\s*(?:(?:public|private|protected|local|final|optional|variant)\s+)*class\s+([A-Za-z_][A-Za-z0-9_]*)")
_PIKE_ENUM_RX = re.compile(r"^\s*(?:(?:public|private|protected|local)\s+)*enum\s+([A-Za-z_][A-Za-z0-9_]*)?")
_PIKE_FN_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|local|static|final|inline|variant|optional|extern|nomask)\s+)*"
    r"[A-Za-z_][A-Za-z0-9_.<>|()*\s]*?\b([A-Za-z_`][A-Za-z0-9_`+\-*/%<>=!~&|^]*)\s*\("
)
_PIKE_CONST_RX = re.compile(r"^\s*(?:(?:public|private|protected|local|static|final)\s+)*(?:constant|typedef)\s+([A-Za-z_][A-Za-z0-9_]*)")
_PIKE_SKIP_FN = frozenset({"if", "for", "foreach", "while", "switch", "catch", "gauge", "return", "sizeof", "sscanf"})


def extract_pike_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Pike (`.pike`, `.pmod`): `#include`/`import`/`inherit`, `class`/`enum` containers, typed functions & methods."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, in_cls: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if _PIKE_IMP_RX.match(lines[i]) and not in_cls:
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    if not masked[j].strip():
                        j += 1; continue
                    if _PIKE_IMP_RX.match(lines[j]):
                        end_i = j; j += 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            md = _PIKE_DEF_RX.match(lines[i])
            if md:
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                while end_i + 1 < end_lim and lines[end_i].rstrip().endswith("\\"):
                    end_i += 1
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}{md.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            if lines[i].lstrip().startswith("#"):
                i += 1
                continue

            mc = _PIKE_CLS_RX.match(ms)
            if mc:
                nm = mc.group(1)
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.", in_cls=True)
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

            me = _PIKE_ENUM_RX.match(ms)
            if me:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                nm = me.group(1) or f"enum_L{i + 1}"
                events.append(_mk(lines, path, st, end_idx, "class", unique(f"{prefix}{nm}", i + 1), band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mco = _PIKE_CONST_RX.match(ms)
            if mco:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "block" if (end_idx - st >= 30) else "const"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{mco.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _PIKE_FN_RX.match(ms)
            if mf and mf.group(1) not in _PIKE_SKIP_FN and "=" not in ms.split("(", 1)[0]:
                _, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                if has_b:
                    st = _attach_c_doc_ml(lines, i, floor)
                    nm = re.sub(r"[^A-Za-z0-9_]+", "_", mf.group(1)).strip("_") or f"fn_L{i + 1}"
                    events.append(_mk(lines, path, st, end_idx, "method" if in_cls else "func", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_idx + 1
                    i = floor
                    continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 4. Eiffel (.e — Design-by-Contract Object-Oriented Language)
# =============================================================================

_EIF_CLS_RX = re.compile(r"^\s*(?:(?:deferred|expanded|frozen|separate|once)\s+)*class(?:\s+([A-Z][A-Z0-9_]*))?\b", re.I)
_EIF_FEAT_RX = re.compile(r"^\s*feature\b(?:\s*\{([^}]*)\})?(?:\s*--\s*(.*))?", re.I)
_EIF_SEC_RX = re.compile(r"^\s*(?:note|indexing|inherit|insert|create|creation|convert|invariant)\b", re.I)
_EIF_ROUTINE_RX = re.compile(r"^[ \t]{1,2}([a-z_][a-z0-9_]*)(?:\s+alias\s+\"[^\"]*\")?\s*(?:\(|:|is\b|do\b|once\b|deferred\b|external\b|attribute\b|=|$)")
_EIF_KW_SKIP = frozenset({
    "do", "once", "deferred", "external", "attribute", "require", "ensure", "local", "rescue",
    "end", "if", "then", "else", "elseif", "inspect", "when", "from", "until", "loop", "across",
    "check", "debug", "variant", "invariant", "rename", "redefine", "undefine", "select", "export",
    "feature", "inherit", "create", "note", "indexing", "class", "obsolete", "assign", "alias", "all",
})


def extract_eiffel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Eiffel (`.e`): `class NAME`, `inherit`/`create`/`invariant`, and `feature` routines with Design-by-Contract spans."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    # Locate class declaration & major section boundaries (supports multi-line `class\n\tNAME`)
    cls_idx = next((i for i, l in enumerate(lines) if not l.lstrip().startswith("--") and not l.startswith((" ", "\t")) and _EIF_CLS_RX.match(l)), None)
    if cls_idx is None:
        cls_idx = next((i for i, l in enumerate(lines) if not l.lstrip().startswith("--") and _EIF_CLS_RX.match(l)), None)
    if cls_idx is None:
        return ()

    m_cls = _EIF_CLS_RX.match(lines[cls_idx])
    cls_name = m_cls.group(1) if m_cls and m_cls.group(1) else ""
    if not cls_name:
        for k in range(cls_idx + 1, min(n, cls_idx + 5)):
            m_nm = re.match(r"^\s*([A-Z][A-Z0-9_]*)\b", lines[k])
            if m_nm:
                cls_name = m_nm.group(1)
                break
        if not cls_name:
            cls_name = f"CLASS_L{cls_idx + 1}"
    # Locate closing `end` at column 0
    cls_end = next((i for i in range(n - 1, cls_idx, -1) if lines[i].strip().lower() == "end" and not lines[i][0].isspace()), n - 1)

    # Collect top-level class sections (`inherit`, `create`, `feature`, `invariant`) and individual routines inside `feature`
    # Determine indentation of feature declarations (usually 1 tab or 1-4 spaces)
    sections: list[tuple[int, str]] = []
    for i in range(cls_idx + 1, cls_end):
        ln = lines[i]
        if not ln.strip() or ln.lstrip().startswith("--"):
            continue
        if not ln[0].isspace():
            if _EIF_FEAT_RX.match(ln):
                sections.append((i, "feature"))
            elif _EIF_SEC_RX.match(ln):
                sections.append((i, ln.strip().split()[0].lower()))

    # Emit header (including leading `note`/`indexing` & comments) up to first section
    first_sec = sections[0][0] if sections else cls_end
    hdr_end = first_sec - 1
    while hdr_end > cls_idx and not lines[hdr_end].strip():
        hdr_end -= 1
    events.append(_mk(lines, path, 0, max(cls_idx, hdr_end), "class", unique(cls_name, cls_idx + 1), band or "TYPES", _sig_from_line(lines[cls_idx]), container_end_line=cls_end + 1))

    for s_idx, (sec_i, sec_kw) in enumerate(sections):
        sec_end = (sections[s_idx + 1][0] - 1) if s_idx + 1 < len(sections) else (cls_end - 1)
        while sec_end > sec_i and not lines[sec_end].strip():
            sec_end -= 1
        if sec_kw != "feature":
            kind = "imports" if sec_kw in ("inherit", "insert") else "block"
            events.append(_mk(lines, path, sec_i, max(sec_i, sec_end), kind, unique(f"{cls_name}.{sec_kw}", sec_i + 1), b, _sig_from_line(lines[sec_i])))
            continue

        # Inside a `feature` clause, find routines at the minimal non-zero indent
        feat_indents = [
            len(lines[k]) - len(lines[k].lstrip(" \t"))
            for k in range(sec_i + 1, sec_end + 1)
            if lines[k].strip() and not lines[k].lstrip().startswith("--") and lines[k][0].isspace()
        ]
        min_ind = min(feat_indents) if feat_indents else 1
        routine_starts: list[tuple[int, str]] = []
        for k in range(sec_i + 1, sec_end + 1):
            ln = lines[k]
            if not ln.strip() or ln.lstrip().startswith("--"):
                continue
            ind = len(ln) - len(ln.lstrip(" \t"))
            if ind != min_ind:
                continue
            m = re.match(r"^\s*([a-z_][a-z0-9_]*)\b", ln)
            if m and m.group(1).lower() not in _EIF_KW_SKIP:
                routine_starts.append((k, m.group(1)))

        if not routine_starts:
            events.append(_mk(lines, path, sec_i, max(sec_i, sec_end), "block", unique(f"{cls_name}.feature_L{sec_i + 1}", sec_i + 1), b, _sig_from_line(lines[sec_i])))
            continue

        r_floor = sec_i
        for r_idx, (ri, rname) in enumerate(routine_starts):
            st = _attach_leading_comments(lines, ri, r_floor, ("--",))
            if r_idx == 0:
                st = sec_i  # fold `feature` header cleanly into first routine so zero gap
            r_end = (routine_starts[r_idx + 1][0] - 1) if r_idx + 1 < len(routine_starts) else sec_end
            # Pull back before comments belonging to the next routine
            if r_idx + 1 < len(routine_starts):
                nxt_st = _attach_leading_comments(lines, routine_starts[r_idx + 1][0], ri + 1, ("--",))
                r_end = nxt_st - 1
            while r_end > ri and not lines[r_end].strip():
                r_end -= 1
            events.append(_mk(lines, path, st, max(ri, r_end), "method", unique(f"{cls_name}.{rname}", ri + 1), b, _sig_from_line(lines[ri])))
            r_floor = max(ri, r_end) + 1

    return tuple(events)


# =============================================================================
# 5. Io (.io — Prototype-Based Actor Concurrency Language)
# =============================================================================

_IO_ASSIGN_RX = re.compile(r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:::=|:=|=)\s*(.*)")
_IO_DO_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+do\s*\(")
_IO_SETSLOT_RX = re.compile(r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s+)?setSlot\s*\(")


def _mask_io_lines(lines: Sequence[str]) -> list[str]:
    """Mask Io `//`, `#`, `/* ... */` comments and `"..."` / `\"\"\"...\"\"\"` strings."""
    out: list[str] = []
    in_blk = False
    in_tq = False
    in_dq = False
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            if in_blk:
                if line.startswith("*/", i):
                    in_blk = False; buf.append("  "); i += 2
                else:
                    buf.append(" "); i += 1
                continue
            if in_tq:
                if line.startswith('"""', i):
                    in_tq = False; buf.append("   "); i += 3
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
            if line.startswith("//", i) or line[i] == "#":
                buf.append(" " * (n - i)); break
            if line.startswith("/*", i):
                in_blk = True; buf.append("  "); i += 2; continue
            if line.startswith('"""', i):
                in_tq = True; buf.append("   "); i += 3; continue
            if line[i] == '"':
                in_dq = True; buf.append(" "); i += 1; continue
            buf.append(line[i]); i += 1
        out.append("".join(buf))
    return out


def _find_io_paren_end(masked: Sequence[str], start_i: int, end_lim: int) -> tuple[int, int]:
    depth = 0
    open_i = -1
    for j in range(start_i, end_lim):
        for ch in masked[j]:
            if ch == "(":
                if open_i < 0:
                    open_i = j
                depth += 1
            elif ch == ")" and depth > 0:
                depth -= 1
                if depth == 0 and open_i >= 0:
                    return open_i, j
    return open_i, start_i


def extract_io_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Io (`.io`): `Proto := Base clone do(...)` containers with nested `method(...)` slots and top-level bindings."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_io_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_io_doc(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        return _attach_leading_comments(lines, st, fl, ("#", "//"))

    def _walk(start_i: int, end_lim: int, prefix: str, in_proto: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            mdo = _IO_DO_RX.match(ms)
            if mdo and not in_proto:
                nm = mdo.group(1)
                st = _attach_io_doc(i, floor)
                open_i, end_i = _find_io_paren_end(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if open_i >= 0 and end_i > open_i + 1:
                    before = len(events)
                    _walk(open_i + 1, end_i, f"{sym}.", in_proto=True)
                    if len(events) > before:
                        head_end = max(open_i, events[before].start_line - 2)
                        while head_end > open_i and not lines[head_end].strip():
                            head_end -= 1
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_i + 1))
                    else:
                        events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mss = _IO_SETSLOT_RX.match(ms)
            if mss:
                st = _attach_io_doc(i, floor)
                _, end_i = _find_io_paren_end(masked, i, end_lim)
                m_sn = re.search(r"""setSlot\s*\(\s*["']([^"']+)["']""", lines[i])
                owner = f"{mss.group(1)}." if mss.group(1) else ""
                nm = m_sn.group(1) if m_sn else f"slot_L{i + 1}"
                clean_nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{owner}{nm}").strip("_") or f"slot_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "method" if in_proto else "func", unique(f"{prefix}{clean_nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            ma = _IO_ASSIGN_RX.match(ms)
            if ma:
                owner, slot_nm, rhs = ma.group(1), ma.group(2), ma.group(3)
                nm = f"{owner}.{slot_nm}" if owner else slot_nm
                st = _attach_io_doc(i, floor)
                if re.search(r"\bclone\s+do\s*\(", rhs) or re.match(r"^do\s*\(", rhs):
                    open_i, end_i = _find_io_paren_end(masked, i, end_lim)
                    sym = unique(f"{prefix}{nm}", i + 1)
                    if open_i >= 0 and end_i > open_i + 1:
                        before = len(events)
                        _walk(open_i + 1, end_i, f"{sym}.", in_proto=True)
                        if len(events) > before:
                            head_end = max(open_i, events[before].start_line - 2)
                            while head_end > open_i and not lines[head_end].strip():
                                head_end -= 1
                            if head_end >= st and head_end < events[before].start_line - 1:
                                events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_i + 1))
                        else:
                            events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                    else:
                        events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                    floor = end_i + 1
                    i = floor
                    continue
                if re.match(r"^(?:method|block)\s*\(", rhs):
                    _, end_i = _find_io_paren_end(masked, i, end_lim)
                    events.append(_mk(lines, path, st, end_i, "method" if in_proto else "func", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_i + 1
                    i = floor
                    continue
                end_i = _find_io_paren_end(masked, i, end_lim)[1] if "(" in rhs else i
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)
