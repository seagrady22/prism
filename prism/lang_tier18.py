"""Skeleton extractors for Tier-18 universal OSS languages (stdlib only):
LLVM IR (`.ll`), Cap'n Proto (`.capnp`), TLA+ (`.tla`), Starlark (`.bzl`, `.star`),
and Jsonnet (`.jsonnet`, `.libsonnet`).

Expands Prism v6.5 to 75 universal languages (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings attached to their declaration
  - Non-empty clipped `signature`
  - Container declarations emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import ast
import re
from typing import Sequence

from prism.lang_script_sci import _attach_leading_comments
from prism.lang_tier12 import _find_matching_brace, _find_open_brace_or_semi
from prism.lang_tier13 import _attach_c_doc_ml
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_llvm_ir_skeleton",
    "extract_capnp_skeleton",
    "extract_tla_skeleton",
    "extract_starlark_skeleton",
    "extract_jsonnet_skeleton",
]


# =============================================================================
# 1. LLVM IR (.ll)
# =============================================================================

_LL_IMP_RX = re.compile(r"^\s*(?:source_filename|target\s+(?:datalayout|triple)|module\s+asm)\b")
_LL_TYPE_RX = re.compile(r"^\s*(%[A-Za-z0-9_.\"$\\-]+)\s*=\s*type\b")
_LL_DEFINE_RX = re.compile(r"^\s*define\b.*?@([A-Za-z0-9_.\"$\\-]+)\s*\(")
_LL_DECLARE_RX = re.compile(r"^\s*declare\b.*?@([A-Za-z0-9_.\"$\\-]+)\s*\(")
_LL_GLOBAL_RX = re.compile(r"^\s*@([A-Za-z0-9_.\"$\\-]+)\s*=\s*")
_LL_ATTR_RX = re.compile(r"^\s*(attributes\s+#\d+)\s*=")
_LL_META_RX = re.compile(r"^\s*(![A-Za-z0-9_.-]+)\s*=")


def _mask_llvm_lines(lines: Sequence[str]) -> list[str]:
    """Blank `;` comments and `"..."` strings in LLVM IR."""
    out: list[str] = []
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            if ch == ";":
                buf.append(" " * (n - i))
                break
            if ch == '"':
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == '"':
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


def _clean_ll_sym(raw: str) -> str:
    s = raw.strip().strip('"').lstrip("%@!")
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", s).strip("_") or "sym"


def extract_llvm_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """LLVM IR (`.ll`): target/source headers, `%Type = type`, `@global`, `define`/`declare`, attributes/metadata."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_llvm_lines(lines)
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

        # Header directives (`source_filename`, `target datalayout`, `target triple`, `module asm`)
        if _LL_IMP_RX.match(ms):
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = i
            j = i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _LL_IMP_RX.match(jm):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # `define ... @name(...) { ... }`
        mdef = _LL_DEFINE_RX.match(lines[i])
        if mdef:
            st = _attach_leading_comments(lines, i, floor, (";",))
            open_idx = -1
            for t in range(i, min(n, i + 12)):
                if "{" in masked[t]:
                    open_idx = t
                    break
            _, end_i = _find_matching_brace(masked, open_idx, n) if open_idx >= 0 else (-1, i)
            events.append(_mk(lines, path, st, end_i, "func", unique(_clean_ll_sym(mdef.group(1)), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # `declare ... @name(...)`
        mdec = _LL_DECLARE_RX.match(lines[i])
        if mdec:
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = i
            if "(" in masked[i]:
                depth = 0
                for t in range(i, min(n, i + 20)):
                    for ch in masked[t]:
                        if ch == "(":
                            depth += 1
                        elif ch == ")":
                            depth = max(0, depth - 1)
                    end_i = t
                    if depth == 0:
                        break
            events.append(_mk(lines, path, st, end_i, "func", unique(_clean_ll_sym(mdec.group(1)), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # `%Name = type ...`
        mty = _LL_TYPE_RX.match(lines[i])
        if mty:
            st = _attach_leading_comments(lines, i, floor, (";",))
            _, end_i = _find_matching_brace(masked, i, n) if "{" in masked[i] else (-1, i)
            events.append(_mk(lines, path, st, end_i, "class", unique(_clean_ll_sym(mty.group(1)), i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # `@global = ...`
        mgl = _LL_GLOBAL_RX.match(lines[i])
        if mgl:
            st = _attach_leading_comments(lines, i, floor, (";",))
            depth = 0
            end_i = i
            for t in range(i, min(n, i + 400)):
                for ch in masked[t]:
                    if ch in "{[(":
                        depth += 1
                    elif ch in "}])":
                        depth = max(0, depth - 1)
                end_i = t
                if depth == 0:
                    break
            events.append(_mk(lines, path, st, end_i, "const", unique(_clean_ll_sym(mgl.group(1)), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # `attributes #N = { ... }` / `!metadata = ...` (coalesce contiguous metadata/attribute lines)
        if _LL_ATTR_RX.match(ms) or _LL_META_RX.match(ms):
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = i
            j = i
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    # keep coalescing across single blank lines between metadata lines
                    k = j + 1
                    while k < n and not masked[k].strip():
                        k += 1
                    if k < n and (_LL_ATTR_RX.match(masked[k].strip()) or _LL_META_RX.match(masked[k].strip())):
                        j = k
                        continue
                    break
                if _LL_ATTR_RX.match(jm) or _LL_META_RX.match(jm):
                    _, end_i = _find_matching_brace(masked, j, n) if "{" in masked[j] else (-1, j)
                    j = end_i + 1
                    continue
                break
            label = "attributes" if _LL_ATTR_RX.match(ms) else "metadata"
            events.append(_mk(lines, path, st, end_i, "const", unique(label, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 2. Cap'n Proto (.capnp)
# =============================================================================

_CAPNP_IMP_RX = re.compile(r"^\s*(?:@0x[0-9a-fA-F]+|using\b|\$)")
_CAPNP_CONT_RX = re.compile(r"^\s*(struct|interface|enum)\s+([A-Za-z_][A-Za-z0-9_]*)")
_CAPNP_CONST_RX = re.compile(r"^\s*(const|annotation)\s+([A-Za-z_][A-Za-z0-9_]*)")
_CAPNP_METHOD_RX = re.compile(r"^\s*([a-zA-Z_][A-Za-z0-9_]*)\s*@\d+(?:!\w+)?\s*(?:\[[^\]]*\])?\s*\(")


def _mask_capnp_lines(lines: Sequence[str]) -> list[str]:
    """Blank `#` comments and `"..."` strings in Cap'n Proto."""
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
            if ch == '"':
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == '"':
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


def extract_capnp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Cap'n Proto (`.capnp`): file ID / `using` / `$annotations`, `struct`/`interface`/`enum` + RPC methods, `const`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_capnp_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, in_interface: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if not prefix and _CAPNP_IMP_RX.match(ms):
                st = _attach_leading_comments(lines, i, floor, ("#",))
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _CAPNP_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _CAPNP_CONT_RX.match(ms)
            if mc:
                kw, nm = mc.group(1), mc.group(2)
                st = _attach_leading_comments(lines, i, floor, ("#",))
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and kw in ("struct", "interface") and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.", in_interface=(kw == "interface"))
                    if len(events) > before:
                        # If a struct only contains 1-line annotations + huge field body, emit trailing `_fields`
                        last_child_end = events[-1].end_line  # 1-based
                        if last_child_end < end_idx:
                            rem = [k for k in range(last_child_end, end_idx) if lines[k].strip()]
                            if rem:
                                events.append(
                                    _mk(lines, path, rem[0], rem[-1], "const", unique(f"{sym}._fields", rem[0] + 1), b, _sig_from_line(lines[rem[0]]))
                                )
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

            mco = _CAPNP_CONST_RX.match(ms)
            if mco:
                st = _attach_leading_comments(lines, i, floor, ("#",))
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mco.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            if in_interface:
                mm = _CAPNP_METHOD_RX.match(ms)
                if mm:
                    st = _attach_leading_comments(lines, i, floor, ("#",))
                    _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                    events.append(_mk(lines, path, st, end_idx, "method", unique(f"{prefix}{mm.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_idx + 1
                    i = floor
                    continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. TLA+ (.tla)
# =============================================================================

_TLA_MOD_RX = re.compile(r"^-{4,}\s*MODULE\s+([A-Za-z0-9_]+)\s*-{4,}")
_TLA_IMP_RX = re.compile(r"^(?:EXTENDS|LOCAL\s+INSTANCE|INSTANCE)\b")
_TLA_DECL_RX = re.compile(r"^(CONSTANTS?|VARIABLES?)\b")
_TLA_OP_RX = re.compile(
    r"^(?:LOCAL\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*=="
)
_TLA_THM_RX = re.compile(
    r"^(THEOREM|LEMMA|COROLLARY|PROPOSITION|AXIOM|ASSUME|ASSUMPTION)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*)\s*==)?"
)
_TLA_END_RX = re.compile(r"^={4,}\s*$")


def _mask_tla_lines(lines: Sequence[str]) -> list[str]:
    """Blank `\\*` line comments, nested `(* ... *)` block comments, and `"..."` strings in TLA+."""
    out: list[str] = []
    block_depth = 0
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if block_depth > 0:
                if line.startswith("(*", i):
                    block_depth += 1
                    buf.append("  ")
                    i += 2
                elif line.startswith("*)", i):
                    block_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
            if line.startswith("\\*", i):
                buf.append(" " * (n - i))
                break
            if line.startswith("(*", i):
                block_depth = 1
                buf.append("  ")
                i += 2
                continue
            if line[i] == '"':
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == '"':
                        buf.append(" ")
                        i += 1
                        break
                    buf.append(" ")
                    i += 1
                continue
            buf.append(line[i])
            i += 1
        out.append("".join(buf))
    return out


def _attach_tla_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    in_blk = False
    while st > floor:
        prev = lines[st - 1].strip()
        if in_blk:
            st -= 1
            if "(*" in prev:
                in_blk = False
            continue
        if not prev:
            break
        if prev.startswith("\\*"):
            st -= 1
            continue
        if prev.endswith("*)"):
            st -= 1
            if "(*" not in prev:
                in_blk = True
            continue
        break
    return st


def extract_tla_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """TLA+ (`.tla`): MODULE/EXTENDS/INSTANCE, CONSTANTS/VARIABLES, col-0 operators (`Name ==`) & THEOREM/LEMMA."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_tla_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    # Find module boundary (`---- MODULE ... ----` to `====`) and base indent (some TLA+ files indent whole spec by 1 space)
    mod_start = 0
    mod_end = n
    base_indent = 0
    for i, ln in enumerate(lines):
        if _TLA_MOD_RX.match(ln.strip()):
            mod_start = i
            base_indent = len(ln) - len(ln.lstrip())
            break
    for i in range(mod_start + 1, n):
        if _TLA_END_RX.match(lines[i].strip()):
            mod_end = i
            break

    anchors: list[tuple[int, str, str]] = []
    for i in range(mod_start, mod_end):
        raw = masked[i]
        if not raw or not raw.strip():
            continue
        if len(raw) - len(raw.lstrip()) > base_indent:
            continue
        s = raw.strip()
        if _TLA_MOD_RX.match(s) or _TLA_IMP_RX.match(s):
            anchors.append((i, "imports", "imports"))
            continue
        md = _TLA_DECL_RX.match(s)
        if md:
            anchors.append((i, "const", md.group(1)))
            continue
        mt = _TLA_THM_RX.match(s)
        if mt:
            nm = mt.group(2) or f"{mt.group(1)}_L{i + 1}"
            anchors.append((i, "func", nm))
            continue
        mo = _TLA_OP_RX.match(s)
        if mo:
            anchors.append((i, "func", mo.group(1)))
            continue

    floor = 0
    idx_a = 0
    while idx_a < len(anchors):
        li, k, nm = anchors[idx_a]
        if k == "imports":
            st = _attach_tla_doc(lines, li, floor)
            j = idx_a
            while j + 1 < len(anchors) and anchors[j + 1][1] == "imports":
                j += 1
            nxt = anchors[j + 1][0] if j + 1 < len(anchors) else mod_end
            nxt_doc = _attach_tla_doc(lines, nxt, anchors[j][0] + 1) if nxt < mod_end else mod_end
            end_i = max(anchors[j][0], nxt_doc - 1)
            while end_i > anchors[j][0] and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = end_i + 1
            idx_a = j + 1
            continue

        st = _attach_tla_doc(lines, li, floor)
        nxt = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else mod_end
        nxt_doc = _attach_tla_doc(lines, nxt, li + 1) if nxt < mod_end else mod_end
        end_i = max(li, nxt_doc - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1
        idx_a += 1

    return tuple(events)


# =============================================================================
# 4. Starlark (.bzl, .star — Bazel / Buck2)
# =============================================================================

_STAR_RULE_FUNCS = frozenset({"rule", "aspect", "provider", "repository_rule", "module_extension", "macro", "subrule"})


def _star_call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Call):
        fn = node.func
        if isinstance(fn, ast.Name):
            return fn.id
        if isinstance(fn, ast.Attribute):
            return fn.attr
    return None


def extract_starlark_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Starlark (`.bzl`, `.star`): coalesced `load()` imports, `def` functions, `rule`/`provider` & top-level constants."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        # Clean regex fallback if a Starlark file uses non-Python edge syntax
        floor = 0
        i = 0
        while i < n:
            s = lines[i]
            if s.startswith("def "):
                m = re.match(r"^def\s+([A-Za-z_][A-Za-z0-9_]*)", s)
                if m:
                    st = _attach_leading_comments(lines, i, floor, ("#",))
                    end_i = i
                    j = i + 1
                    while j < n and (not lines[j].strip() or lines[j][0].isspace()):
                        if lines[j].strip():
                            end_i = j
                        j += 1
                    events.append(_mk(lines, path, st, end_i, "func", unique(m.group(1), i + 1), b, _sig_from_line(lines[i])))
                    floor = end_i + 1
                    i = floor
                    continue
            i += 1
        return tuple(events)

    body = tree.body
    floor = 0
    idx = 0
    while idx < len(body):
        node = body[idx]
        # Skip standalone module docstring (attach or emit as doc)
        if idx == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            st = _attach_leading_comments(lines, node.lineno - 1, floor, ("#",))
            en = (node.end_lineno or node.lineno) - 1
            events.append(_mk(lines, path, st, en, "doc", unique("__doc__", node.lineno), b, _sig_from_line(lines[node.lineno - 1])))
            floor = en + 1
            idx += 1
            continue

        # Coalesce consecutive `load(...)` statements into one `imports` event
        if isinstance(node, ast.Expr) and _star_call_name(node.value) == "load":
            st = _attach_leading_comments(lines, node.lineno - 1, floor, ("#",))
            en = (node.end_lineno or node.lineno) - 1
            j = idx + 1
            while j < len(body) and isinstance(body[j], ast.Expr) and _star_call_name(body[j].value) == "load":
                en = max(en, (body[j].end_lineno or body[j].lineno) - 1)
                j += 1
            events.append(_mk(lines, path, st, en, "imports", unique("imports", node.lineno), b, _sig_from_line(lines[node.lineno - 1])))
            floor = en + 1
            idx = j
            continue

        if isinstance(node, ast.FunctionDef):
            st = _attach_leading_comments(lines, node.lineno - 1, floor, ("#",))
            en = (node.end_lineno or node.lineno) - 1
            if st < floor:
                st = node.lineno - 1
            if st >= floor:
                events.append(_mk(lines, path, st, en, "func", unique(node.name, node.lineno), b, _sig_from_line(lines[node.lineno - 1])))
                floor = en + 1
            idx += 1
            continue

        if isinstance(node, ast.Assign):
            st = _attach_leading_comments(lines, node.lineno - 1, floor, ("#",))
            en = (node.end_lineno or node.lineno) - 1
            if st < floor:
                st = node.lineno - 1
            # Coalesce same-line assigns (if any)
            while idx + 1 < len(body) and body[idx + 1].lineno <= en + 1 and body[idx + 1].lineno == node.lineno:
                en = max(en, (body[idx + 1].end_lineno or body[idx + 1].lineno) - 1)
                idx += 1
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            sym = names[0] if names else f"assign_L{node.lineno}"
            call_nm = _star_call_name(node.value)
            kind = "class" if call_nm in _STAR_RULE_FUNCS else "const"
            if st >= floor:
                events.append(_mk(lines, path, st, en, kind, unique(sym, node.lineno), b, _sig_from_line(lines[node.lineno - 1])))
                floor = en + 1
            idx += 1
            continue

        # Any other top-level expression/if/for statement (e.g. `exports_files(...)`)
        st = _attach_leading_comments(lines, node.lineno - 1, floor, ("#",))
        en = (node.end_lineno or node.lineno) - 1
        if st < floor:
            st = node.lineno - 1
        if st >= floor:
            call_nm = _star_call_name(node.value) if isinstance(node, ast.Expr) else type(node).__name__.lower()
            events.append(_mk(lines, path, st, en, "const", unique(call_nm or f"stmt_L{node.lineno}", node.lineno), b, _sig_from_line(lines[node.lineno - 1])))
            floor = en + 1
        idx += 1

    return tuple(events)


# =============================================================================
# 5. Jsonnet (.jsonnet, .libsonnet)
# =============================================================================

_JN_IMP_RX = re.compile(r"^\s*local\s+[A-Za-z_][A-Za-z0-9_]*\s*=\s*import(?:str|bin)?\b")
_JN_LOCAL_FN_RX = re.compile(r"^\s*local\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_JN_LOCAL_VAR_RX = re.compile(r"^\s*local\s+([A-Za-z_][A-Za-z0-9_]*)\s*=")
_JN_FIELD_FN_RX = re.compile(r"^\s*(?:['\"]([A-Za-z0-9_./-]+)['\"]|([A-Za-z_][A-Za-z0-9_]*))\s*\([^)]*\)\s*::?\+?")
_JN_FIELD_RX = re.compile(r"^\s*(?:['\"]([A-Za-z0-9_./-]+)['\"]|([A-Za-z_][A-Za-z0-9_]*))\s*(?:\+)?::?")


def _mask_jsonnet_lines(lines: Sequence[str]) -> list[str]:
    """Blank `//`, `#`, `/* ... */`, strings, and `||| ... |||` text blocks in Jsonnet."""
    out: list[str] = []
    in_blk = False
    in_textblock = False
    for line in lines:
        if in_textblock:
            if line.strip().startswith("|||"):
                in_textblock = False
            out.append(" " * len(line))
            continue
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_blk:
                q = line.find("*/", i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 2 - i))
                    i = q + 2
                    in_blk = False
                continue
            ch = line[i]
            if line.startswith("|||", i):
                in_textblock = True
                buf.append(" " * (n - i))
                break
            if line.startswith("//", i) or ch == "#":
                buf.append(" " * (n - i))
                break
            if line.startswith("/*", i):
                in_blk = True
                buf.append("  ")
                i += 2
                continue
            if ch == "@" and i + 1 < n and line[i + 1] in ('"', "'"):
                qch = line[i + 1]
                buf.append("  ")
                i += 2
                while i < n:
                    if line[i] == qch:
                        if i + 1 < n and line[i + 1] == qch:
                            buf.append("  ")
                            i += 2
                            continue
                        buf.append(" ")
                        i += 1
                        break
                    buf.append(" ")
                    i += 1
                continue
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


def _attach_jsonnet_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = _attach_c_doc_ml(lines, idx, floor)
    while st > floor and lines[st - 1].lstrip().startswith("#"):
        st -= 1
    return st


def _find_jsonnet_stmt_end(masked: Sequence[str], start_i: int, end_lim: int, terminators: str = ";") -> int:
    depth = 0
    for t in range(start_i, end_lim):
        for ch in masked[t]:
            if ch in "{[(":
                depth += 1
            elif ch in "}])":
                depth = max(0, depth - 1)
            elif ch in terminators and depth == 0:
                return t
        if depth == 0 and t == end_lim - 1:
            return t
    return end_lim - 1


def extract_jsonnet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Jsonnet (`.jsonnet`, `.libsonnet`): `local ... = import`, `local fn()`, and top-level object fields/methods."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_jsonnet_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk_object(open_i: int, close_i: int, prefix: str) -> None:
        floor = open_i + 1
        i = open_i + 1
        while i < close_i:
            ms = masked[i].strip()
            if not ms or ms in (",", ";", "}", "]"):
                i += 1
                continue

            # `local ...` inside object
            mlf = _JN_LOCAL_FN_RX.match(ms)
            if mlf:
                st = _attach_jsonnet_doc(lines, i, floor)
                end_i = _find_jsonnet_stmt_end(masked, i, close_i, ",;")
                events.append(_mk(lines, path, st, end_i, "func", unique(f"{prefix}{mlf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue
            mlv = _JN_LOCAL_VAR_RX.match(ms)
            if mlv:
                st = _attach_jsonnet_doc(lines, i, floor)
                end_i = _find_jsonnet_stmt_end(masked, i, close_i, ",;")
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}{mlv.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            # Object method `name(args):: ...` or field `name:: ...` / `'name': ...`
            mff = _JN_FIELD_FN_RX.match(lines[i])
            if mff:
                nm = mff.group(1) or mff.group(2)
                st = _attach_jsonnet_doc(lines, i, floor)
                end_i = _find_jsonnet_stmt_end(masked, i, close_i, ",")
                events.append(_mk(lines, path, st, end_i, "func", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mf = _JN_FIELD_RX.match(lines[i])
            if mf:
                nm = mf.group(1) or mf.group(2)
                st = _attach_jsonnet_doc(lines, i, floor)
                end_i = _find_jsonnet_stmt_end(masked, i, close_i, ",")
                kind = "class" if "{" in masked[i] else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            # Fallback expression/field inside object (e.g. `[expr]: ...` or `assert ...`)
            st = _attach_jsonnet_doc(lines, i, floor)
            end_i = _find_jsonnet_stmt_end(masked, i, close_i, ",;")
            events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}field_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor

    floor = 0
    i = 0
    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        # Coalesce `local foo = import '...';`
        if _JN_IMP_RX.match(lines[i]):
            st = _attach_jsonnet_doc(lines, i, floor)
            end_i = _find_jsonnet_stmt_end(masked, i, n, ";")
            j = end_i + 1
            while j < n:
                if not masked[j].strip():
                    j += 1
                    continue
                if _JN_IMP_RX.match(lines[j]):
                    end_i = _find_jsonnet_stmt_end(masked, j, n, ";")
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mlf = _JN_LOCAL_FN_RX.match(ms)
        if mlf:
            st = _attach_jsonnet_doc(lines, i, floor)
            end_i = _find_jsonnet_stmt_end(masked, i, n, ";")
            events.append(_mk(lines, path, st, end_i, "func", unique(mlf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mlv = _JN_LOCAL_VAR_RX.match(ms)
        if mlv:
            st = _attach_jsonnet_doc(lines, i, floor)
            end_i = _find_jsonnet_stmt_end(masked, i, n, ";")
            events.append(_mk(lines, path, st, end_i, "const", unique(mlv.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Top-level function `function(...) { ... }` or root object `{ ... }`
        if ms.startswith("function") or "{" in ms:
            st = _attach_jsonnet_doc(lines, i, floor)
            open_idx = -1
            for t in range(i, min(n, i + 10)):
                if "{" in masked[t]:
                    open_idx = t
                    break
            if open_idx >= 0:
                _, close_idx = _find_matching_brace(masked, open_idx, n)
                if close_idx > open_idx + 1:
                    before = len(events)
                    _walk_object(open_idx, close_idx, "")
                    if len(events) > before:
                        head_end = events[before].start_line - 2
                        while head_end > open_idx and not lines[head_end].strip():
                            head_end -= 1
                        head_end = max(open_idx, head_end)
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(
                                before,
                                _mk(lines, path, st, head_end, "class", unique("module", i + 1), b, _sig_from_line(lines[i]), container_end_line=close_idx + 1),
                            )
                    else:
                        events.append(_mk(lines, path, st, close_idx, "class", unique("module", i + 1), b, _sig_from_line(lines[i])))
                    floor = close_idx + 1
                    i = floor
                    continue

        i += 1

    return tuple(events)
