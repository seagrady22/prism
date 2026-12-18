"""Skeleton extractors for Tier-20 universal OSS languages (stdlib only):
Dafny (`.dfy`), Koka (`.kk`), Bicep (`.bicep`), Dockerfile (`Dockerfile` / `.dockerfile`),
and Meson (`meson.build` / `.meson`).

Expands Prism v6.7 to 85 universal languages (100% Python stdlib, zero external deps).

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
    "extract_dafny_skeleton",
    "extract_koka_skeleton",
    "extract_bicep_skeleton",
    "extract_dockerfile_skeleton",
    "extract_meson_skeleton",
]


# =============================================================================
# 1. Dafny (.dfy — Formal Verification Language)
# =============================================================================

_DFY_ATTR = r"(?:\{:[A-Za-z0-9_]+[^}]*\}\s*)*"
_DFY_IMP_RX = re.compile(r"^\s*(?:include|import|export|opened\s+import)\b")
_DFY_CONT_RX = re.compile(
    r"^\s*(?:(?:abstract|ghost|static|opaque)\s+)*(module|class|trait|datatype|codatatype|newtype|iterator)\s+" + _DFY_ATTR + r"([A-Za-z_][A-Za-z0-9_']*)"
)
_DFY_FN_RX = re.compile(
    r"^\s*(?:(?:ghost|static|opaque|twostate|least|greatest)\s+)*"
    r"(method|function\s+method|predicate\s+method|function|predicate|lemma|constructor|colemma)\s+"
    + _DFY_ATTR
    + r"(?:by\s+method\s+)?([A-Za-z_][A-Za-z0-9_']*)"
)
_DFY_CONST_RX = re.compile(r"^\s*(?:(?:ghost|static|opaque)\s+)*(?:const|type)\s+" + _DFY_ATTR + r"([A-Za-z_][A-Za-z0-9_']*)")


def _find_dafny_decl_end(masked: Sequence[str], start_i: int, end_lim: int) -> tuple[int, int, bool]:
    """Dafny methods/lemmas have `requires`/`ensures`/`decreases` clauses before `{ ... }`."""
    pdepth = 0
    for j in range(start_i, min(end_lim, start_i + 100)):
        # Ignore Dafny `{:attr}` braces on the declaration header line
        scan_ln = re.sub(r"\{:[^{}]*\}", "  ", masked[j])
        for ch in scan_ln:
            if ch in "([":
                pdepth += 1
            elif ch in ")]":
                pdepth = max(0, pdepth - 1)
            elif ch == "{" and pdepth == 0:
                open_i, close_i = _find_matching_brace(masked, j, end_lim)
                return open_i, close_i, True
        if j > start_i and pdepth == 0 and (
            _DFY_FN_RX.match(masked[j])
            or _DFY_CONT_RX.match(masked[j])
            or _DFY_CONST_RX.match(masked[j])
            or masked[j].strip() == "}"
        ):
            return -1, j - 1, False
        if ";" in scan_ln and j == start_i and pdepth == 0:
            return -1, j, False
    return -1, start_i, False


def extract_dafny_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Dafny (`.dfy`): include/import, module/class/trait/datatype containers, method/function/predicate/lemma."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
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

            if _DFY_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _DFY_IMP_RX.match(jm):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _DFY_CONT_RX.match(ms)
            if mc:
                kw, nm = mc.group(1), mc.group(2)
                st = _attach_c_doc_ml(lines, i, floor)
                if kw in ("datatype", "codatatype"):
                    open_idx, has_b = -1, False
                    end_idx = i
                    pdepth = 0
                    for ch in re.sub(r"\{:[^{}]*\}", "  ", masked[i]):
                        if ch in "([":
                            pdepth += 1
                        elif ch in ")]":
                            pdepth = max(0, pdepth - 1)
                    for t in range(i + 1, end_lim):
                        tm = masked[t].strip()
                        if not tm:
                            if pdepth > 0:
                                continue
                            break
                        if pdepth > 0 or tm.startswith("|") or (t == i + 1 and masked[i].rstrip().endswith("=")):
                            end_idx = t
                            for ch in re.sub(r"\{:[^{}]*\}", "  ", masked[t]):
                                if ch in "([":
                                    pdepth += 1
                                elif ch in ")]":
                                    pdepth = max(0, pdepth - 1)
                            continue
                        break
                else:
                    open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and kw in ("module", "class", "trait") and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.", in_type=(kw in ("class", "trait")))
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

            mf = _DFY_FN_RX.match(ms)
            if mf:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_dafny_decl_end(masked, i, end_lim)
                kind = "method" if in_type else "func"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{mf.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mco = _DFY_CONST_RX.match(ms)
            if mco:
                st = _attach_c_doc_ml(lines, i, floor)
                # Dafny `type` / `const` declarations rarely end with `;` — stop at balanced expr or next decl
                pdepth = 0
                end_idx = i
                for t in range(i, min(end_lim, i + 40)):
                    scan_t = re.sub(r"\{:[^{}]*\}", "  ", masked[t])
                    if t > i and pdepth == 0 and (
                        not scan_t.strip()
                        or _DFY_FN_RX.match(masked[t])
                        or _DFY_CONT_RX.match(masked[t])
                        or _DFY_CONST_RX.match(masked[t])
                        or scan_t.strip() == "}"
                    ):
                        break
                    for ch in scan_t:
                        if ch in "([{":
                            pdepth += 1
                        elif ch in ")]}":
                            pdepth = max(0, pdepth - 1)
                    end_idx = t
                    if pdepth == 0 and t == i and not scan_t.rstrip().endswith(("=", "|", "witness")):
                        break
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mco.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 2. Koka (.kk — Algebraic Effects + Perceus)
# =============================================================================

_KK_IMP_RX = re.compile(r"^(?:(?:pub|private)\s+)?(?:module|import|extern\s+import)\b")
_KK_TYPE_RX = re.compile(
    r"^(?:(?:pub|private|abstract|value|reference|co|rec|open|scoped|named|linear)\s+)*"
    r"(?:type|struct|effect|alias)\s+([a-zA-Z_][a-zA-Z0-9_-]*)"
)
_KK_FN_RX = re.compile(
    r"^(?:(?:pub|private|inline|noinline|fip|fbip|extern)\s+)*"
    r"(?:fun|ctl|val|var)\s+([a-zA-Z_][a-zA-Z0-9_/'-]*|\([^)]+\))"
)


def extract_koka_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Koka (`.kk`): module/import, type/struct/effect/alias, col-0 fun/ctl/val/extern declarations."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    for i in range(n):
        raw = masked[i]
        if not raw or raw[0].isspace():
            continue
        s = raw.strip()
        if _KK_IMP_RX.match(s):
            anchors.append((i, "imports", "imports"))
            continue
        mt = _KK_TYPE_RX.match(s)
        if mt:
            anchors.append((i, "class", mt.group(1)))
            continue
        mf = _KK_FN_RX.match(s)
        if mf:
            nm = re.sub(r"[^A-Za-z0-9_-]+", "_", mf.group(1)).strip("_") or f"op_L{i + 1}"
            kind = "const" if re.search(r"\b(?:val|var)\b", s.split(mf.group(1), 1)[0]) else "func"
            anchors.append((i, kind, nm))

    floor = 0
    idx_a = 0
    while idx_a < len(anchors):
        li, k, nm = anchors[idx_a]
        if k == "imports":
            st = _attach_c_doc_ml(lines, li, floor)
            j = idx_a
            while j + 1 < len(anchors) and anchors[j + 1][1] == "imports":
                j += 1
            nxt = anchors[j + 1][0] if j + 1 < len(anchors) else n
            nxt_doc = _attach_c_doc_ml(lines, nxt, anchors[j][0] + 1) if nxt < n else n
            end_i = max(anchors[j][0], nxt_doc - 1)
            while end_i > anchors[j][0] and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = end_i + 1
            idx_a = j + 1
            continue

        st = _attach_c_doc_ml(lines, li, floor)
        nxt = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else n
        nxt_doc = _attach_c_doc_ml(lines, nxt, li + 1) if nxt < n else n
        end_i = max(li, nxt_doc - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1
        idx_a += 1

    return tuple(events)


# =============================================================================
# 3. Bicep (.bicep — Azure IaC)
# =============================================================================

_BICEP_IMP_RX = re.compile(r"^\s*(?:targetScope|import|using|metadata|extension)\b")
_BICEP_DECL_RX = re.compile(r"^\s*(param|var|resource|module|output|type|func)\s+([A-Za-z_][A-Za-z0-9_]*)")


def _attach_bicep_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = _attach_c_doc_ml(lines, idx, floor)
    while st > floor:
        prev = lines[st - 1].strip()
        if prev.startswith("@"):
            st -= 1
            st = _attach_c_doc_ml(lines, st, floor)
            continue
        break
    return st


def extract_bicep_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Bicep (`.bicep`): targetScope/import, param/var/resource/module/output/type/func with `@decorators`."""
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
            i += 1
            continue

        if _BICEP_IMP_RX.match(ms):
            st = _attach_bicep_doc(lines, i, floor)
            end_i = i
            depth = 0
            for t in range(i, n):
                for ch in masked[t]:
                    if ch in "{[(":
                        depth += 1
                    elif ch in "}])":
                        depth = max(0, depth - 1)
                end_i = t
                if depth == 0:
                    break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _BICEP_DECL_RX.match(ms)
        if md:
            kw, nm = md.group(1), md.group(2)
            st = _attach_bicep_doc(lines, i, floor)
            depth = 0
            end_i = i
            for t in range(i, n):
                for ch in masked[t]:
                    if ch in "{[(":
                        depth += 1
                    elif ch in "}])":
                        depth = max(0, depth - 1)
                end_i = t
                if depth == 0:
                    break
            kind = "func" if kw == "func" else ("class" if kw in ("resource", "module", "type") else "const")
            events.append(_mk(lines, path, st, end_i, kind, unique(f"{kw}.{nm}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4. Dockerfile (Dockerfile / .dockerfile)
# =============================================================================

_DF_INST_RX = re.compile(
    r"^\s*(FROM|ARG|ENV|RUN|COPY|ADD|WORKDIR|EXPOSE|VOLUME|USER|LABEL|ENTRYPOINT|CMD|HEALTHCHECK|SHELL|STOPSIGNAL|ONBUILD)\b",
    re.I,
)
_DF_FROM_AS_RX = re.compile(r"\bAS\s+([A-Za-z0-9_.-]+)", re.I)


def extract_dockerfile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Dockerfile (`Dockerfile`, `.dockerfile`): multi-stage `FROM` headers + grouped `RUN`/`COPY`/`ENV` steps."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0
    stage = ""

    def _inst_end(start_idx: int) -> int:
        j = start_idx
        while j < n:
            if lines[j].rstrip().endswith("\\"):
                j += 1
                # Dockerfiles permit `#` comment lines and blank lines inside backslash-continued RUN instructions
                while j < n and (not lines[j].strip() or lines[j].lstrip().startswith("#")):
                    j += 1
                continue
            break
        return min(j, n - 1)

    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        m = _DF_INST_RX.match(lines[i])
        if not m:
            i += 1
            continue
        inst = m.group(1).upper()
        st = _attach_leading_comments(lines, i, floor, ("#",))
        end_i = _inst_end(i)

        if inst == "FROM":
            ma = _DF_FROM_AS_RX.search(lines[i])
            stage = ma.group(1) if ma else f"stage_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "class", unique(f"stage.{stage}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if inst in ("ARG", "ENV", "LABEL"):
            j = end_i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    j += 1
                    continue
                mj = _DF_INST_RX.match(lines[j])
                if mj and mj.group(1).upper() in ("ARG", "ENV", "LABEL"):
                    end_i = _inst_end(j)
                    j = end_i + 1
                    continue
                break
            pref = f"{stage}." if stage else ""
            events.append(_mk(lines, path, st, end_i, "const", unique(f"{pref}{inst.lower()}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        pref = f"{stage}." if stage else ""
        kind = "func" if inst in ("RUN", "ENTRYPOINT", "CMD", "HEALTHCHECK") else "const"
        events.append(_mk(lines, path, st, end_i, kind, unique(f"{pref}{inst.lower()}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 5. Meson (meson.build / .meson)
# =============================================================================

_MESON_ASSIGN_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?:\+)?=\s*(.*)")
_MESON_CALL_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_MESON_TARGET_FNS = frozenset({
    "project", "executable", "library", "static_library", "shared_library",
    "shared_module", "both_libraries", "custom_target", "declare_dependency", "dependency",
})


def _mask_meson_lines(lines: Sequence[str]) -> list[str]:
    """Blank `#` comments, `'''...'''` multi-line strings, and `'...'` strings in Meson."""
    out: list[str] = []
    in_triple = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_triple:
                q = line.find("'''", i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 3 - i))
                    i = q + 3
                    in_triple = False
                continue
            ch = line[i]
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if line.startswith("'''", i):
                in_triple = True
                buf.append("   ")
                i += 3
                continue
            if ch == "'":
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == "'":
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


def extract_meson_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Meson (`meson.build`, `.meson`): `project()`, build targets, `subdir()`, `if..endif`, top-level assignments."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_meson_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _expr_end(start_idx: int) -> int:
        depth = 0
        for t in range(start_idx, n):
            for ch in masked[t]:
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth = max(0, depth - 1)
            if depth == 0:
                return t
        return n - 1

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#") or ln[0].isspace():
            i += 1
            continue

        if s.startswith(("if ", "if(", "foreach ")):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            kw = "if" if s.startswith("if") else "foreach"
            end_kw = "endif" if kw == "if" else "endforeach"
            depth = 1
            end_i = i
            for j in range(i + 1, n):
                js = lines[j].strip()
                if js.startswith((f"{kw} ", f"{kw}(")):
                    depth += 1
                elif js == end_kw or js.startswith(f"{end_kw} ") or js.startswith(f"{end_kw}#"):
                    depth -= 1
                    end_i = j
                    if depth == 0:
                        break
            events.append(_mk(lines, path, st, end_i, "func", unique(f"{kw}_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        ma = _MESON_ASSIGN_RX.match(s)
        if ma:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _expr_end(i)
            rhs_fn = _MESON_CALL_RX.match(ma.group(2).strip())
            kind = "class" if (rhs_fn and rhs_fn.group(1) in _MESON_TARGET_FNS) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(ma.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mc = _MESON_CALL_RX.match(s)
        if mc:
            fn = mc.group(1)
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _expr_end(i)
            kind = "imports" if fn in ("project", "subdir") else ("class" if fn in _MESON_TARGET_FNS else "func")
            events.append(_mk(lines, path, st, end_i, kind, unique(fn, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)
