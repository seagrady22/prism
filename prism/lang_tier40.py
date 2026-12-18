"""Skeleton extractors for Tier-40 universal OSS languages (stdlib only):
ERB (`.erb`), RPM Spec (`.spec`), KDL (`.kdl`), Why3 (`.mlw`), and Mermaid (`.mmd`).

Expands Prism v8.7 to 186 universal languages (100% Python stdlib, zero external deps).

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

from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_open_brace_or_semi
from prism.lang_tier13 import _attach_c_doc_ml
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_erb_skeleton",
    "extract_rpmspec_skeleton",
    "extract_kdl_skeleton",
    "extract_why3_skeleton",
    "extract_mermaid_skeleton",
]


# =============================================================================
# 1. ERB (.erb — Embedded Ruby Templates: Rails, Chef, Puppet, Homebrew)
# =============================================================================

_ERB_RENDER_RX = re.compile(r"^\s*<%[-=]?\s*(?:render|content_for|yield|require)\b")
_ERB_OPEN_RX = re.compile(r"<%[-=]?\s*(?:if|unless|case|for|while|until|begin|def)\b|<%[-=]?\s*[^%]*\bdo\s*(?:\|[^|]*\|)?\s*-?%>")
_ERB_CLOSE_RX = re.compile(r"<%[-=]?\s*end\b")
_ERB_CMT_RX = re.compile(r"^\s*(?:<%#|<!--)")


def extract_erb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ERB (`.erb`): `render`/`content_for` partials, `<% if/do ... end %>` Ruby blocks, markup chunks."""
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

        if _ERB_RENDER_RX.match(s) and not re.search(r"\bdo\s*(?:\|[^|]*\|)?\s*-?%>", s):
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    j += 1
                    continue
                if _ERB_RENDER_RX.match(js) and not re.search(r"\bdo\s*(?:\|[^|]*\|)?\s*-?%>", js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, i, end_i, "imports", unique("renders", i + 1), b, _sig_from_line(lines[i])))
            i = end_i + 1
            continue

        if _ERB_OPEN_RX.search(s):
            depth = len(_ERB_OPEN_RX.findall(s)) - len(_ERB_CLOSE_RX.findall(s))
            end_i = i
            k = i + 1
            while k < n and depth > 0:
                ks = lines[k]
                depth += len(_ERB_OPEN_RX.findall(ks)) - len(_ERB_CLOSE_RX.findall(ks))
                end_i = k
                k += 1
            m_kw = re.search(r"<%[-=]?\s*([A-Za-z_][A-Za-z0-9_]*)", s)
            nm = m_kw.group(1) if m_kw else "erb_block"
            events.append(_mk(lines, path, i, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            i = end_i + 1
            continue

        end_i = i
        j = i + 1
        while j < n and (j - i) < 60:
            js = lines[j].strip()
            if not js:
                j += 1
                continue
            if _ERB_RENDER_RX.match(js) or _ERB_OPEN_RX.search(js):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, i, end_i, "block", unique("template", i + 1), b, _sig_from_line(lines[i])))
        i = end_i + 1

    return tuple(events)


# =============================================================================
# 2. RPM Spec (.spec — Fedora / RHEL / SUSE Package Recipes)
# =============================================================================

_SPEC_SEC_RX = re.compile(
    r"^\s*%(description|package|prep|generate_buildrequires|conf|build|install|check|clean|files|changelog|"
    r"pre|post|preun|postun|pretrans|posttrans|triggerin|triggerun|triggerpostun|filetriggerin|filetriggerun|verifyscript)\b(.*)$"
)
_SPEC_MACRO_RX = re.compile(r"^\s*%(global|define|bcond_with|bcond_without|bcond)\s+([A-Za-z_][A-Za-z0-9_-]*)")
_SPEC_TAG_RX = re.compile(r"^\s*(?:Name|Version|Release|Summary|License|URL|Source\d*|Patch\d*|BuildRequires|Requires|Provides|Obsoletes|Conflicts|BuildArch|Epoch|Group|Recommends|Suggests)\s*:")


def _attach_hash_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        if lines[k].strip().startswith("#"):
            st = k
            k -= 1
        else:
            break
    return st


def extract_rpmspec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """RPM Spec (`.spec`): `%global`/`%define` macros, metadata/Requires headers, `%prep`/`%build`/`%install`/`%files`/`%changelog` sections."""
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

        msec = _SPEC_SEC_RX.match(s)
        if msec:
            st = _attach_hash_doc(lines, i, floor)
            sec = msec.group(1)
            arg = re.sub(r"[^A-Za-z0-9_]+", "_", msec.group(2).strip()).strip("_")[:28]
            nm = f"{sec}_{arg}" if arg else sec
            end_i = i
            j = i + 1
            while j < n:
                if _SPEC_SEC_RX.match(lines[j].strip()):
                    break
                if lines[j].strip():
                    end_i = j
                j += 1
            kind = "class" if sec in ("package", "files") else "func"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _SPEC_MACRO_RX.match(s):
            st = _attach_hash_doc(lines, i, floor)
            end_i = i
            while end_i + 1 < n and lines[end_i].rstrip().endswith("\\"):
                end_i += 1
            j = end_i + 1
            while j < n and (j - st) < 40:
                js = lines[j].strip()
                if not js or js.startswith("#"):
                    j += 1
                    continue
                if _SPEC_MACRO_RX.match(js):
                    end_i = j
                    while end_i + 1 < n and lines[end_i].rstrip().endswith("\\"):
                        end_i += 1
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "const", unique("macros", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Preamble / header tags (`Name:`, `BuildRequires:`, `%if`, etc.)
        st = _attach_hash_doc(lines, i, floor)
        end_i = i
        j = i + 1
        while j < n and (j - st) < 80:
            js = lines[j].strip()
            if _SPEC_SEC_RX.match(js):
                break
            if js:
                end_i = j
            j += 1
        events.append(_mk(lines, path, st, end_i, "imports", unique("preamble", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 3. KDL (.kdl — KDL Document Language: Zellij, Niri, Rust Configs)
# =============================================================================

_KDL_NODE_RX = re.compile(r'^\s*(?:\([^)]+\)\s*)?([A-Za-z_][A-Za-z0-9_.:/-]*|"[^"]+")')


def extract_kdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """KDL (`.kdl`): top-level nodes & `{ ... }` child blocks with nested key/section extraction."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, depth_lvl: int) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or ms.startswith("/-"):
                i += 1
                continue

            st = _attach_c_doc_ml(lines, i, floor)
            # Check if node opens a `{ ... }` block on this line or via `\` continuation
            open_l = -1
            end_i = i
            k = i
            while k < end_lim:
                ks = masked[k]
                if "{" in ks:
                    open_l = k
                    break
                end_i = k
                if not lines[k].rstrip().endswith("\\"):
                    break
                k += 1

            m = _KDL_NODE_RX.match(lines[i])
            raw_nm = m.group(1).strip('"') if m else "node"
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", raw_nm).strip("_")[:40] or "node"
            qname = f"{prefix}{nm}"

            if open_l >= 0:
                depth = 0
                close_l = end_lim - 1
                for j in range(open_l, end_lim):
                    for ch in masked[j]:
                        if ch == "{":
                            depth += 1
                        elif ch == "}":
                            depth -= 1
                            if depth == 0:
                                close_l = j
                                break
                    if depth == 0:
                        close_l = j
                        break
                has_inner = (
                    depth_lvl == 0
                    and close_l > open_l + 1
                    and any("{" in masked[x] for x in range(open_l + 1, close_l))
                )
                if has_inner:
                    events.append(
                        _mk(lines, path, st, open_l, "class", unique(qname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1)
                    )
                    _walk(open_l + 1, close_l, f"{qname}.", depth_lvl + 1)
                else:
                    kind = "method" if prefix else "class"
                    events.append(_mk(lines, path, st, close_l, kind, unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            kind = "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(qname, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor

    _walk(0, n, "", 0)
    return tuple(events)


# =============================================================================
# 4. Why3 (.mlw — Deductive Program Verification Language)
# =============================================================================

_MLW_MOD_RX = re.compile(r"^\s*(module|theory)\s+([A-Za-z_][A-Za-z0-9_']*)")
_MLW_IMP_RX = re.compile(r"^\s*(?:use|clone|scope|import)\b")
_MLW_DECL_RX = re.compile(
    r"^\s*(?:ghost\s+|private\s+|partial\s+|rec\s+)*"
    r"(let(?:\s+(?:rec|ghost|lemma|function|predicate|constant))*|val(?:\s+(?:ghost|function|predicate|constant))*|"
    r"function|predicate|lemma|axiom|goal|type|constant|exception|inductive|coinductive|meta)\s+"
    r"([A-Za-z_][A-Za-z0-9_']*|\([^)]+\))"
)


def _mask_mlw_lines(lines: Sequence[str]) -> list[str]:
    """Mask Why3 nested `(* ... *)` comments and double-quoted strings."""
    out: list[str] = []
    cdepth = 0
    for raw in lines:
        buf: list[str] = []
        i = 0
        L = len(raw)
        in_str = False
        while i < L:
            ch = raw[i]
            nxt = raw[i + 1] if i + 1 < L else ""
            if cdepth > 0:
                if ch == "(" and nxt == "*" and not (i + 2 < L and raw[i + 2] == ")"):
                    cdepth += 1
                    buf.append("  ")
                    i += 2
                elif ch == "*" and nxt == ")":
                    cdepth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
            elif in_str:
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
                if ch == "(" and nxt == "*" and not (i + 2 < L and raw[i + 2] == ")"):
                    cdepth += 1
                    buf.append("  ")
                    i += 2
                elif ch == '"':
                    buf.append('"')
                    in_str = True
                    i += 1
                else:
                    buf.append(ch)
                    i += 1
        out.append("".join(buf))
    return out


def _attach_mlw_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    k = idx - 1
    in_blk = False
    while k >= floor:
        s = lines[k].strip()
        if in_blk:
            st = k
            if "(*" in s:
                in_blk = False
            k -= 1
            continue
        if not s:
            k -= 1
            continue
        if s.endswith("*)"):
            st = k
            if "(*" not in s:
                in_blk = True
            k -= 1
            continue
        break
    return st


def extract_why3_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Why3 (`.mlw`): `module`/`theory` containers, `use`/`clone`, `let`/`val`/`function`/`predicate`/`lemma`/`axiom`/`goal`/`type`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_mlw_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, base_ind: int) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms == "end":
                i += 1
                continue
            ind = len(lines[i]) - len(lines[i].lstrip())
            if prefix and ind > base_ind + 2:
                i += 1
                continue

            mm = _MLW_MOD_RX.match(ms)
            if mm and not prefix:
                st = _attach_mlw_doc(lines, i, floor)
                mname = mm.group(2)
                # Find matching column-0 `end`
                close_l = end_lim - 1
                for j in range(i + 1, end_lim):
                    jm = masked[j]
                    if jm.strip() == "end" and (len(lines[j]) - len(lines[j].lstrip())) <= ind:
                        close_l = j
                        break
                    if j > i and _MLW_MOD_RX.match(jm.strip()) and (len(lines[j]) - len(lines[j].lstrip())) <= ind:
                        close_l = j - 1
                        break
                inner_ind = next(
                    (len(lines[k]) - len(lines[k].lstrip()) for k in range(i + 1, close_l) if masked[k].strip()),
                    ind + 2,
                )
                if close_l > i + 1:
                    events.append(
                        _mk(lines, path, st, i, "class", unique(mname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1)
                    )
                    _walk(i + 1, close_l, f"{mname}.", inner_ind)
                else:
                    events.append(_mk(lines, path, st, close_l, "class", unique(mname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            if _MLW_IMP_RX.match(ms):
                st = _attach_mlw_doc(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    jind = len(lines[j]) - len(lines[j].lstrip())
                    if jind > ind or (jind == ind and _MLW_IMP_RX.match(jm)):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            md = _MLW_DECL_RX.match(ms)
            if md:
                st = _attach_mlw_doc(lines, i, floor)
                kw = md.group(1).strip().split()[0]
                nm = re.sub(r"[^A-Za-z0-9_']+", "_", md.group(2)).strip("_") or kw
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    jind = len(lines[j]) - len(lines[j].lstrip())
                    if jind <= ind and (jm == "end" or _MLW_DECL_RX.match(jm) or _MLW_IMP_RX.match(jm) or _MLW_MOD_RX.match(jm)):
                        break
                    end_i = j
                    j += 1
                kind = "type" if kw in ("type", "inductive", "coinductive") else ("const" if kw in ("constant", "exception", "meta") else ("method" if prefix else "func"))
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "", 0)
    return tuple(events)


# =============================================================================
# 5. Mermaid (.mmd — Diagrams as Code)
# =============================================================================

_MMD_DIAG_RX = re.compile(
    r"^\s*(flowchart|graph|sequenceDiagram|classDiagram|stateDiagram(?:-v2)?|erDiagram|gantt|pie|gitGraph|mindmap|timeline|journey|quadrantChart|C4Context|C4Container|C4Component|block-beta|architecture-beta|xychart-beta)\b"
)
_MMD_SUB_RX = re.compile(r"^\s*(subgraph|class|state|namespace|participant|actor|section|loop|alt|opt|par|rect|box)\s+([A-Za-z0-9_\"'. -]+)")
_MMD_CMT_RX = re.compile(r"^\s*%%")


def extract_mermaid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Mermaid (`.mmd`): diagram header, `subgraph`/`class`/`state`/`section`/`loop` blocks, node/edge groups."""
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
        if not s or _MMD_CMT_RX.match(s):
            i += 1
            continue

        st = i
        k = i - 1
        while k >= floor and _MMD_CMT_RX.match(lines[k].strip()):
            st = k
            k -= 1

        md = _MMD_DIAG_RX.match(s)
        if md:
            events.append(_mk(lines, path, st, i, "imports", unique(md.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = i + 1
            i = floor
            continue

        ms = _MMD_SUB_RX.match(s)
        if ms:
            kw = ms.group(1)
            raw_nm = ms.group(2).split("{")[0].split("[")[0].strip().strip('"')
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", raw_nm).strip("_")[:36] or kw
            if "{" in s:
                depth = s.count("{") - s.count("}")
                end_i = i
                j = i + 1
                while j < n and depth > 0:
                    depth += lines[j].count("{") - lines[j].count("}")
                    end_i = j
                    j += 1
                events.append(_mk(lines, path, st, end_i, "class", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue
            if kw in ("subgraph", "loop", "alt", "opt", "par", "rect", "box"):
                depth = 1
                end_i = i
                j = i + 1
                while j < n and depth > 0:
                    js = lines[j].strip()
                    if re.match(r"^(?:subgraph|loop|alt|opt|par|rect|box)\b", js):
                        depth += 1
                    elif js == "end":
                        depth -= 1
                    end_i = j
                    j += 1
                events.append(_mk(lines, path, st, end_i, "class", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue
            if kw == "section":
                end_i = i
                j = i + 1
                while j < n and not lines[j].strip().startswith("section "):
                    if lines[j].strip():
                        end_i = j
                    j += 1
                events.append(_mk(lines, path, st, end_i, "func", unique(f"section_{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

        # Edge/node statement chunk
        end_i = i
        j = i + 1
        while j < n and (j - st) < 50:
            js = lines[j].strip()
            if not js:
                j += 1
                continue
            if _MMD_DIAG_RX.match(js) or _MMD_SUB_RX.match(js):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, st, end_i, "block", unique("diagram", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)
