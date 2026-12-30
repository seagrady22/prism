"""Prism token skeletons: a compact, addressed map of code and Markdown files.

1. Extract (`extract_skeleton`, `extract_python_skeleton`, `extract_markdown_skeleton`,
   `extract_ts_skeleton`, `extract_rust_skeleton`, `extract_sql_skeleton`, `extract_cpp_skeleton`).
   Every top-level statement of a Python file becomes one entry with its exact line range:
   the module docstring, each block of imports, each constant, function and class, and each
   method of a class (`Class.method`). Decorators and the comment lines directly above a
   definition belong to it. Markdown sections (`#` to `###`, skipping fenced code), plus
   TypeScript/JavaScript, Rust, SQL DDL, and C/C++ declarations follow the same exact-span contract.
2. Rank (`assign_relative_tiers`). Entries are ranked high/mid/low against each other by
   lexical novelty. Given a task, the entries that share its words (in their name,
   signature or source lines) come first instead.
3. Compress (`compress_skeleton`). Each of the twelve bands (`prism.bands`) gets its own
   token budget, and inside it each entry is shown in full, as a one-line stub, or as its
   address only. Sidechain keys are always full and push everything else down to stubs and
   addresses (while 1-hop `neighbor_ids` stay at stub); focus entries are full too.
4. Render (`render_skeleton`) & KV-Cache Frozen Prefix (`FrozenPrefixSession`).
   `render_skeleton` produces text whose header counts that exact text; `FrozenPrefixSession`
   locks Turn-1 bytes `0..len(prefix)` and appends deduplicated `+HYDRATE` / `+FOCUS_CUE` /
   `+DELTA_NOTE` deltas strictly to the tail so provider prompt caches stay warm.
   To see an entry's exact source, read its line range from the file (`hydrate_spans`
   does the same in Python).

Tokens are estimated as UTF-8 bytes / 4 (`estimate_tokens`). Zero external dependencies
(Python standard library only). Run it from a shell with
`python -m prism <files or folders> [--task "..."]`.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import math
import os
import re
import stat
import struct
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence

from prism._comments import language_of, without_comments_and_strings
from prism._powershell import PowerShellFile, names_in_powershell, type_in_powershell
from prism._plain_names import _any_word_rx, calls_in_one_case, has_signed_names, in_one_case, name_in_code, names_in, names_with_signs
from prism._safe_io import _first_names, _is_missing_path_error, _utf8_output, ends_quietly, files_below, read_text_file
from prism.bands import DEFAULT_MULTIBAND_RACK, BandCompressorSpec, multiband_compress_bands
from prism.radiation import measure_event_radiation
from prism.skeleton_types import (
    SkeletonEvent,
    _COMMON_STOP,
    _IDENT_PARTS_RX,
    _IDENT_RX,
    _SIG_MAX,
    _SUFFIXES,
    _TASK_STOP,
    _WORD_RX,
    _clip,
    _make_event,
    _novelty_crest,
    _path_has,
    _render_head,
    _split_lines_lf,
    _stem,
    _terms,
    estimate_tokens,
    infer_se_band,
    register_core_extractor,
    split_source_lines,
)

from prism._plain_names import extract_with_plain_names
from prism.lang_builtin import (
    _CPP_SUFFIXES,
    _GO_MASK_RX,
    _ZIG_MASK_RX,
    _mask_code,
    extract_cpp_skeleton as _py_extract_cpp_skeleton,
    extract_go_skeleton as _py_extract_go_skeleton,
    extract_markdown_skeleton as _py_extract_markdown_skeleton,
    extract_rust_skeleton as _py_extract_rust_skeleton,
    extract_sql_skeleton,
    extract_ts_skeleton as _py_extract_ts_skeleton,
    extract_zig_skeleton as _py_extract_zig_skeleton,
)
from prism.lang_registry import (
    LANG_WRAPPERS,
    SUPPORTED_SKELETON_FILENAMES,
    SUPPORTED_SKELETON_SUFFIXES,
    make_lazy_extractor,
    resolve_extractor_name,
)

_CORE_EXPORTS: list[str] = [
    'SUPPORTED_SKELETON_SUFFIXES',
    'SUPPORTED_SKELETON_FILENAMES',
    'MAX_SOURCE_BYTES',
    'SkeletonEvent',
    'CompressedEvent',
    'CompressedSkeleton',
    'HydratedSpan',
    'PrefixTurnResult',
    'FrozenPrefixSession',
    'estimate_tokens',
    'infer_se_band',
    'extract_skeleton',
    'extract_file_skeleton',
    'extract_python_skeleton',
    'extract_markdown_skeleton',
    'extract_ts_skeleton',
    'extract_rust_skeleton',
    'extract_sql_skeleton',
    'extract_cpp_skeleton',
    'extract_go_skeleton',
    'extract_zig_skeleton',
    'extract_call_edges',
    'extract_branch_guards',
    'assign_relative_tiers',
    'score_task_relevance',
    'compress_skeleton',
    'render_skeleton',
    'collapse_elided_gap_runs',
    'hydrate_spans',
    'main',
]

__all__ = [*_CORE_EXPORTS, *LANG_WRAPPERS.keys()]

MAX_SOURCE_BYTES = 2_000_000  # 2 MB safety ceiling per walked file (guards against minified bundles/DoS)
_SENSITIVE_NAMES = frozenset({".env", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"})
_SENSITIVE_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx"})

_TASK_FULL = 5  # with a task, the most entries shown in full for it
_NOVEL_FULL_KINDS = frozenset({"func", "async_func", "method", "class", "heading"})
_SKIP_DIRS = frozenset({".git", ".venv", "venv", "node_modules", "__pycache__", ".prism_hub", "build", "dist", "target"})


@dataclass(frozen=True)
class CompressedEvent:
    """A skeleton entry with the mode it is shown in."""

    event: SkeletonEvent
    mode: str              # "full" | "stub" | "addr"
    tokens_used: int       # tokens of its rendered form in that mode
    reason: str            # "sidechain_key" | "focus" | "neighbor_guard" | "task" | "multiband_fit" | "multiband_limit" | "sidechain_ducked"


@dataclass(frozen=True)
class CompressedSkeleton:
    """The entries with their modes, and the token budget they were fitted to.

    `raw_total_tokens` counts the entries' source lines; `compressed_total_tokens` counts their
    rendered forms. `render_skeleton` reports the exact count of the text it returns.
    """

    events: tuple[CompressedEvent, ...]
    raw_total_tokens: int
    compressed_total_tokens: int
    compression_ratio: float
    per_band_raw: Mapping[str, int]
    per_band_compressed: Mapping[str, int]
    sidechain_active: bool


@dataclass(frozen=True)
class HydratedSpan:
    """The exact source lines of one entry."""

    event_id: str
    path: str
    start_line: int
    end_line: int
    source: str
    tokens: int


# ------------------------------------------------------------------ extraction


def _first_line(node: ast.stmt, lines: Sequence[str]) -> str:
    first = lines[node.lineno - 1].strip()
    more = node.end_lineno is not None and node.end_lineno > node.lineno
    return _clip(first + (" ..." if more else ""))


def _first_doc_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) else None
    if not doc or not doc.strip():
        return ""
    first = doc.strip().splitlines()[0].strip()
    return first[:96] + ("..." if len(first) > 96 else "")


def _span_start(node: ast.stmt, lines: Sequence[str], floor: int = 0) -> int:
    """First line of a statement: its decorators, then the comment lines directly above it.

    It never reaches line `floor` (the end of the statement before), so spans never overlap.
    """
    start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", ())])
    # Multiline parenthesized decorators (`@(\n...\n)`): Python sets decorator.lineno to line 2; include opening `@` line.
    if getattr(node, "decorator_list", ()):
        while start - 1 > floor and not lines[start - 1].lstrip().startswith("@"):
            prev = lines[start - 2].lstrip()
            if prev.startswith("@") or prev.endswith(("(", "\\")):
                start -= 1
                if prev.startswith("@"):
                    break
            else:
                break
    while start - 1 > floor and lines[start - 2].strip().startswith("#"):
        start -= 1
    return start


def _safe_unparse(node: ast.AST) -> str:
    """`ast.unparse(node)`, falling back to `'...'` when a deep expression hits Python's recursion limit."""
    try:
        return ast.unparse(node)
    except (RecursionError, MemoryError):
        return "..."


def _is_main_guard(test: ast.expr) -> bool:
    """O(1) check for `if __name__ == '__main__':` without walking arbitrarily deep `if` conditions."""
    return (
        isinstance(test, ast.Compare)
        and isinstance(test.left, ast.Name)
        and test.left.id == "__name__"
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Eq)
        and len(test.comparators) == 1
        and isinstance(test.comparators[0], ast.Constant)
        and test.comparators[0].value == "__main__"
    )


def _def_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    decs = " ".join(f"@{_safe_unparse(d)}" for d in node.decorator_list)
    ret = f" -> {_safe_unparse(node.returns)}" if node.returns else ""
    sig = f"{decs + ' ' if decs else ''}{'async ' if isinstance(node, ast.AsyncFunctionDef) else ''}def {node.name}({_safe_unparse(node.args)}){ret}"
    doc = _first_doc_line(node)
    return sig + (f"  # {doc}" if doc else "")


def _class_signature(node: ast.ClassDef) -> str:
    decs = " ".join(f"@{_safe_unparse(d)}" for d in node.decorator_list)
    bases = [_safe_unparse(b) for b in node.bases] + [_safe_unparse(k) for k in node.keywords]
    sig = f"{decs + ' ' if decs else ''}class {node.name}" + (f"({', '.join(bases)})" if bases else "")
    doc = _first_doc_line(node)
    return sig + (f"  # {doc}" if doc else "")


def _is_docstring(node: ast.stmt) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)


def _statement_events(
    body: Sequence[ast.stmt], path: str, lines: Sequence[str], band: str | None, prefix: str = "", floor: int = 0,
) -> list[SkeletonEvent]:
    """One entry per statement of `body` (imports grouped); a class adds one entry per member."""
    events: list[SkeletonEvent] = []
    seen: set[str] = set()

    def add(name: str, kind: str, start: int, end: int, sig: str) -> str:
        eid = f"{path}::{prefix}{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        events.append(_make_event(path, eid, kind, start, end, sig, lines, band))
        return eid

    i = 0
    while i < len(body):
        node = body[i]
        start, end = _span_start(node, lines, floor), int(node.end_lineno or node.lineno)
        if start <= floor:
            if end <= floor:
                i += 1
                continue
            start = floor + 1
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            j = i
            while j + 1 < len(body) and isinstance(body[j + 1], (ast.Import, ast.ImportFrom)):
                j += 1
            mods: list[str] = []
            for imp in body[i : j + 1]:
                if isinstance(imp, ast.Import):
                    mods.extend(a.name for a in imp.names)
                else:
                    mods.append("." * imp.level + (imp.module or ""))
            floor = int(body[j].end_lineno or body[j].lineno)
            add("imports", "imports", start, floor, _clip("imports: " + ", ".join(dict.fromkeys(mods))))
            i = j + 1
            continue
        i += 1
        floor = end
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = "method" if prefix else ("async_func" if isinstance(node, ast.AsyncFunctionDef) else "func")
            add(node.name, kind, start, end, _def_signature(node))
        elif isinstance(node, ast.ClassDef):
            members = [m for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            head_end, first, member_floor = end, 0, node.lineno
            if members:
                first = node.body.index(members[0])
                if first:
                    member_floor = int(node.body[first - 1].end_lineno or node.body[first - 1].lineno)
                head_end = max(start, _span_start(members[0], lines, member_floor) - 1)
                while head_end > start and not lines[head_end - 1].strip():
                    head_end -= 1
                member_floor = max(member_floor, head_end)
            cls_id = add(node.name, "class", start, head_end, _class_signature(node))
            if members:
                name = cls_id.split("::", 1)[1]
                events.extend(_statement_events(node.body[first:], path, lines, band, prefix=f"{name}.", floor=member_floor))
        elif not prefix and node is body[0] and _is_docstring(node):
            doc = ast.get_docstring(ast.Module(body=[node], type_ignores=[])) or ""
            add("__doc__", "doc", start, end, _clip(doc.strip().splitlines()[0] if doc.strip() else '"""'))
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = list(node.targets) if isinstance(node, ast.Assign) else [node.target]
            # Coalesce semicolon-separated same-line assignments (`A = 1; B = 2`) into one disjoint span
            while i < len(body) and isinstance(body[i], (ast.Assign, ast.AnnAssign, ast.AugAssign)) and body[i].lineno <= end:
                nxt = body[i]
                targets.extend(nxt.targets if isinstance(nxt, ast.Assign) else [nxt.target])
                end = max(end, int(nxt.end_lineno or nxt.lineno))
                i += 1
            floor = end
            add(", ".join(_safe_unparse(t).strip("()") for t in targets), "const", start, end, _first_line(node, lines))
        elif isinstance(node, ast.If) and _is_main_guard(node.test):
            add("__main__", "block", start, end, _first_line(node, lines))
        else:
            add(f"{type(node).__name__.lower()}@L{node.lineno}", "block", start, end, _first_line(node, lines))
    return events


def _extract_python_skeleton_native(
    source: str,
    path: str,
    tree: ast.Module,
    band: str | None,
) -> tuple[SkeletonEvent, ...] | None:
    import ctypes
    from prism._ast_tape import build_ast_tape
    from prism._native_loader import (
        PRISM_OK,
        SE_BAND_NAMES,
        SKEL_OPT_COMPUTE_TERMS,
        PrismSkelBatchOut,
        get_stage3_lib,
        stage3_tape_enabled,
    )

    if not stage3_tape_enabled():
        return None
    lib = get_stage3_lib()
    if lib is None:
        return None
    bundle = build_ast_tape(path, source, tree, include_skeleton=True, band=band)
    if bundle is None:
        return None
    out = PrismSkelBatchOut(struct_size=ctypes.sizeof(PrismSkelBatchOut))
    evs: list[SkeletonEvent] = []
    src_lines: list[str] | None = None
    try:
        st = lib.prism_extract_python_skeleton_tape(ctypes.byref(bundle.tape), SKEL_OPT_COMPUTE_TERMS, ctypes.byref(out))
        if st != PRISM_OK:
            return None
        sb = out.str_buf
        for i in range(out.count):
            it = out.items[i]
            eid = ctypes.string_at(sb + it.event_id_off, it.event_id_len).decode("utf-8")
            kind = ctypes.string_at(sb + it.kind_off, it.kind_len).decode("utf-8")
            sig = ctypes.string_at(sb + it.sig_off, it.sig_len).decode("utf-8")
            sl = int(it.start_line)
            el = int(it.end_line)
            if it.reserved[1] != 0:
                if src_lines is None:
                    src_lines = _split_lines_lf(source)
                terms = frozenset(_terms("\n".join(src_lines[sl - 1 : el])))
            elif it.terms_len:
                terms_s = ctypes.string_at(sb + it.terms_off, it.terms_len).decode("utf-8")
                terms = frozenset(terms_s.split("\n"))
            else:
                terms = frozenset()
            evs.append(
                SkeletonEvent(
                    event_id=eid,
                    path=path,
                    start_line=sl,
                    end_line=el,
                    kind=kind,
                    band=SE_BAND_NAMES[it.band_id],
                    signature=sig,
                    raw_tokens=int(it.raw_tokens),
                    stub_tokens=int(it.stub_tokens),
                    addr_tokens=int(it.addr_tokens),
                    novelty_crest=float(it.novelty_crest),
                    section_progress=float(it.section_progress),
                    full_tokens=int(it.full_tokens),
                    body_terms=terms,
                )
            )
    except (UnicodeDecodeError, IndexError):
        return None
    finally:
        lib.prism_free_skel_batch(ctypes.byref(out))
    return tuple(evs)


_SKEL_ITEM_STRUCT_UNSET: Any = object()
_SKEL_ITEM_STRUCT_CACHE: Any = _SKEL_ITEM_STRUCT_UNSET


def _get_skel_item_struct() -> tuple[struct.Struct, int] | None:
    global _SKEL_ITEM_STRUCT_CACHE
    cached = _SKEL_ITEM_STRUCT_CACHE
    if cached is not _SKEL_ITEM_STRUCT_UNSET:
        return cached
    import ctypes
    from prism._native_loader import PrismSkelItem

    st = struct.Struct("@6I4B9Idd")
    sz = ctypes.sizeof(PrismSkelItem)
    val: tuple[struct.Struct, int] | None = None
    if (
        st.size == sz
        and PrismSkelItem.band_id.offset == 24
        and PrismSkelItem.reserved.offset == 25
        and PrismSkelItem.event_id_off.offset == 28
        and PrismSkelItem.terms_len.offset == 56
        and PrismSkelItem.container_end_line.offset == 60
        and PrismSkelItem.novelty_crest.offset == st.size - 16
        and PrismSkelItem.section_progress.offset == st.size - 8
    ):
        val = (st, sz)
    _SKEL_ITEM_STRUCT_CACHE = val
    return val


def _materialize_skel_batch(
    out: Any,
    path: str,
    out_llm_bands: dict[str, tuple[str, ...]] | None = None,
    source: str | None = None,
) -> tuple[SkeletonEvent, ...] | None:
    import ctypes
    from prism._native_loader import SE_BAND_NAMES

    cnt = int(out.count)
    if cnt == 0:
        return ()
    items = out.items
    if not items:
        return None
    sbuf_ptr = out.str_buf
    slen = int(out.str_len)
    raw = ctypes.string_at(sbuf_ptr, slen) if (sbuf_ptr and slen > 0) else b""
    evs: list[SkeletonEvent] = []
    llm_list: list[str] | None = [] if out_llm_bands is not None else None
    llm_ok = True
    src_lines: list[str] | None = None
    _ev_cls = SkeletonEvent
    _band_names = SE_BAND_NAMES
    _empty_fs: frozenset[str] = frozenset()
    _append_ev = evs.append
    _append_llm = llm_list.append if llm_list is not None else None
    fast = _get_skel_item_struct()
    try:
        if fast is not None:
            st, isz = fast
            ibytes = ctypes.string_at(ctypes.addressof(items.contents), cnt * isz)
            if raw.isascii():
                raw_s = raw.decode("ascii")
                for (
                    sl, el, rtok, stok, atok, ftok,
                    bid, r0, r1, _r2,
                    eid_off, eid_len, kind_off, kind_len,
                    sig_off, sig_len, terms_off, terms_len, cel,
                    crest, prog,
                ) in st.iter_unpack(ibytes):
                    eid = raw_s[eid_off : eid_off + eid_len]
                    kind = raw_s[kind_off : kind_off + kind_len]
                    sig = raw_s[sig_off : sig_off + sig_len]
                    if r1:
                        if source is None:
                            return None
                        if src_lines is None:
                            src_lines = _split_lines_lf(source)
                        terms = frozenset(_terms("\n".join(src_lines[sl - 1 : el])))
                    elif terms_len:
                        terms = frozenset(raw_s[terms_off : terms_off + terms_len].split("\n"))
                    else:
                        terms = _empty_fs
                    if _append_llm is not None and llm_ok:
                        if 1 <= r0 <= 12:
                            _append_llm(_band_names[r0 - 1])
                        else:
                            llm_ok = False
                    _append_ev(
                        _ev_cls(
                            eid, path, sl, el, kind, _band_names[bid], sig,
                            rtok, stok, atok, crest, prog, ftok, "mid", terms, cel,
                        )
                    )
            else:
                for (
                    sl, el, rtok, stok, atok, ftok,
                    bid, r0, r1, _r2,
                    eid_off, eid_len, kind_off, kind_len,
                    sig_off, sig_len, terms_off, terms_len, cel,
                    crest, prog,
                ) in st.iter_unpack(ibytes):
                    eid = raw[eid_off : eid_off + eid_len].decode("utf-8")
                    kind = raw[kind_off : kind_off + kind_len].decode("utf-8")
                    sig = raw[sig_off : sig_off + sig_len].decode("utf-8")
                    if r1:
                        if source is None:
                            return None
                        if src_lines is None:
                            src_lines = _split_lines_lf(source)
                        terms = frozenset(_terms("\n".join(src_lines[sl - 1 : el])))
                    elif terms_len:
                        terms = frozenset(raw[terms_off : terms_off + terms_len].decode("utf-8").split("\n"))
                    else:
                        terms = _empty_fs
                    if _append_llm is not None and llm_ok:
                        if 1 <= r0 <= 12:
                            _append_llm(_band_names[r0 - 1])
                        else:
                            llm_ok = False
                    _append_ev(
                        _ev_cls(
                            eid, path, sl, el, kind, _band_names[bid], sig,
                            rtok, stok, atok, crest, prog, ftok, "mid", terms, cel,
                        )
                    )
        else:
            for i in range(cnt):
                it = items[i]
                eid = raw[it.event_id_off : it.event_id_off + it.event_id_len].decode("utf-8")
                kind = raw[it.kind_off : it.kind_off + it.kind_len].decode("utf-8")
                sig = raw[it.sig_off : it.sig_off + it.sig_len].decode("utf-8")
                sl = int(it.start_line)
                el = int(it.end_line)
                if it.reserved[1] != 0:
                    if source is None:
                        return None
                    if src_lines is None:
                        src_lines = _split_lines_lf(source)
                    terms = frozenset(_terms("\n".join(src_lines[sl - 1 : el])))
                elif it.terms_len:
                    terms_s = raw[it.terms_off : it.terms_off + it.terms_len].decode("utf-8")
                    terms = frozenset(terms_s.split("\n"))
                else:
                    terms = _empty_fs
                if _append_llm is not None and llm_ok:
                    r0 = it.reserved[0]
                    if 1 <= r0 <= 12:
                        _append_llm(_band_names[r0 - 1])
                    else:
                        llm_ok = False
                _append_ev(
                    _ev_cls(
                        eid, path, sl, el, kind, _band_names[it.band_id], sig,
                        int(it.raw_tokens), int(it.stub_tokens), int(it.addr_tokens),
                        float(it.novelty_crest), float(it.section_progress), int(it.full_tokens), "mid", terms,
                        int(it.container_end_line),
                    )
                )
    except (UnicodeDecodeError, IndexError):
        return None
    if out_llm_bands is not None and llm_list is not None and llm_ok and len(llm_list) == cnt:
        out_llm_bands[path] = tuple(llm_list)
    return tuple(evs)


def _extract_python_skeleton_stage4_native(
    source: str,
    path: str,
    band: str | None,
) -> tuple[SkeletonEvent, ...] | None:
    import ctypes
    from prism._native_loader import (
        PARSE_FLAG_HAS_EXPLICIT_BAND,
        PARSE_FLAG_SKELETON,
        PRISM_OK,
        SE_BAND_TO_ID,
        SKEL_OPT_COMPUTE_TERMS,
        PrismRawPyFileIn,
        PrismSkelBatchOut,
        get_stage4_lib,
        host_py_parse_flags,
        make_prism_bytes,
    )

    lib = get_stage4_lib()
    if lib is None:
        return None
    flags = PARSE_FLAG_SKELETON | host_py_parse_flags()
    exp_band_id = 0
    if band is not None:
        bid = SE_BAND_TO_ID.get(band)
        if bid is None:
            return None
        flags |= PARSE_FLAG_HAS_EXPLICIT_BAND
        exp_band_id = bid
    try:
        pb, pk = make_prism_bytes(path.encode("utf-8"))
        sb, sk = make_prism_bytes(source.encode("utf-8"))
    except UnicodeEncodeError:
        return None
    fin = PrismRawPyFileIn(
        struct_size=ctypes.sizeof(PrismRawPyFileIn),
        flags=flags,
        explicit_band_id=exp_band_id,
        reserved=0,
        path=pb,
        src=sb,
    )
    out = PrismSkelBatchOut(struct_size=ctypes.sizeof(PrismSkelBatchOut))
    try:
        st = lib.prism_extract_python_skeleton_raw(ctypes.byref(fin), SKEL_OPT_COMPUTE_TERMS, ctypes.byref(out))
        if st != PRISM_OK:
            return None
        evs = _materialize_skel_batch(out, path, source=source)
    finally:
        lib.prism_free_skel_batch(ctypes.byref(out))
    _ = (pk, sk)
    return evs


def _extract_python_skeletons_from_fused(
    py_batch: Any,
    py_paths: list[str],
    py_sources: list[str],
    *,
    compute_terms: bool = True,
    want_llm_bands: bool = False,
    out_llm_bands: dict[str, tuple[str, ...]] | None = None,
) -> dict[str, tuple[SkeletonEvent, ...]]:
    import ctypes
    from prism._native_loader import (
        PRISM_OK,
        SKEL_OPT_COMPUTE_TERMS,
        SKEL_OPT_LLM_BAND,
        PrismSkelBatchOut,
        get_stage4_lib,
    )

    _ = py_sources
    lib = get_stage4_lib()
    m = len(py_paths)
    if lib is None or m == 0 or not hasattr(lib, "prism_batch_extract_skeleton"):
        if out_llm_bands is not None and want_llm_bands:
            out_llm_bands.clear()
        return {}
    bsz = ctypes.sizeof(PrismSkelBatchOut)
    out_arr = (PrismSkelBatchOut * m)()
    for i in range(m):
        out_arr[i].struct_size = bsz
    status_arr = (ctypes.c_uint8 * m)()
    opts = (SKEL_OPT_COMPUTE_TERMS if compute_terms else 0) | (SKEL_OPT_LLM_BAND if want_llm_bands else 0)
    try:
        st = lib.prism_batch_extract_skeleton(py_batch, opts, out_arr, status_arr)
        if st != PRISM_OK:
            if want_llm_bands and out_llm_bands is not None:
                out_llm_bands.clear()
            return {}
        res: dict[str, tuple[SkeletonEvent, ...]] = {}
        lmap = out_llm_bands if want_llm_bands else None
        for i in range(m):
            if lmap is not None:
                lmap.pop(py_paths[i], None)
            if status_arr[i] != 0:
                continue
            evs = _materialize_skel_batch(out_arr[i], py_paths[i], out_llm_bands=lmap, source=py_sources[i])
            if evs is not None and len(evs) > 0:
                res[py_paths[i]] = evs
            elif lmap is not None:
                lmap.pop(py_paths[i], None)
    finally:
        lib.prism_free_skel_batches(out_arr, m)
    return res


_ORIG_AST_PARSE = ast.parse
_ORIG_AST_ITER_CHILD_NODES = ast.iter_child_nodes


def extract_python_skeleton(
    source: str,
    path: str,
    *,
    band: str | None = None,
    tree: ast.Module | None = None,
) -> tuple[SkeletonEvent, ...]:
    """One entry per top-level statement of a Python file, plus one per method of each class.

    A file that does not parse becomes a single `path::__file__` entry covering all of it.
    """
    if not source:
        return ()
    evs: tuple[SkeletonEvent, ...] | None = None
    if tree is None and ast.parse is _ORIG_AST_PARSE:
        evs = _extract_python_skeleton_stage4_native(source, path, band)
    if evs is None:
        lines = _split_lines_lf(source)
        if not lines:
            return ()
        if tree is None:
            try:
                tree = ast.parse(source)
            except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
                msg = getattr(exc, "msg", None) or str(exc)
                lineno = getattr(exc, "lineno", None)
                sig = f"(not parsed: {msg} at line {lineno})" if lineno else f"(not parsed: {msg})"
                return (_make_event(path, f"{path}::__file__", "file", 1, len(lines), sig, lines, band),)
        native_evs = _extract_python_skeleton_native(source, path, tree, band) if ast.parse is _ORIG_AST_PARSE else None
        evs = native_evs if native_evs is not None else tuple(_statement_events(tree.body, path, lines, band))
    if not evs:
        lines = _split_lines_lf(source)
        nonblank = [idx for idx, ln in enumerate(lines) if ln.strip()]
        if nonblank:
            first_ln = lines[nonblank[0]].strip()
            return (_make_event(path, f"{path}::__comments__", "doc", nonblank[0] + 1, nonblank[-1] + 1, _clip(first_ln), lines, band),)
    return evs


_POLY_SUFFIX_TO_LANG: dict[str, int] = {
    ".c": 1, ".c++": 1, ".cc": 1, ".cpp": 1, ".cu": 1, ".cuh": 1,
    ".cxx": 1, ".h": 1, ".hh": 1, ".hpp": 1, ".hxx": 1, ".inl": 1,
    ".rs": 2,
    ".cjs": 3, ".js": 3, ".jsx": 3, ".mjs": 3, ".ts": 3, ".tsx": 3,
    ".go": 4,
    ".zig": 5,
    ".md": 6, ".markdown": 6,
}


def _extract_poly_skeleton_native(
    source: str,
    path: str,
    lang_id: int,
    band: str | None,
) -> tuple[SkeletonEvent, ...] | None:
    if not source:
        return ()
    import ctypes
    from prism._native_loader import (
        PARSE_FLAG_HAS_EXPLICIT_BAND,
        PRISM_OK,
        SE_BAND_TO_ID,
        SKEL_OPT_COMPUTE_TERMS,
        PrismPolyFileIn,
        PrismSkelBatchOut,
        get_stage4_lib,
        host_poly_unicode_flags,
        make_prism_bytes,
    )

    lib = get_stage4_lib()
    if lib is None or not hasattr(lib, "prism_extract_poly_skeleton_raw"):
        return None
    flags = host_poly_unicode_flags()
    exp_band_id = 0
    if band is not None:
        bid = SE_BAND_TO_ID.get(band)
        if bid is None:
            return None
        flags |= PARSE_FLAG_HAS_EXPLICIT_BAND
        exp_band_id = bid
    try:
        pb, pk = make_prism_bytes(path.encode("utf-8"))
        sb, sk = make_prism_bytes(source.encode("utf-8"))
    except UnicodeEncodeError:
        return None
    fin = PrismPolyFileIn(
        struct_size=ctypes.sizeof(PrismPolyFileIn),
        flags=flags,
        explicit_band_id=exp_band_id,
        lang_id=lang_id,
        path=pb,
        src=sb,
    )
    out = PrismSkelBatchOut(struct_size=ctypes.sizeof(PrismSkelBatchOut))
    try:
        st = lib.prism_extract_poly_skeleton_raw(ctypes.byref(fin), SKEL_OPT_COMPUTE_TERMS, ctypes.byref(out))
        if st != PRISM_OK:
            return None
        evs = _materialize_skel_batch(out, path, source=source)
    finally:
        lib.prism_free_skel_batch(ctypes.byref(out))
    _ = (pk, sk)
    return evs


def _extract_poly_skeletons_batch(
    poly_items: list[tuple[str, str, int]],
    *,
    compute_terms: bool = True,
    want_llm_bands: bool = False,
    out_llm_bands: dict[str, tuple[str, ...]] | None = None,
) -> dict[str, tuple[SkeletonEvent, ...]]:
    import ctypes
    from prism._native_loader import (
        PRISM_OK,
        SKEL_OPT_COMPUTE_TERMS,
        SKEL_OPT_LLM_BAND,
        PrismSkelBatchOut,
        get_stage4_lib,
        host_poly_unicode_flags,
        pack_poly_files,
    )

    lib = get_stage4_lib()
    if lib is None or not poly_items or not hasattr(lib, "prism_extract_poly_skeleton_raw_batch"):
        if out_llm_bands is not None and want_llm_bands:
            out_llm_bands.clear()
        return {}
    files_arr, keep, ok_idx, fail_idx = pack_poly_files(poly_items, flags=host_poly_unicode_flags())
    m = len(ok_idx)
    if m == 0:
        if out_llm_bands is not None and want_llm_bands:
            out_llm_bands.clear()
        return {}
    bsz = ctypes.sizeof(PrismSkelBatchOut)
    out_arr = (PrismSkelBatchOut * m)()
    for i in range(m):
        out_arr[i].struct_size = bsz
    status_arr = (ctypes.c_uint8 * m)()
    opts = (SKEL_OPT_COMPUTE_TERMS if compute_terms else 0) | (SKEL_OPT_LLM_BAND if want_llm_bands else 0)
    lmap = out_llm_bands if want_llm_bands else None
    try:
        st = lib.prism_extract_poly_skeleton_raw_batch(files_arr, m, opts, out_arr, status_arr)
        _ = keep
        if st != PRISM_OK:
            if lmap is not None:
                lmap.clear()
            return {}
        if lmap is not None:
            for fi in fail_idx:
                lmap.pop(poly_items[fi][0], None)
            for i in range(m):
                lmap.pop(poly_items[ok_idx[i]][0], None)
        res: dict[str, tuple[SkeletonEvent, ...]] = {}
        for i in range(m):
            p = poly_items[ok_idx[i]][0]
            if status_arr[i] != 0:
                res.pop(p, None)
                if lmap is not None:
                    lmap.pop(p, None)
                continue
            evs = _materialize_skel_batch(out_arr[i], p, out_llm_bands=lmap, source=poly_items[ok_idx[i]][1])
            if evs is not None:
                res[p] = evs
            else:
                res.pop(p, None)
                if lmap is not None:
                    lmap.pop(p, None)
    finally:
        lib.prism_free_skel_batches(out_arr, m)
    return res


def extract_markdown_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """One entry per Markdown section (`#` to `###`, ignoring fenced code), plus any text before the first."""
    evs = _extract_poly_skeleton_native(source, path, 6, band)
    if evs is not None:
        return evs
    return _py_extract_markdown_skeleton(source, path, band=band)


def extract_ts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract top-level imports, module doc, functions, components, classes, interfaces & types from TS/TSX/JS/JSX."""
    evs = _extract_poly_skeleton_native(source, path, 3, band)
    if evs is not None:
        return evs
    return _py_extract_ts_skeleton(source, path, band=band)


def extract_rust_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract top-level Rust functions, structs, enums, traits, impls (with their methods) & constants."""
    evs = _extract_poly_skeleton_native(source, path, 2, band)
    if evs is not None:
        return evs
    return _py_extract_rust_skeleton(source, path, band=band)


def extract_cpp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract C/C++ declarations with exact 1-based line spans."""
    evs = _extract_poly_skeleton_native(source, path, 1, band)
    if evs is not None:
        return evs
    return _py_extract_cpp_skeleton(source, path, band=band)


def extract_go_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract Go package/imports, functions, receiver methods, types (single and grouped), consts and vars."""
    evs = _extract_poly_skeleton_native(source, path, 4, band)
    if evs is not None:
        return evs
    return _py_extract_go_skeleton(source, path, band=band)


def extract_zig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract Zig functions, `test` blocks, container types (with their methods), constants and variables."""
    evs = _extract_poly_skeleton_native(source, path, 5, band)
    if evs is not None:
        return evs
    return _py_extract_zig_skeleton(source, path, band=band)



# Bind all 1,246 lazy polyglot extractors directly into module scope
# (preserves dir(), hasattr(), direct imports, and monkeypatch.setattr).
_MOD_GLOBALS = globals()
for _export_name, (_mod_name, _fn_name) in LANG_WRAPPERS.items():
    _MOD_GLOBALS[_export_name] = make_lazy_extractor(_export_name, _mod_name, _fn_name)
del _export_name, _mod_name, _fn_name


# These read letters outside A to Z themselves, some of them in their keywords
KNOWS_OTHER_LETTERS = frozenset({
    "extract_bsl_onescript_skeleton",
    "extract_catala_concerto_ergo_skeleton",
    "extract_dhall_skeleton",
    "extract_fennel_skeleton",
    "extract_python_skeleton",
    "extract_wenyan_nadeshiko_kumir_skeleton",
})


def extract_skeleton(
    source: str,
    path: str,
    *,
    band: str | None = None,
    tree: ast.Module | None = None,
) -> tuple[SkeletonEvent, ...]:
    """Entries of a supported source or Markdown file, by its suffix; other files have none."""
    if source.startswith("\ufeff"):
        source = source.lstrip("\ufeff")
    fn_name = resolve_extractor_name(path, source)
    if fn_name is None:
        return ()
    fn = _MOD_GLOBALS.get(fn_name)
    if fn is None:
        return ()
    if tree is not None and fn is extract_python_skeleton:
        return extract_python_skeleton(source, path, band=band, tree=tree)
    if source.isascii() or fn_name in KNOWS_OTHER_LETTERS:
        return fn(source, path, band=band)
    return extract_with_plain_names(fn, source, path, band)



extract_file_skeleton = extract_skeleton


_CALL_EDGE_DECL_RX = re.compile(
    r"^\s*(?:(?:export|pub|async|static|inline)\s+)*(?:def|class|function|fn|struct)\s+([^\W\d]\w*)"
)


_FILE_IDENT_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]+")
_CALLABLE_IN_VB = ("func", "function", "method")
_PATH_PART_SPLIT_RX = re.compile(r"[-.]+")


def _strip_line_comments_for_edges(
    line: str, is_py: bool, in_block_comment: bool = False
) -> tuple[str, bool]:
    """Strip `#` (Python) or `//` / `/* ... */` (C-like) comments outside string literals."""
    if is_py:
        s = line.lstrip()
        if not s or s.startswith("#"):
            return "", False
        out: list[str] = []
        quote: str | None = None
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            if quote is not None:
                out.append(ch)
                if ch == "\\" and i + 1 < n:
                    out.append(line[i + 1])
                    i += 2
                    continue
                if ch == quote:
                    quote = None
                i += 1
                continue
            if ch in ("'", '"'):
                quote = ch
                out.append(ch)
                i += 1
                continue
            if ch == "#":
                break
            out.append(ch)
            i += 1
        return "".join(out), False

    out = []
    i = 0
    n = len(line)
    quote = None
    in_blk = in_block_comment
    while i < n:
        if in_blk:
            end_blk = line.find("*/", i)
            if end_blk == -1:
                return "".join(out), True
            in_blk = False
            out.append(" ")
            i = end_blk + 2
            continue
        ch = line[i]
        if quote is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(line[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n:
            nxt = line[i + 1]
            if nxt == "/":
                break
            if nxt == "*":
                in_blk = True
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out), in_blk


def extract_call_edges(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
    *,
    directed: bool = False,
) -> dict[str, tuple[str, ...]]:
    """Build intra-slice 1-hop reference/caller graph (`event_id -> connected event_ids`) without an LLM.

    When ``directed=False`` (default), returns the symmetric 1-hop neighbor graph used by
    reverb halos and backward demand passes. When ``directed=True``, emits strictly directed
    caller -> callee reference edges (``ev.event_id -> referenced_target``) for causal
    group-delay ordering and acoustic waveguide polarity.
    """
    # O(1)-indexed lookup buckets keep extraction strictly linear O(N) even when thousands
    # of classes across files share a method name (e.g. `to_dict`, `render`, `hit`).
    sym_nonmethods: dict[str, list[tuple[str, str, bool]]] = {}
    sym_by_path_nonmethod: dict[tuple[str, str], list[tuple[str, str, bool]]] = {}
    sym_methods_all: dict[str, list[tuple[str, str, str, bool]]] = {}
    sym_by_path_cls: dict[tuple[str, str, str], list[tuple[str, str, str, bool]]] = {}
    sym_by_path_methods: dict[tuple[str, str], list[tuple[str, str, str, bool]]] = {}
    sym_by_cls_leaf: dict[tuple[str, str], list[tuple[str, str, str, bool]]] = {}
    all_syms: set[str] = set()
    languages = {path: language_of(path, src) for path, src in sources_by_path.items() if src}

    for ev in events:
        if "::" not in ev.event_id or ev.kind in ("doc", "imports", "block"):
            continue
        raw_sym = name_in_code(ev)
        if raw_sym == "module.exports" and ev.kind != "method":  # each CommonJS file writes it, and none calls another's
            continue
        short_sym = raw_sym.rsplit(".", 1)[-1]
        owner_cls = raw_sym.rsplit(".", 1)[0] if "." in raw_sym else ""
        # Treat Python single-underscore AND name-mangled `__x` (non-dunder) as private
        is_private = short_sym.startswith("_") and not (
            short_sym.startswith("__") and short_sym.endswith("__")
        )
        names: Iterable[str] = {raw_sym, short_sym}
        if languages.get(ev.path) == "powershell":
            names, owner_cls = names_in_powershell(ev.kind, short_sym), type_in_powershell(owner_cls)
        for sym in names:
            if len(sym) >= (3 if sym.isascii() else 2) and sym not in (
                "imports", "__all__", "__doc__", "__main__", "__file__", "__init__",
                "extern_c", "anonymous_namespace", "_fields", "static_assert", "using",
            ):
                all_syms.add(sym)
                if owner_cls and sym != raw_sym:
                    m_entry = (ev.event_id, ev.path, owner_cls, is_private)
                    sym_methods_all.setdefault(sym, []).append(m_entry)
                    sym_by_path_cls.setdefault((sym, ev.path, owner_cls), []).append(m_entry)
                    sym_by_path_methods.setdefault((sym, ev.path), []).append(m_entry)
                    cls_leaf = owner_cls.rsplit(".", 1)[-1]
                    sym_by_cls_leaf.setdefault((sym, cls_leaf), []).append(m_entry)
                    if owner_cls != cls_leaf:
                        sym_by_cls_leaf.setdefault((sym, owner_cls), []).append(m_entry)
                else:
                    nm_entry = (ev.event_id, ev.path, is_private)
                    sym_nonmethods.setdefault(sym, []).append(nm_entry)
                    sym_by_path_nonmethod.setdefault((sym, ev.path), []).append(nm_entry)

    if not all_syms:
        return {}
    with_signs = names_with_signs(all_syms)
    powershell = {path: PowerShellFile(sources_by_path[path], path) for path, lang in languages.items() if lang == "powershell"}
    ps_scoped_spans: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for ev in events:
        if ev.path in powershell and ev.kind in ("func", "method", "class"):
            ps_scoped_spans[ev.path].append((ev.start_line, ev.container_end_line or ev.end_line))
    ps_file_sets = {path: pf.file_names_set(ps_scoped_spans.get(path, ())) for path, pf in powershell.items()}
    # To VB `gettotal` is `GetTotal`: how its functions are spelled, and which lines call one in whatever case
    spellings: dict[str, set[str]] = defaultdict(set)
    for ev in events:
        if ev.kind in _CALLABLE_IN_VB and languages.get(ev.path) == "vb":
            sym = name_in_code(ev).rsplit(".", 1)[-1]
            if sym in all_syms:
                spellings[in_one_case(sym)].add(sym)
    calls_at: dict[str, list[tuple[int, str, bool]]] = {}
    for path, lang in languages.items():
        if lang == "vb":
            code = without_comments_and_strings(sources_by_path[path], path) or ""
            calls_at[path] = [call for call in calls_in_one_case(code, lang) if call[1] in spellings]

    lines_by_path: dict[str, list[str]] = {
        path: split_source_lines(src) for path, src in sources_by_path.items() if src
    }
    file_idents_by_path: dict[str, set[str]] = {}
    for path, src in sources_by_path.items():
        if not src:
            continue
        idents = names_in(src, _FILE_IDENT_RX)
        if not src.isascii() and path.lower().endswith((".py", ".pyi", ".pyw")):
            from unicodedata import normalize
            file_idents_by_path[path] = {t if t.isascii() else normalize("NFKC", t) for t in idents}
        else:
            file_idents_by_path[path] = set(idents)
    # Derive importable module reference keys (supports pkg/__init__.py, pkg/index.ts, io.py, date-utils.ts)
    mod_keys_by_path: dict[str, tuple[str, ...]] = {}
    for path in sources_by_path:
        p_obj = Path(path.replace("\\", "/"))
        stem = p_obj.stem
        keys: list[str] = []
        if stem in ("__init__", "index", "mod") and p_obj.parent.name:
            keys.append(p_obj.parent.name)
        elif stem:
            keys.append(stem)
            for part in _PATH_PART_SPLIT_RX.split(stem):
                if len(part) >= 2 and part not in keys:
                    keys.append(part)
        mod_keys_by_path[path] = tuple(keys)

    def _private_allowed(t_path: str, ev_path: str, caller_file_idents: set[str]) -> bool:
        if t_path == ev_path:
            return True
        keys = mod_keys_by_path.get(t_path, ())
        return bool(keys) and any(k in caller_file_idents for k in keys)

    adj: dict[str, set[str]] = {ev.event_id: set() for ev in events}
    for ev in events:
        file_lines = lines_by_path.get(ev.path)
        if not file_lines:
            continue
        own_raw = name_in_code(ev)
        own_short = own_raw.rsplit(".", 1)[-1]
        if own_short == "__all__" or own_raw.startswith("__all__"):
            continue
        own_cls = own_raw.rsplit(".", 1)[0] if "." in own_raw else ""
        own_syms = {s for s in (own_raw, own_short) if s}
        # `Write-Log` or `Function:LastRow` in another file is another function. A class can be in two: `Partial Class Form1`
        own_is_itself = own_short in with_signs or (ev.kind != "class" and f":{own_raw}" in ev.event_id.rsplit("::", 1)[-1])
        ps_file = powershell.get(ev.path)
        ev_lines = file_lines[ev.start_line - 1 : ev.end_line] if ps_file is None else []
        is_py_ev = ev.path.lower().endswith((".py", ".pyi", ".pyw"))
        ev_with_signs = with_signs if (with_signs and has_signed_names(ev.path)) else ()
        # Strip own declared symbol from its declaration line(s) and strip comments so
        # two unrelated `def main()` functions or `// hit();` comments never fabricate call edges.
        tokens: set[str] = set()
        in_blk = False
        for ln in ev_lines:
            code_ln, in_blk = _strip_line_comments_for_edges(ln, is_py_ev, in_blk)
            if not code_ln:
                continue
            raw_toks = names_in(code_ln, _WORD_RX, ev_with_signs)
            if is_py_ev and not code_ln.isascii():
                from unicodedata import normalize
                ln_toks = {t if t.isascii() else normalize("NFKC", t) for t in raw_toks}
            else:
                ln_toks = set(raw_toks)
            if own_short and own_short in ln_toks:
                m_decl = _CALL_EDGE_DECL_RX.match(code_ln)
                # An accent of its own, as in `e` + U+0301, ends `\w`: read the full word at the declaration site
                declared = False
                if m_decl is not None:
                    decl_name = m_decl.group(1)
                    if is_py_ev and not decl_name.isascii():  # to Python `ｆｏｏ` is `foo`
                        from unicodedata import normalize
                        decl_name = normalize("NFKC", decl_name)
                    if decl_name == own_short:
                        declared = True
                    elif not own_short.isascii():
                        m_full = _any_word_rx().match(code_ln, m_decl.start(1))
                        if m_full is not None:
                            full_name = m_full.group(0)
                            if is_py_ev and not full_name.isascii():
                                from unicodedata import normalize
                                full_name = normalize("NFKC", full_name)
                            declared = full_name == own_short
                if declared or own_is_itself:
                    ln_toks -= own_syms
            tokens |= ln_toks
        if ps_file is not None:
            own_cls = type_in_powershell(own_cls)
            used = ps_file.used_in(ev.start_line, ev.end_line, ev.kind, key_name=own_short) - set(
                () if own_cls else names_in_powershell(ev.kind, own_short)
            )
            # A variable that the file sets at script scope is its own, not one of another file
            file_own = ps_file_sets.get(ev.path, ())
            tokens = {name for name in used if name not in file_own or (name, ev.path) in sym_by_path_nonmethod}
        calls = calls_at.get(ev.path, [])
        span_calls = calls[bisect_left(calls, (ev.start_line, "", False)) : bisect_left(calls, (ev.end_line + 1, "", False))]
        unqualified = {name for _line, name, qualified in span_calls if not qualified}
        qualified_names = {name for _line, name, qualified in span_calls if qualified}
        for called in unqualified:
            spelled = spellings[called]
            here = {s for s in spelled if (s, ev.path) in sym_by_path_nonmethod or (s, ev.path) in sym_by_path_methods}
            tokens -= spelled
            if called != in_one_case(own_short):  # otherwise it calls itself
                tokens |= here or spelled
        for called in qualified_names:
            spelled = spellings[called]
            here = {s for s in spelled if (s, ev.path) in sym_by_path_nonmethod or (s, ev.path) in sym_by_path_methods}
            other = spelled - here
            tokens |= other or spelled
        caller_file_idents = file_idents_by_path.get(ev.path, set())

        for tok in tokens:
            if tok not in all_syms:
                continue

            # 1) Same-class method resolution FIRST (so `def run()` never shadows `self.run()` inside `Foo`)
            matched_same_cls = False
            if own_cls:
                cls_hits = [
                    m for m in sym_by_path_cls.get((tok, ev.path, own_cls), ())
                    if m[0] != ev.event_id
                ]
                if cls_hits:
                    matched_same_cls = True
                    for tid, _tp, _tc, _tpriv in cls_hits:
                        adj[ev.event_id].add(tid)
                        if not directed:
                            adj[tid].add(ev.event_id)

            # 2) Non-method targets (same-file defs excluding self shadow cross-file defs)
            if not matched_same_cls:
                same_nm = [
                    t for t in sym_by_path_nonmethod.get((tok, ev.path), ())
                    if t[0] != ev.event_id
                ]
                nm_cands = same_nm if same_nm else sym_nonmethods.get(tok, ())
                for tid, t_path, t_priv in nm_cands:
                    if tid == ev.event_id:
                        continue
                    if t_priv and not _private_allowed(t_path, ev.path, caller_file_idents):
                        continue
                    adj[ev.event_id].add(tid)
                    if not directed:
                        adj[tid].add(ev.event_id)

            # 3) Method targets via O(1) class-indexed lookup (strictly O(N), zero O(N^2) scans!)
            all_meth = sym_methods_all.get(tok)
            if not all_meth:
                continue
            if len(all_meth) == 1:
                tid, t_path, _tc, t_priv = all_meth[0]
                if tid != ev.event_id and (not t_priv or _private_allowed(t_path, ev.path, caller_file_idents)):
                    adj[ev.event_id].add(tid)
                    if not directed:
                        adj[tid].add(ev.event_id)
                continue

            # Multiple classes define method `tok`: resolve ONLY via explicitly referenced classes
            # (or same-file unique method when no external class defining `tok` is mentioned).
            explicit_hits: list[tuple[str, str, str, bool]] = []
            for t_word in tokens:
                hits = sym_by_cls_leaf.get((tok, t_word))
                if hits:
                    explicit_hits.extend(hits)
            if explicit_hits:
                for tid, t_path, _tc, t_priv in explicit_hits:
                    if tid == ev.event_id:
                        continue
                    if t_priv and not _private_allowed(t_path, ev.path, caller_file_idents):
                        continue
                    adj[ev.event_id].add(tid)
                    if not directed:
                        adj[tid].add(ev.event_id)
            elif not matched_same_cls:
                local_meth = [
                    m for m in sym_by_path_methods.get((tok, ev.path), ())
                    if m[0] != ev.event_id
                ]
                if len(local_meth) == 1:
                    tid, t_path, _tc, t_priv = local_meth[0]
                    if not t_priv or _private_allowed(t_path, ev.path, caller_file_idents):
                        adj[ev.event_id].add(tid)
                        if not directed:
                            adj[tid].add(ev.event_id)

    return {k: tuple(sorted(v)) for k, v in adj.items() if v}


_AT_LINE_RX = re.compile(r"@L\d+")
_SEAM_LANG_FAMILIES: Mapping[str, str] = MappingProxyType(
    {
        ".py": "python", ".pyi": "python", ".pyw": "python",
        ".js": "js_ts", ".jsx": "js_ts", ".mjs": "js_ts", ".cjs": "js_ts",
        ".ts": "js_ts", ".tsx": "js_ts", ".mts": "js_ts", ".cts": "js_ts",
        ".c": "c_cpp", ".h": "c_cpp", ".cc": "c_cpp", ".cpp": "c_cpp", ".cxx": "c_cpp", ".hh": "c_cpp", ".hpp": "c_cpp",
        ".ps1": "powershell", ".psm1": "powershell", ".psd1": "powershell",
        ".bas": "vb6", ".cls": "vb6", ".frm": "vb6", ".ctl": "vb6", ".vba": "vb6",
        ".rs": "rust", ".go": "go", ".java": "java", ".kt": "kotlin", ".swift": "swift", ".rb": "ruby", ".cs": "csharp",
    }
)


def _seam_short_name(ev: Any) -> str:
    eid = str(ev.event_id)
    fp = str(getattr(ev, "path", "") or "")
    if fp and eid.startswith(f"{fp}#"):
        return _AT_LINE_RX.sub("", eid[len(fp) + 1 :])
    if "::" in eid:
        return _AT_LINE_RX.sub("", eid.rsplit("::", 1)[1])
    return _AT_LINE_RX.sub("", eid.rsplit("#", 1)[-1])  # a Markdown heading: README.md#install


def _seam_lang_family(path: str) -> str:
    ext = Path(path).suffix.lower()
    return _SEAM_LANG_FAMILIES.get(ext, ext)


def _resolve_py_rel_module(caller_path: str, module: str | None, level: int) -> str:
    """Resolve a Python import module name (relative or absolute) cleanly for both relative and absolute paths."""
    mod = module or ""
    if level <= 0:
        return mod.replace(".", "/")
    parent = PurePosixPath(caller_path.replace("\\", "/")).parent
    up = max(0, level - 1)
    for _ in range(up):
        parent = parent.parent
    if mod:
        target = parent.joinpath(*mod.split("."))
    else:
        target = parent
    s = target.as_posix()
    return "" if s == "." else s


def _match_py_corpus_path(
    rel_prefix: str,
    sorted_known_paths: Sequence[str],
    known_paths_set: set[str],
    *,
    is_relative: bool = False,
    top_root: str = "",
) -> str | None:
    """Resolve a module prefix against corpus paths with Python package (`__init__.py`) precedence."""
    if not rel_prefix:
        return None
    # Python gives packages (`pkg/__init__.py`) precedence over sibling module files (`pkg.py`), and `.py` over `.pyw`!
    cand_init = rel_prefix + "/__init__.py"
    cand_py = rel_prefix + ".py"
    cands = (cand_init, cand_init + "w", cand_py, cand_py + "w")
    for cand in cands:
        if cand in known_paths_set:
            return cand
    # Only fall back to suffix matching when non-stdlib (prevents `import json` matching `vendor/json.py`)
    if not is_relative and top_root and top_root in sys.stdlib_module_names:
        return None
    if cand_py.startswith("/"):
        return None
    for cand in cands:
        for kp in sorted_known_paths:
            if kp.endswith("/" + cand) or kp == cand:
                return kp
    return None


def _apply_py_import_node(
    nd: ast.Import | ast.ImportFrom,
    caller_path: str,
    sorted_known_paths: Sequence[str],
    known_paths_set: set[str],
    mod_aliases: dict[str, str],
    sym_aliases: dict[str, tuple[str, str]],
    ext_mods: dict[str, str],
    ext_syms: dict[str, str],
    shadowed: set[str] | None = None,
) -> None:
    """Apply a single Python Import/ImportFrom statement in forward execution order."""
    if isinstance(nd, ast.Import):
        for alias in nd.names:
            top_root = alias.name.split(".", 1)[0]
            local_key = alias.asname if alias.asname else alias.name
            bound_root = alias.asname if alias.asname else top_root
            if shadowed is not None:
                shadowed.discard(bound_root)
                shadowed.discard(local_key)
            matched = _match_py_corpus_path(
                alias.name.replace(".", "/"),
                sorted_known_paths,
                known_paths_set,
                is_relative=False,
                top_root=top_root,
            )
            mod_aliases.pop(local_key, None)
            sym_aliases.pop(local_key, None)
            ext_mods.pop(local_key, None)
            ext_syms.pop(local_key, None)
            if matched:
                mod_aliases[local_key] = matched
            else:
                ext_mods[local_key] = alias.name
    elif isinstance(nd, ast.ImportFrom):
        is_rel = nd.level > 0
        top_root = (nd.module or "").split(".", 1)[0] if not is_rel else ""
        prefix = _resolve_py_rel_module(caller_path, nd.module, nd.level)
        mod_path = _match_py_corpus_path(
            prefix, sorted_known_paths, known_paths_set, is_relative=is_rel, top_root=top_root
        )
        ext_base = nd.module or ("." * nd.level)
        for alias in nd.names:
            if alias.name == "*":
                continue
            local_name = alias.asname or alias.name
            if shadowed is not None:
                shadowed.discard(local_name)
            mod_aliases.pop(local_name, None)
            sym_aliases.pop(local_name, None)
            ext_mods.pop(local_name, None)
            ext_syms.pop(local_name, None)
            sub_prefix = f"{prefix}/{alias.name}" if prefix else alias.name
            sub_root = top_root or alias.name
            sub_mod = _match_py_corpus_path(
                sub_prefix, sorted_known_paths, known_paths_set, is_relative=is_rel, top_root=sub_root
            )
            if sub_mod:
                mod_aliases[local_name] = sub_mod
            if mod_path:
                # Keep symbol alias too when `pkg/__init__.py` defines `hit` alongside `pkg/hit.py`!
                sym_aliases[local_name] = (mod_path, alias.name)
            if not sub_mod and not mod_path:
                ext_target = f"{ext_base}.{alias.name}" if ext_base and not ext_base.endswith(".") else f"{ext_base}{alias.name}"
                ext_syms[local_name] = ext_target
                ext_mods[local_name] = ext_target


def _collect_py_block_imports(stmts: Sequence[ast.stmt]) -> list[ast.Import | ast.ImportFrom]:
    """Collect module/class-level Import/ImportFrom nodes in forward order across If/Try/With blocks,
    never descending into FunctionDef, AsyncFunctionDef, or ClassDef."""
    out: list[ast.Import | ast.ImportFrom] = []
    stk: list[ast.stmt] = list(reversed(stmts))
    while stk:
        st = stk.pop()
        if isinstance(st, (ast.Import, ast.ImportFrom)):
            out.append(st)
        elif isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        elif isinstance(st, ast.If):
            stk.extend(reversed(st.orelse))
            stk.extend(reversed(st.body))
        elif isinstance(st, ast.Try):
            stk.extend(reversed(st.finalbody))
            stk.extend(reversed(st.orelse))
            for h in reversed(st.handlers):
                stk.extend(reversed(h.body))
            stk.extend(reversed(st.body))
        elif isinstance(st, (ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)):
            stk.extend(reversed(st.body))
            if hasattr(st, "orelse") and st.orelse:
                stk.extend(reversed(st.orelse))
    return out


def _extract_py_imports_from_nodes(
    nodes: Sequence[ast.AST],
    caller_path: str,
    sorted_known_paths: Sequence[str],
    known_paths_set: set[str],
) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    """Collect module aliases (including dotted `import pkg.b`) and imported symbol aliases deterministically."""
    mod_aliases: dict[str, str] = {}
    sym_aliases: dict[str, tuple[str, str]] = {}
    ext_mods: dict[str, str] = {}
    ext_syms: dict[str, str] = {}
    for nd in nodes:
        if isinstance(nd, (ast.Import, ast.ImportFrom)):
            _apply_py_import_node(
                nd, caller_path, sorted_known_paths, known_paths_set,
                mod_aliases, sym_aliases, ext_mods, ext_syms,
            )
    return mod_aliases, sym_aliases


def _attr_chain(node: ast.AST) -> list[str] | None:
    """Extract dotted identifier chain `[a, b, c]` from `a.b.c`, or None if non-identifier receiver."""
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        parts.reverse()
        return parts
    return None


def _fn_param_names(fn_node: ast.AST) -> set[str]:
    if not isinstance(fn_node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        return set()
    args = fn_node.args
    names = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    if args.vararg is not None:
        names.add(args.vararg.arg)
    if args.kwarg is not None:
        names.add(args.kwarg.arg)
    return names


def _extract_store_names(target: ast.AST) -> set[str]:
    """Extract all identifier names bound by an assignment / comprehension / with target."""
    out: set[str] = set()
    stk: list[ast.AST] = [target]
    while stk:
        nd = stk.pop()
        if isinstance(nd, ast.Name):
            out.add(nd.id)
        elif isinstance(nd, (ast.Tuple, ast.List)):
            stk.extend(nd.elts)
        elif isinstance(nd, ast.Starred):
            stk.append(nd.value)
    return out


def _extract_ast_seam_edges_stage4_native(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
    sorted_known_paths: Sequence[str],
    py_events_by_path: Mapping[str, list[SkeletonEvent]],
    callable_kinds: frozenset[str],
) -> tuple[dict[str, list[tuple[str, str]]], dict[str, list[tuple[str, str]]], list[SkeletonEvent], list[str]] | None:
    import ctypes
    from prism._native_loader import (
        PARSE_FLAG_NOT_IN_CORPUS,
        PARSE_FLAG_SKIP_PARSE,
        PRISM_OK,
        PrismBytes,
        PrismRawPyFileIn,
        PrismSeamEdgeBatchOut,
        PrismSeamEventIn,
        get_stage4_lib,
        host_py_parse_flags,
        make_prism_bytes,
    )

    lib = get_stage4_lib()
    if lib is None or not py_events_by_path:
        return None
    corpus_paths_set = set(sorted_known_paths)
    all_paths = list(sorted_known_paths)
    path_to_idx = {p: i for i, p in enumerate(all_paths)}
    for ev in events:
        if ev.path not in path_to_idx:
            path_to_idx[ev.path] = len(all_paths)
            all_paths.append(ev.path)

    file_count = len(all_paths)
    raw_sz = ctypes.sizeof(PrismRawPyFileIn)
    host_flags = host_py_parse_flags()
    files_arr = (PrismRawPyFileIn * file_count)()
    keep: list[Any] = []
    fallback_py_events: list[SkeletonEvent] = []
    valid_py_fallbacks: list[str] = []
    try:
        for fi, path in enumerate(all_paths):
            pb, pk = make_prism_bytes(path.encode("utf-8"))
            keep.append(pk)
            if path not in corpus_paths_set:
                files_arr[fi] = PrismRawPyFileIn(
                    struct_size=raw_sz,
                    flags=PARSE_FLAG_NOT_IN_CORPUS,
                    explicit_band_id=0,
                    reserved=0,
                    path=pb,
                    src=PrismBytes(ptr=None, len=0),
                )
            elif path in py_events_by_path:
                src = sources_by_path.get(path, "")
                sb, sk = make_prism_bytes(src.encode("utf-8"))
                keep.append(sk)
                files_arr[fi] = PrismRawPyFileIn(
                    struct_size=raw_sz, flags=host_flags, explicit_band_id=0, reserved=0, path=pb, src=sb
                )
            else:
                files_arr[fi] = PrismRawPyFileIn(
                    struct_size=raw_sz,
                    flags=PARSE_FLAG_SKIP_PARSE,
                    explicit_band_id=0,
                    reserved=0,
                    path=pb,
                    src=PrismBytes(ptr=None, len=0),
                )

        ev_list = list(events)
        ev_arr = (PrismSeamEventIn * len(ev_list))()
        for ei, ev in enumerate(ev_list):
            eb, ek = make_prism_bytes(ev.event_id.encode("utf-8"))
            sb, sk = make_prism_bytes(_seam_short_name(ev).encode("utf-8"))
            ev_arr[ei] = PrismSeamEventIn(
                file_index=path_to_idx[ev.path],
                start_line=int(ev.start_line),
                end_line=int(ev.end_line),
                is_callable=1 if ev.kind in callable_kinds else 0,
                is_class=1 if ev.kind == "class" else 0,
                event_id=eb,
                short_name=sb,
            )
            keep.append(ek)
            keep.append(sk)

        stdlib_names = sorted(sys.stdlib_module_names)
        std_arr = (PrismBytes * len(stdlib_names))()
        for si, sn in enumerate(stdlib_names):
            sb, sk = make_prism_bytes(sn.encode("utf-8"))
            std_arr[si] = sb
            keep.append(sk)
    except UnicodeEncodeError:
        return None

    status_arr = (ctypes.c_uint8 * file_count)()
    out = PrismSeamEdgeBatchOut(struct_size=ctypes.sizeof(PrismSeamEdgeBatchOut))
    try:
        st = lib.prism_extract_ast_seam_edges_raw(
            files_arr, file_count, ev_arr, len(ev_list), std_arr, len(stdlib_names), ctypes.byref(out), status_arr
        )
        if st != PRISM_OK:
            return None

        # Check per-file fallback statuses BEFORE returning!
        for fi, path in enumerate(all_paths):
            if status_arr[fi] != 0 and path in py_events_by_path:
                src = sources_by_path.get(path, "")
                try:
                    ast.parse(src)
                except (SyntaxError, RecursionError, ValueError, MemoryError):
                    fallback_py_events.extend(py_events_by_path[path])
                else:
                    # Valid Python that Stage 4 couldn't parse: caller must handle via pure-Python AST (never regex ref_call).
                    valid_py_fallbacks.append(path)

        out_edges: dict[str, list[tuple[str, str]]] = defaultdict(list)
        in_edges: dict[str, list[tuple[str, str]]] = defaultdict(list)
        sb = out.str_buf
        for i in range(out.count):
            it = out.items[i]
            src_id = ev_list[it.src_ev_idx].event_id
            dst_id = ev_list[it.dst_ev_idx].event_id
            reason = ctypes.string_at(sb + it.reason_off, it.reason_len).decode("utf-8")
            out_edges[src_id].append((dst_id, reason))
            in_edges[dst_id].append((src_id, f"caller:{src_id.rsplit('::', 1)[-1]}"))
    finally:
        lib.prism_free_seam_batch(ctypes.byref(out))
    return out_edges, in_edges, fallback_py_events, valid_py_fallbacks


def _extract_ast_seam_edges_native(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
    sorted_known_paths: Sequence[str],
    py_events_by_path: Mapping[str, list[SkeletonEvent]],
    non_py_events: list[SkeletonEvent],
    callable_kinds: frozenset[str],
) -> tuple[dict[str, list[tuple[str, str]]], dict[str, list[tuple[str, str]]], list[SkeletonEvent]] | None:
    import ctypes
    from prism._ast_tape import build_ast_tape
    from prism._native_loader import (
        PRISM_OK,
        TAPE_F_NOT_IN_CORPUS,
        PrismAstTape,
        PrismBytes,
        PrismSeamEdgeBatchOut,
        PrismSeamEventIn,
        get_stage3_lib,
        make_prism_bytes,
        stage3_tape_enabled,
    )

    if not stage3_tape_enabled():
        return None
    lib = get_stage3_lib()
    if lib is None or not py_events_by_path:
        return None
    corpus_paths_set = set(sorted_known_paths)
    all_paths = list(sorted_known_paths)
    path_to_idx = {p: i for i, p in enumerate(all_paths)}
    # Ensure every event's path has a slot in tapes[] (flagged NOT_IN_CORPUS so import matching stays scoped to sources_by_path).
    for ev in events:
        if ev.path not in path_to_idx:
            path_to_idx[ev.path] = len(all_paths)
            all_paths.append(ev.path)

    file_count = len(all_paths)
    tapes_arr = (PrismAstTape * file_count)()
    keep: list[Any] = []
    fallback_py_events: list[SkeletonEvent] = []
    tape_sz = ctypes.sizeof(PrismAstTape)
    try:
        for fi, path in enumerate(all_paths):
            in_corpus = path in corpus_paths_set
            p_evs = py_events_by_path.get(path)
            if not in_corpus:
                pb, pk = make_prism_bytes(path.encode("utf-8"))
                tapes_arr[fi] = PrismAstTape(struct_size=tape_sz, flags=TAPE_F_NOT_IN_CORPUS, path=pb)
                keep.append(pk)
            elif p_evs is not None:
                src = sources_by_path.get(path, "")
                try:
                    tree = ast.parse(src)
                except (SyntaxError, RecursionError, ValueError, MemoryError):
                    fallback_py_events.extend(p_evs)
                    pb, pk = make_prism_bytes(path.encode("utf-8"))
                    tapes_arr[fi] = PrismAstTape(struct_size=tape_sz, path=pb)
                    keep.append(pk)
                    continue
                b = build_ast_tape(path, src, tree)
                if b is None:
                    # `ast.parse` succeeded; fall back to pure-Python AST seam extraction (never regex `ref_call`).
                    return None
                else:
                    tapes_arr[fi] = b.tape
                    keep.append(b)
            else:
                pb, pk = make_prism_bytes(path.encode("utf-8"))
                tapes_arr[fi] = PrismAstTape(struct_size=tape_sz, path=pb)
                keep.append(pk)

        ev_list = list(events)
        ev_arr = (PrismSeamEventIn * len(ev_list))()
        for ei, ev in enumerate(ev_list):
            eb, ek = make_prism_bytes(ev.event_id.encode("utf-8"))
            sb, sk = make_prism_bytes(_seam_short_name(ev).encode("utf-8"))
            ev_arr[ei] = PrismSeamEventIn(
                file_index=path_to_idx[ev.path],
                start_line=int(ev.start_line),
                end_line=int(ev.end_line),
                is_callable=1 if ev.kind in callable_kinds else 0,
                is_class=1 if ev.kind == "class" else 0,
                event_id=eb,
                short_name=sb,
            )
            keep.append(ek)
            keep.append(sk)

        stdlib_names = sorted(sys.stdlib_module_names)
        std_arr = (PrismBytes * len(stdlib_names))()
        for si, sn in enumerate(stdlib_names):
            sb, sk = make_prism_bytes(sn.encode("utf-8"))
            std_arr[si] = sb
            keep.append(sk)
    except UnicodeEncodeError:
        return None

    out = PrismSeamEdgeBatchOut(struct_size=ctypes.sizeof(PrismSeamEdgeBatchOut))
    try:
        st = lib.prism_extract_ast_seam_edges_tape(
            tapes_arr, file_count, ev_arr, len(ev_list), std_arr, len(stdlib_names), ctypes.byref(out)
        )
        if st != PRISM_OK:
            return None

        out_edges: dict[str, list[tuple[str, str]]] = defaultdict(list)
        in_edges: dict[str, list[tuple[str, str]]] = defaultdict(list)
        sb = out.str_buf
        for i in range(out.count):
            it = out.items[i]
            src_id = ev_list[it.src_ev_idx].event_id
            dst_id = ev_list[it.dst_ev_idx].event_id
            reason = ctypes.string_at(sb + it.reason_off, it.reason_len).decode("utf-8")
            out_edges[src_id].append((dst_id, reason))
            in_edges[dst_id].append((src_id, f"caller:{src_id.rsplit('::', 1)[-1]}"))
    finally:
        lib.prism_free_seam_batch(ctypes.byref(out))
    return out_edges, in_edges, fallback_py_events


def _norm_seam_path(p: str) -> str:
    """Normalize Windows separators, leading `./`, and Windows drive-letter case for seam lookup."""
    s = p.replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    if len(s) >= 2 and s[1] == ":" and s[0].isascii() and s[0].isalpha():
        s = s[0].lower() + s[1:]
    return s


def extract_ast_seam_edges(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
) -> tuple[dict[str, list[tuple[str, str]]], dict[str, list[tuple[str, str]]]]:
    """Build exact forward-scoped AST call edges for Python files (supporting `async_func`,
    `class`, dotted `import a.b`, lazy local imports, sequential rebinds, absolute paths,
    package precedence, method-scope isolation, and parameter/local/lambda/comprehension
    shadowing) and same-language-family fallback via hardened `extract_call_edges` for
    non-Python files. Returns `(out_edges, in_edges)`."""
    # An import is looked up with `/`, so `pkg\\helper.pyw` counts as `pkg/helper.pyw` here
    known_paths_set = {_norm_seam_path(p) for p in sources_by_path}
    sorted_known_paths = sorted(known_paths_set)
    by_path_name: dict[tuple[str, str], str] = {}
    py_events_by_path: dict[str, list[SkeletonEvent]] = defaultdict(list)
    non_py_events: list[SkeletonEvent] = []
    ev_by_id: dict[str, SkeletonEvent] = {e.event_id: e for e in events}

    callable_kinds = frozenset({"func", "async_func", "function", "method", "async_method", "class"})

    # Bind last definition in ascending line order (matches Python's runtime module binding!)
    for ev in sorted(events, key=lambda e: (e.path, e.start_line, e.event_id)):
        if ev.kind in callable_kinds:
            by_path_name[(_norm_seam_path(ev.path), _seam_short_name(ev))] = ev.event_id
        if Path(ev.path).suffix.lower() in (".py", ".pyw", ".pyi"):
            py_events_by_path[ev.path].append(ev)
        else:
            non_py_events.append(ev)

    out_edges: dict[str, list[tuple[str, str]]] = defaultdict(list)
    in_edges: dict[str, list[tuple[str, str]]] = defaultdict(list)
    fallback_py_events: list[SkeletonEvent] = []
    only_py_paths: set[str] | None = None
    native_done = False

    raw_known_paths = sorted(sources_by_path.keys())
    if ast.parse is _ORIG_AST_PARSE and ast.iter_child_nodes is _ORIG_AST_ITER_CHILD_NODES:
        s4_seam = _extract_ast_seam_edges_stage4_native(
            events, sources_by_path, raw_known_paths, py_events_by_path, callable_kinds
        )
        if s4_seam is not None:
            out_edges, in_edges, fallback_py_events, valid_py_fallbacks = s4_seam
            if valid_py_fallbacks:
                only_py_paths = set(valid_py_fallbacks)
            else:
                native_done = True
        else:
            native_seam = _extract_ast_seam_edges_native(
                events, sources_by_path, raw_known_paths, py_events_by_path, non_py_events, callable_kinds
            )
            if native_seam is not None:
                out_edges, in_edges, fallback_py_events = native_seam
                native_done = True

    def _add_edge(src_id: str, dst_id: str, reason: str, seen: set[str]) -> None:
        if dst_id == src_id or dst_id in seen:
            return
        seen.add(dst_id)
        out_edges[src_id].append((dst_id, reason))
        in_edges[dst_id].append((src_id, f"caller:{src_id.rsplit('::', 1)[-1]}"))
        if track_touched:
            touched_in_dsts.add(dst_id)

    touched_in_dsts: set[str] = set()
    track_touched = False
    # 1) Exact AST parse ONCE per Python file (all files, or only per-file Stage 4 valid-Python fallbacks)
    if not native_done:
        track_touched = only_py_paths is not None
        for raw_path, p_evs in sorted(py_events_by_path.items(), key=lambda item: _norm_seam_path(item[0])):
            if only_py_paths is not None and raw_path not in only_py_paths:
                continue
            path = _norm_seam_path(raw_path)
            src = sources_by_path.get(raw_path, "")
            try:
                tree = ast.parse(src)
            except (SyntaxError, RecursionError, ValueError, MemoryError):
                fallback_py_events.extend(p_evs)
                continue

            top_mods: dict[str, str] = {}
            top_syms: dict[str, tuple[str, str]] = {}
            top_ext_mods: dict[str, str] = {}
            top_ext_syms: dict[str, str] = {}
            for imp_nd in _collect_py_block_imports(tree.body):
                _apply_py_import_node(
                    imp_nd, path, sorted_known_paths, known_paths_set,
                    top_mods, top_syms, top_ext_mods, top_ext_syms,
                )

            # Index all AST FunctionDef / AsyncFunctionDef / ClassDef by (lineno, qname, owner_cls, node)
            ast_defs: list[tuple[int, str, str, ast.AST]] = []
            stk: list[tuple[str, ast.AST]] = [("", tree)]
            while stk:
                cls_prefix, cur = stk.pop()
                for child in ast.iter_child_nodes(cur):
                    if isinstance(child, ast.ClassDef):
                        next_p = f"{cls_prefix}.{child.name}" if cls_prefix else child.name
                        ast_defs.append((child.lineno, next_p, cls_prefix, child))
                        stk.append((next_p, child))
                    elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        qname = f"{cls_prefix}.{child.name}" if cls_prefix else child.name
                        ast_defs.append((child.lineno, qname, cls_prefix, child))
                        stk.append((qname, child))

            def _walk_scope_stmts(
                stmts: Sequence[ast.stmt],
                *,
                src_id: str,
                cls_target: str,
                cur_mods: dict[str, str],
                cur_syms: dict[str, tuple[str, str]],
                cur_ext_mods: dict[str, str],
                cur_ext_syms: dict[str, str],
                cur_shadowed: set[str],
                seen: set[str],
            ) -> None:
                """Walk statements in forward source order, updating imports & local shadows incrementally."""

                def _resolve_call(
                    cnode: ast.Call,
                    sh: set[str],
                ) -> None:
                    fn = cnode.func
                    if isinstance(fn, ast.Name):
                        fname = fn.id
                        if fname in sh or fname in cur_ext_syms:
                            return
                        if fname in cur_syms:
                            t_path, orig = cur_syms[fname]
                            tid = by_path_name.get((t_path, orig))
                            if tid:
                                _add_edge(src_id, tid, f"import_call:{orig}", seen)
                        else:
                            tid = by_path_name.get((path, fname))
                            if tid:
                                _add_edge(src_id, tid, f"local_call:{fname}", seen)
                    elif isinstance(fn, ast.Attribute):
                        chain = _attr_chain(fn)
                        if not chain or len(chain) < 2:
                            return
                        root_ident = chain[0]
                        if root_ident in sh and root_ident not in ("self", "cls"):
                            return
                        mod_key = ".".join(chain[:-1])
                        attr = chain[-1]
                        if mod_key in cur_ext_mods:
                            return
                        if mod_key in cur_mods:
                            t_path = cur_mods[mod_key]
                            tid = by_path_name.get((t_path, attr))
                            if tid:
                                _add_edge(src_id, tid, f"mod_call:{mod_key}.{attr}", seen)
                        elif len(chain) == 2 and root_ident in ("self", "cls") and cls_target:
                            tid = by_path_name.get((path, f"{cls_target}.{attr}"))
                            if tid:
                                _add_edge(src_id, tid, f"self_call:{attr}", seen)

                def _walk_expr(expr: ast.AST | None, sh: set[str]) -> None:
                    if expr is None:
                        return
                    if isinstance(expr, ast.Lambda):
                        _walk_expr(expr.body, sh | _fn_param_names(expr))
                        return
                    if isinstance(expr, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
                        comp_sh = set(sh)
                        for gen in expr.generators:
                            _walk_expr(gen.iter, comp_sh)
                            comp_sh |= _extract_store_names(gen.target)
                            for if_cl in gen.ifs:
                                _walk_expr(if_cl, comp_sh)
                        if isinstance(expr, ast.DictComp):
                            _walk_expr(expr.key, comp_sh)
                            _walk_expr(expr.value, comp_sh)
                        else:
                            _walk_expr(expr.elt, comp_sh)
                        return
                    if isinstance(expr, ast.NamedExpr):
                        _walk_expr(expr.value, sh)
                        sh.add(expr.target.id)
                        return
                    if isinstance(expr, ast.Call):
                        _resolve_call(expr, sh)
                        _walk_expr(expr.func, sh)
                        for a in expr.args:
                            _walk_expr(a, sh)
                        for kw in expr.keywords:
                            _walk_expr(kw.value, sh)
                        return
                    if isinstance(expr, ast.Dict):
                        for k, v in zip(expr.keys, expr.values):
                            _walk_expr(k, sh)
                            _walk_expr(v, sh)
                        return
                    for ch in ast.iter_child_nodes(expr):
                        _walk_expr(ch, sh)

                def _shadow_names(names: set[str]) -> None:
                    for nm in names:
                        cur_shadowed.add(nm)
                        cur_mods.pop(nm, None)
                        cur_syms.pop(nm, None)
                        cur_ext_mods.pop(nm, None)
                        cur_ext_syms.pop(nm, None)

                def _walk_stmt_list(sl: Sequence[ast.stmt]) -> None:
                    for st in sl:
                        if isinstance(st, (ast.Import, ast.ImportFrom)):
                            _apply_py_import_node(
                                st, path, sorted_known_paths, known_paths_set,
                                cur_mods, cur_syms, cur_ext_mods, cur_ext_syms, cur_shadowed,
                            )
                        elif isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                            # Nested def/class name shadows outer bindings; never leak nested body imports!
                            _shadow_names({st.name})
                        elif isinstance(st, ast.Assign):
                            _walk_expr(st.value, cur_shadowed)
                            for tgt in st.targets:
                                _shadow_names(_extract_store_names(tgt))
                        elif isinstance(st, ast.AnnAssign):
                            _walk_expr(st.value, cur_shadowed)
                            _shadow_names(_extract_store_names(st.target))
                        elif isinstance(st, ast.AugAssign):
                            _walk_expr(st.value, cur_shadowed)
                            _shadow_names(_extract_store_names(st.target))
                        elif isinstance(st, (ast.For, ast.AsyncFor)):
                            _walk_expr(st.iter, cur_shadowed)
                            _shadow_names(_extract_store_names(st.target))
                            _walk_stmt_list(st.body)
                            _walk_stmt_list(st.orelse)
                        elif isinstance(st, (ast.With, ast.AsyncWith)):
                            for item in st.items:
                                _walk_expr(item.context_expr, cur_shadowed)
                                if item.optional_vars is not None:
                                    _shadow_names(_extract_store_names(item.optional_vars))
                            _walk_stmt_list(st.body)
                        elif isinstance(st, ast.If):
                            _walk_expr(st.test, cur_shadowed)
                            if not st.orelse:
                                _walk_stmt_list(st.body)
                            else:
                                b_mods, b_syms = dict(cur_mods), dict(cur_syms)
                                b_em, b_es, b_sh = dict(cur_ext_mods), dict(cur_ext_syms), set(cur_shadowed)
                                e_mods, e_syms = dict(cur_mods), dict(cur_syms)
                                e_em, e_es, e_sh = dict(cur_ext_mods), dict(cur_ext_syms), set(cur_shadowed)
                                _walk_scope_stmts(
                                    st.body, src_id=src_id, cls_target=cls_target,
                                    cur_mods=b_mods, cur_syms=b_syms, cur_ext_mods=b_em,
                                    cur_ext_syms=b_es, cur_shadowed=b_sh, seen=seen,
                                )
                                _walk_scope_stmts(
                                    st.orelse, src_id=src_id, cls_target=cls_target,
                                    cur_mods=e_mods, cur_syms=e_syms, cur_ext_mods=e_em,
                                    cur_ext_syms=e_es, cur_shadowed=e_sh, seen=seen,
                                )
                                # Merge branches: preserve imports bound in either branch; only shadow if shadowed in both!
                                cur_mods.clear(); cur_mods.update({**e_mods, **b_mods})
                                cur_syms.clear(); cur_syms.update({**e_syms, **b_syms})
                                cur_ext_mods.clear(); cur_ext_mods.update({**e_em, **b_em})
                                cur_ext_syms.clear(); cur_ext_syms.update({**e_es, **b_es})
                                cur_shadowed.clear(); cur_shadowed.update(b_sh & e_sh)
                        elif isinstance(st, ast.While):
                            _walk_expr(st.test, cur_shadowed)
                            _walk_stmt_list(st.body)
                            _walk_stmt_list(st.orelse)
                        elif isinstance(st, ast.Try):
                            b_mods, b_syms = dict(cur_mods), dict(cur_syms)
                            b_em, b_es, b_sh = dict(cur_ext_mods), dict(cur_ext_syms), set(cur_shadowed)
                            _walk_scope_stmts(
                                st.body, src_id=src_id, cls_target=cls_target,
                                cur_mods=b_mods, cur_syms=b_syms, cur_ext_mods=b_em,
                                cur_ext_syms=b_es, cur_shadowed=b_sh, seen=seen,
                            )
                            _walk_scope_stmts(
                                st.orelse, src_id=src_id, cls_target=cls_target,
                                cur_mods=b_mods, cur_syms=b_syms, cur_ext_mods=b_em,
                                cur_ext_syms=b_es, cur_shadowed=b_sh, seen=seen,
                            )
                            merged_sh = set(b_sh)
                            for h in st.handlers:
                                h_mods, h_syms = dict(cur_mods), dict(cur_syms)
                                h_em, h_es, h_sh = dict(cur_ext_mods), dict(cur_ext_syms), set(cur_shadowed)
                                if h.name:
                                    h_sh.add(h.name)
                                _walk_scope_stmts(
                                    h.body, src_id=src_id, cls_target=cls_target,
                                    cur_mods=h_mods, cur_syms=h_syms, cur_ext_mods=h_em,
                                    cur_ext_syms=h_es, cur_shadowed=h_sh, seen=seen,
                                )
                                b_mods = {**h_mods, **b_mods}
                                b_syms = {**h_syms, **b_syms}
                                b_em = {**h_em, **b_em}
                                b_es = {**h_es, **b_es}
                                merged_sh &= h_sh
                            cur_mods.clear(); cur_mods.update(b_mods)
                            cur_syms.clear(); cur_syms.update(b_syms)
                            cur_ext_mods.clear(); cur_ext_mods.update(b_em)
                            cur_ext_syms.clear(); cur_ext_syms.update(b_es)
                            cur_shadowed.clear(); cur_shadowed.update(merged_sh)
                            _walk_stmt_list(st.finalbody)
                        else:
                            for ch in ast.iter_child_nodes(st):
                                _walk_expr(ch, cur_shadowed)

                _walk_stmt_list(stmts)

            for ev in p_evs:
                if ev.kind not in callable_kinds:
                    continue
                ev_short = _seam_short_name(ev)
                ev_leaf = ev_short.rsplit(".", 1)[-1]
                # Match AST def across full [ev.start_line, ev.end_line] (handles arbitrary decorator counts!)
                matched_node: tuple[str, ast.AST] | None = None
                for ln, qname, owner_cls, node in ast_defs:
                    if ev.start_line <= ln <= ev.end_line and (qname == ev_short or qname.rsplit(".", 1)[-1] == ev_leaf):
                        if (ev.kind == "class") == isinstance(node, ast.ClassDef):
                            matched_node = (owner_cls, node)
                            break
                if matched_node is None:
                    continue
                owner_cls, def_node = matched_node
                is_class_ev = isinstance(def_node, ast.ClassDef)
                seen: set[str] = set()

                def _walk_scope(stmts: Sequence[ast.stmt], **scope: Any) -> None:
                    try:
                        _walk_scope_stmts(stmts, **scope)
                    except (RecursionError, MemoryError):  # nested too deeply: the calls in its text count
                        fallback_py_events.append(ev)

                if is_class_ev:
                    # 1) Resolve base classes strictly in module scope (NEVER polluted by method-body imports!)
                    for base in def_node.bases:
                        chain = _attr_chain(base)
                        if chain and len(chain) == 1:
                            bname = chain[0]
                            if bname in top_ext_syms:
                                continue
                            if bname in top_syms:
                                t_path, orig = top_syms[bname]
                                tid = by_path_name.get((t_path, orig))
                                if tid:
                                    _add_edge(ev.event_id, tid, f"base_class:{orig}", seen)
                            else:
                                tid = by_path_name.get((path, bname))
                                if tid:
                                    _add_edge(ev.event_id, tid, f"base_class:{bname}", seen)
                        elif chain and len(chain) >= 2:
                            bmod_key = ".".join(chain[:-1])
                            battr = chain[-1]
                            if bmod_key in top_mods:
                                t_path = top_mods[bmod_key]
                                tid = by_path_name.get((t_path, battr))
                                if tid:
                                    _add_edge(ev.event_id, tid, f"base_class:{bmod_key}.{battr}", seen)

                    # 2) Walk class-body statements, then EACH direct method in its OWN isolated scope!
                    cls_mods = dict(top_mods)
                    cls_syms = dict(top_syms)
                    cls_ext_mods = dict(top_ext_mods)
                    cls_ext_syms = dict(top_ext_syms)
                    cls_non_method_stmts = [
                        s for s in def_node.body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))
                    ]
                    _walk_scope(
                        cls_non_method_stmts,
                        src_id=ev.event_id,
                        cls_target=ev_short,
                        cur_mods=cls_mods,
                        cur_syms=cls_syms,
                        cur_ext_mods=cls_ext_mods,
                        cur_ext_syms=cls_ext_syms,
                        cur_shadowed=set(),
                        seen=seen,
                    )
                    for m_node in def_node.body:
                        if isinstance(m_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            _walk_scope(
                                m_node.body,
                                src_id=ev.event_id,
                                cls_target=ev_short,
                                cur_mods=dict(top_mods),
                                cur_syms=dict(top_syms),
                                cur_ext_mods=dict(top_ext_mods),
                                cur_ext_syms=dict(top_ext_syms),
                                cur_shadowed=_fn_param_names(m_node),
                                seen=seen,
                            )
                else:
                    assert isinstance(def_node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    _walk_scope(
                        def_node.body,
                        src_id=ev.event_id,
                        cls_target=owner_cls,
                        cur_mods=dict(top_mods),
                        cur_syms=dict(top_syms),
                        cur_ext_mods=dict(top_ext_mods),
                        cur_ext_syms=dict(top_ext_syms),
                        cur_shadowed=_fn_param_names(def_node),
                        seen=seen,
                    )

    track_touched = False
    if only_py_paths and touched_in_dsts:
        py_ev_rank = {
            ev.event_id: idx
            for idx, ev in enumerate(
                e
                for _, pe in sorted(py_events_by_path.items(), key=lambda item: _norm_seam_path(item[0]))
                for e in pe
            )
        }
        fallback_rank = len(py_ev_rank)
        for dst_id in touched_in_dsts:
            in_edges[dst_id].sort(key=lambda pair: py_ev_rank.get(pair[0], fallback_rank))
        if out_edges:
            ordered_out: dict[str, list[tuple[str, str]]] = defaultdict(list)
            for k in sorted(out_edges.keys(), key=lambda sid: py_ev_rank.get(sid, fallback_rank)):
                ordered_out[k] = out_edges[k]
            out_edges = ordered_out
    # 2) Non-Python or unparseable files fall back to hardened `extract_call_edges` scoped by language family!
    fb_events = non_py_events + fallback_py_events
    if fb_events:
        fb_edges = extract_call_edges(events, sources_by_path, directed=True)
        fb_ids = {e.event_id for e in fb_events}
        for src_id in sorted(fb_ids):
            src_ev = ev_by_id.get(src_id)
            if src_ev is None:
                continue
            src_fam = _seam_lang_family(src_ev.path)
            seen_fb: set[str] = {d for d, _ in out_edges.get(src_id, ())}
            for dst_id in fb_edges.get(src_id, ()):
                dst_ev = ev_by_id.get(dst_id)
                if dst_ev is None:
                    continue
                if _seam_lang_family(dst_ev.path) != src_fam:
                    continue
                _add_edge(src_id, dst_id, "ref_call", seen_fb)

    return out_edges, in_edges


# ------------------------------------------------------------------ ranking and compression


def assign_relative_tiers(events: Sequence[SkeletonEvent]) -> tuple[SkeletonEvent, ...]:
    """Rank events against each other into high/mid/low thirds by novelty (no fixed thresholds)."""
    if not events:
        return ()
    n = len(events)
    order = sorted(range(n), key=lambda i: events[i].novelty_crest)
    tiers = [""] * n
    for rank, idx in enumerate(order):
        frac = (rank + 1) / n
        tiers[idx] = "low" if frac <= 1 / 3 else "mid" if frac <= 2 / 3 else "high"
    _ev_cls = SkeletonEvent
    return tuple(
        _ev_cls(
            event_id=e.event_id,
            path=e.path,
            start_line=e.start_line,
            end_line=e.end_line,
            kind=e.kind,
            band=e.band,
            signature=e.signature,
            raw_tokens=e.raw_tokens,
            stub_tokens=e.stub_tokens,
            addr_tokens=e.addr_tokens,
            novelty_crest=e.novelty_crest,
            section_progress=e.section_progress,
            full_tokens=e.full_tokens,
            relative_tier=tiers[i],
            body_terms=e.body_terms,
            container_end_line=e.container_end_line,
        )
        for i, e in enumerate(events)
    )


def _named(eid: str, ids: set[str]) -> bool:
    """`eid` is one of `ids`, or a member of a class that is."""
    return eid in ids or any(eid.startswith(k + ".") for k in ids)


def _event_terms(ev: SkeletonEvent) -> set[str]:
    name = ev.event_id.split("::", 1)[1] if "::" in ev.event_id else ev.event_id.split("#", 1)[-1]
    return _terms(name.replace("-", " ") + " " + ev.signature)


def score_task_relevance(
    events: Sequence[SkeletonEvent],
    task: str,
    *,
    include_path_terms: bool = False,
) -> list[float]:
    """IDF-weighted relevance of each event to ``task`` (name/signature 1.0x, body 0.5x, optional path stem 0.35x)."""
    task_terms = _terms(task)
    if not task_terms or not events:
        return [0.0 for _ in events]
    in_name = [task_terms & _event_terms(e) for e in events]
    in_body = [(task_terms & e.body_terms) - n for e, n in zip(events, in_name)]
    if include_path_terms:
        in_path = [
            (task_terms & _terms(Path(e.path).stem.replace("-", " "))) - n - b
            for e, n, b in zip(events, in_name, in_body)
        ]
    else:
        in_path = [set() for _ in events]
    shared_by = Counter(t for n, b, p in zip(in_name, in_body, in_path) for t in n | b | p)
    weight = {t: math.log(1 + len(events) / c) for t, c in shared_by.items()}
    return [
        sum(weight[t] for t in n) + 0.5 * sum(weight[t] for t in b) + 0.35 * sum(weight[t] for t in p)
        for n, b, p in zip(in_name, in_body, in_path)
    ]


def _compact_event_id(ev: SkeletonEvent) -> str:
    if ev.path and ev.event_id.startswith(ev.path) and len(ev.event_id) > len(ev.path):
        return ev.event_id[len(ev.path) :]
    return ev.event_id


def _file_header_tokens(path: str) -> int:
    return estimate_tokens(f"## {path}") if path else 0


def amortized_event_tokens(ev: SkeletonEvent, mode: str) -> int:
    """Rendered token cost of ``ev`` in ``mode`` without repeating ``ev.path`` per event.

    Extracted-matching events price strictly from path-independent compact widths
    rather than path-dependent ``full_tokens - stub_tokens`` rounding seams.
    """
    if mode not in ("addr", "stub", "full"):
        raise ValueError(f"unknown mode: {mode!r}")
    orig = {"full": ev.full_tokens, "stub": ev.stub_tokens, "addr": ev.addr_tokens}[mode]
    cid = _compact_event_id(ev)
    if cid == ev.event_id:
        return orig
    af = f"[{ev.band}:addr] {ev.event_id} (L{ev.start_line}-L{ev.end_line})"
    ac = f"[{ev.band}:addr] {cid} (L{ev.start_line}-L{ev.end_line})"
    sig_s = f": {ev.signature}" if ev.signature else ""
    sf = f"[{ev.band}:stub] {ev.event_id} (L{ev.start_line}-L{ev.end_line}){sig_s}"
    sc = f"[{ev.band}:stub] {cid} (L{ev.start_line}-L{ev.end_line}){sig_s}"
    ff = f"[{ev.band}:full] {ev.event_id} (L{ev.start_line}-L{ev.end_line})"
    fc = f"[{ev.band}:full] {cid} (L{ev.start_line}-L{ev.end_line})"
    af_t, ac_t = estimate_tokens(af), estimate_tokens(ac)
    sf_t, sc_t = estimate_tokens(sf), estimate_tokens(sc)
    fb = len(ff) if ff.isascii() else len(ff.encode("utf-8", "replace"))
    cb = len(fc) if fc.isascii() else len(fc.encode("utf-8", "replace"))
    min_bb = 0 if ev.raw_tokens <= 1 else (4 * ev.raw_tokens - (2 if ev.raw_tokens % 2 == 0 else 1))
    max_bb = 4 * ev.raw_tokens + (2 if ev.raw_tokens % 2 == 0 else 1)
    min_ft = max(1, round((2 + fb + min_bb) / 4.0))
    max_ft = max(1, round((2 + fb + max_bb) / 4.0))
    if ev.addr_tokens == af_t and ev.stub_tokens == sf_t and min_ft <= ev.full_tokens <= max_ft:
        if mode == "addr":
            return ac_t
        if mode == "stub":
            return sc_t
        return max(1, math.ceil((2 + cb) / 4.0) + ev.raw_tokens)
    pos_vals = [t for t in (ev.addr_tokens, ev.stub_tokens, ev.full_tokens) if t > 0]
    lo = min(pos_vals) if pos_vals else 1
    eff_delta = min(max(0, af_t - ac_t), max(0, lo - 1))
    return max(1, orig - eff_delta)


def event_mode_tokens(ev: SkeletonEvent, mode: str, *, amortize_paths: bool = False) -> int:
    if amortize_paths:
        return amortized_event_tokens(ev, mode)
    if mode == "full":
        return ev.full_tokens
    if mode == "stub":
        return ev.stub_tokens
    if mode == "addr":
        return ev.addr_tokens
    raise ValueError(f"unknown mode: {mode!r}")


def header_tokens_by_band(
    events: Sequence[CompressedEvent | SkeletonEvent],
    *,
    amortize_paths: bool = False,
) -> dict[str, int]:
    if not amortize_paths:
        return {}
    by_band: dict[str, int] = {}
    prev_path: str | None = None
    for item in events:
        ev = item.event if isinstance(item, CompressedEvent) else item
        if ev.path and ev.path != prev_path:
            by_band[ev.band] = by_band.get(ev.band, 0) + _file_header_tokens(ev.path)
        prev_path = ev.path
    return by_band


def compress_skeleton(
    events: Sequence[SkeletonEvent],
    *,
    rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
    sidechain_key_ids: Sequence[str] = (),
    focus_ids: Sequence[str] = (),
    neighbor_ids: Sequence[str] = (),
    task: str = "",
    amortize_paths: bool = False,
) -> CompressedSkeleton:
    """Fit the entries to per-band budgets: each is shown full, as a stub, or as an address.

    - Each band's budget comes from `multiband_compress_bands` over the band's raw tokens.
    - `sidechain_key_ids` are always full; while any is given, every other entry is a stub
      at most (and `neighbor_ids` — 1-hop callers/callees — are protected at stub so
      signature changes do not blindside callers).
    - `focus_ids` are always full.
    - A key or focus id that names a class covers its methods too.
    - Without a task, the definitions and sections in the top third by novelty are full if
      their band's ratio is under 8 and the budget allows.
    - With a task, each entry scores the task's words that its name and signature share
      (words only in its source lines count half), a rare word counting more than a common
      one. The five best-scoring entries are full if the budget allows; other matches come
      before the rest for stubs. A task that matches nothing is ignored.
    - `amortize_paths` (opt-in, off by default): charges ``## path`` once per contiguous file
      run and bills each event at `amortized_event_tokens(ev, mode)` without repeating
      `ev.path`, matching `render_skeleton(..., suppress_repeat_headers=True)`.
    """
    ranked = assign_relative_tiers(events)
    keys, focus, neighbors = set(sidechain_key_ids), set(focus_ids), set(neighbor_ids)
    sidechain_active = bool(keys)
    task_terms = _terms(task)
    relevance = score_task_relevance(ranked, task) if task_terms else [0.0 for _ in ranked]
    best = max(relevance, default=0.0)
    if task_terms and best == 0:  # the task matches nothing here: rank as if there were none
        task_terms = set()
    task_fulls = 0
    is_key = [_named(e.event_id, keys) for e in ranked]
    is_focus = [_named(e.event_id, focus) for e in ranked]
    is_neighbor = [_named(e.event_id, neighbors) for e in ranked]

    raw_by_band: dict[str, int] = {}
    for e in ranked:
        raw_by_band[e.band] = raw_by_band.get(e.band, 0) + e.raw_tokens
    remaining = dict(multiband_compress_bands(raw_by_band, rack=rack).per_band_compressed)
    if amortize_paths:
        for b, hdr_t in header_tokens_by_band(ranked, amortize_paths=True).items():
            remaining[b] = max(0, remaining.get(b, 0) - hdr_t)

    tier_pri = {"high": 0, "mid": 1, "low": 2}
    decl_kinds = frozenset({"func", "async_func", "method", "class", "heading"})
    order = sorted(
        range(len(ranked)),
        key=lambda i: (
            0 if is_key[i] else 1 if is_focus[i] else 2 if is_neighbor[i] else 3,
            -relevance[i],
            0 if ranked[i].kind in decl_kinds else 1,
            tier_pri.get(ranked[i].relative_tier, 1),
            -ranked[i].novelty_crest,
        ),
    )

    def take(i: int, mode: str, reason: str) -> None:
        ev = ranked[i]
        cost = event_mode_tokens(ev, mode, amortize_paths=amortize_paths)
        chosen[i] = CompressedEvent(ev, mode, cost, reason)
        remaining[ev.band] = max(0, remaining.get(ev.band, 0) - cost)

    chosen: dict[int, CompressedEvent] = {}
    for i in order:
        ev = ranked[i]
        rem_eff = remaining.get(ev.band, 0)
        full_c = event_mode_tokens(ev, "full", amortize_paths=amortize_paths)
        stub_c = event_mode_tokens(ev, "stub", amortize_paths=amortize_paths)
        is_synthetic_diag = ev.kind == "const" and (
            ev.event_id.endswith("::ledger.summary")
            or ev.signature.startswith(("# LEDGER CONSERVATION:", "[BALANCED]", "[ANOMALY:"))
        )
        if is_synthetic_diag:
            # Synthesized ledger diagnostic `const` events hold their computed summary in `signature`
            # (not `body_text` line 1); never promote them to `full` in single-file or multi-file mode!
            if is_key[i]:
                take(i, "stub", "sidechain_key")
            elif is_focus[i]:
                take(i, "stub", "focus")
            elif sidechain_active:
                detail = relevance[i] > 0 if task_terms else ev.relative_tier == "high"
                if is_neighbor[i]:
                    take(i, "stub", "neighbor_guard")
                else:
                    take(i, "stub" if detail and rem_eff >= stub_c else "addr", "sidechain_ducked")
            else:
                take(i, "stub" if rem_eff >= stub_c else "addr", "multiband_limit")
            continue
        if is_key[i]:
            take(i, "full", "sidechain_key")
            continue
        if is_focus[i]:
            take(i, "full", "focus")
            continue
        detail = relevance[i] > 0 if task_terms else ev.relative_tier == "high"
        if sidechain_active:
            if is_neighbor[i]:
                take(i, "stub", "neighbor_guard")
            else:
                take(i, "stub" if detail and rem_eff >= stub_c else "addr", "sidechain_ducked")
            continue
        spec = rack.get(ev.band, BandCompressorSpec(4_000, 3.0, 12_000))
        if task_terms:
            if relevance[i] > 0 and task_fulls < _TASK_FULL and rem_eff >= full_c:
                take(i, "full", "task")
                task_fulls += 1
                continue
        else:
            # Explicitly boosted knobs (ratio <= 1.10 / <= 1.02) open mid/low tiers full up to ceiling.
            tier_allowed = (
                ev.relative_tier == "high"
                or (spec.ratio <= 1.10 and ev.relative_tier == "mid")
                or spec.ratio <= 1.02
            )
            if spec.ratio < 8.0 and tier_allowed and ev.kind in _NOVEL_FULL_KINDS and rem_eff >= full_c:
                take(i, "full", "multiband_fit")
                continue
        if rem_eff >= stub_c:
            if (
                full_c < stub_c
                or (
                    full_c == stub_c
                    and not task_terms
                    and ev.kind not in ("imports", "const", "block")
                )
            ):
                take(i, "full", "full_cheaper_than_stub")
            else:
                take(i, "stub", "multiband_limit")
        elif full_c < stub_c and rem_eff >= full_c:
            take(i, "full", "full_cheaper_than_stub")
        else:
            take(i, "addr", "multiband_limit")

    ordered = tuple(chosen[i] for i in range(len(ranked)))
    comp_by_band = header_tokens_by_band(ordered, amortize_paths=amortize_paths)
    for ce in ordered:
        comp_by_band[ce.event.band] = comp_by_band.get(ce.event.band, 0) + ce.tokens_used
    raw_total = sum(raw_by_band.values())
    comp_total = sum(comp_by_band.values())
    return CompressedSkeleton(
        events=ordered,
        raw_total_tokens=raw_total,
        compressed_total_tokens=comp_total,
        compression_ratio=round(raw_total / max(1, comp_total), 2),
        per_band_raw=raw_by_band,
        per_band_compressed=comp_by_band,
        sidechain_active=sidechain_active,
    )


# ------------------------------------------------------------------ rendering, hydration & KV-cache prefix


_CALL_EDGE_SOURCE_KINDS: frozenset[str] = frozenset({"func", "async_func", "method", "class"})


def _build_short_path_labels(paths: Sequence[str] | set[str]) -> dict[str, str]:
    """Assign concise basename labels to paths, disambiguating collisions with shortest trailing segments."""
    norm_map: dict[str, str] = {}
    by_base: dict[str, list[str]] = {}
    for raw in paths:
        if not raw:
            continue
        norm = raw.replace("\\", "/")
        norm_map[raw] = norm
        base = norm.rsplit("/", 1)[-1] or norm
        by_base.setdefault(base, []).append(raw)
    out: dict[str, str] = {}
    for base, group in by_base.items():
        unique_raws = list(dict.fromkeys(group))
        if len(unique_raws) == 1:
            out[unique_raws[0]] = base
            continue
        parts_by_raw = {r: [seg for seg in norm_map[r].split("/") if seg] for r in unique_raws}
        max_depth = max((len(p) for p in parts_by_raw.values()), default=1)
        unresolved = set(unique_raws)
        for depth in range(2, max_depth + 1):
            if not unresolved:
                break
            cand_counts: dict[str, list[str]] = {}
            for r in unresolved:
                segs = parts_by_raw[r]
                cand = "/".join(segs[-depth:]) if segs else norm_map[r]
                cand_counts.setdefault(cand, []).append(r)
            for cand, owners in cand_counts.items():
                if len(owners) == 1:
                    out[owners[0]] = cand
                    unresolved.discard(owners[0])
        for r in unresolved:
            out[r] = norm_map[r]
    return out


def _select_call_edge_targets(
    ev: SkeletonEvent,
    call_edges: Mapping[str, Sequence[str]] | None,
    kind_by_id: Mapping[str, str] | None = None,
    *,
    max_targets: int = 3,
) -> list[str]:
    """Select up to `max_targets` canonical outgoing callable target event_ids for `ev`."""
    if not call_edges or ev.kind not in _CALL_EDGE_SOURCE_KINDS:
        return []
    raw_targets = call_edges.get(ev.event_id)
    if not raw_targets:
        return []
    filtered: list[tuple[int, int, int, str, str, str]] = []
    seen_keys: set[tuple[str, str]] = set()
    for tgt in raw_targets:
        if tgt == ev.event_id:
            continue
        if kind_by_id is not None and tgt in kind_by_id:
            if kind_by_id[tgt] not in _CALL_EDGE_SOURCE_KINDS:
                continue
        tgt_path, _, short = tgt.partition("::")
        if not short:
            continue
        leaf = short.rsplit(".", 1)[-1]
        # Skip uppercase enum/constant symbols when kind metadata is unavailable
        if (kind_by_id is None or tgt not in kind_by_id) and (leaf.isupper() or leaf.startswith("__")):
            continue
        dedup_key = (tgt_path, short)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        norm_ev_path = ev.path.replace("\\", "/")
        norm_tgt_path = tgt_path.replace("\\", "/")
        is_cross = 0 if (norm_tgt_path and norm_tgt_path != norm_ev_path) else 1
        is_func = 0 if (kind_by_id is not None and kind_by_id.get(tgt) in ("func", "async_func", "method")) else 1
        is_priv = 0 if leaf.startswith("_") else 1
        filtered.append((is_cross, is_func, is_priv, short, tgt_path, tgt))
    if not filtered:
        return []
    filtered.sort()
    return [tgt for _, _, _, _, _, tgt in filtered[:max_targets]]


def _format_call_edge_suffix(
    ev: SkeletonEvent,
    call_edges: Mapping[str, Sequence[str]] | None,
    kind_by_id: Mapping[str, str] | None = None,
    *,
    max_targets: int = 3,
    line_by_id: Mapping[str, int] | None = None,
    short_path_by_path: Mapping[str, str] | None = None,
    include_line: bool = True,
) -> str:
    """Format compact outgoing call-edge targets (` -> a, file.py::b@L10`) for callable declarations.

    Cross-file edges (`callee_file != caller_file`) are qualified as `<file>::<sym>@L<start>`
    (disambiguating colliding basenames with the shortest unique relative suffix) while
    same-file edges stay compact (`<sym>`).
    """
    selected = _select_call_edge_targets(ev, call_edges, kind_by_id, max_targets=max_targets)
    if not selected:
        return ""
    shown: list[str] = []
    norm_ev_path = ev.path.replace("\\", "/")
    for tgt in selected:
        tgt_path, _, short = tgt.partition("::")
        norm_tgt_path = tgt_path.replace("\\", "/")
        if norm_tgt_path and norm_tgt_path != norm_ev_path:
            file_lbl = (
                short_path_by_path.get(tgt_path)
                if short_path_by_path is not None
                else None
            )
            if not file_lbl:
                norm_p = tgt_path.replace("\\", "/")
                file_lbl = norm_p.rsplit("/", 1)[-1] or norm_p
            start_ln = line_by_id.get(tgt) if (include_line and line_by_id is not None) else None
            if start_ln is not None and start_ln > 0:
                shown.append(f"{file_lbl}::{short}@L{start_ln}")
            else:
                shown.append(f"{file_lbl}::{short}")
        else:
            shown.append(short)
    return " -> " + ", ".join(shown)


def extract_branch_guards(
    source: str,
    events: Sequence[SkeletonEvent],
    *,
    max_per_event: int = 5,
    include_closures: bool = False,
) -> dict[str, tuple[tuple[int, str], ...]]:
    """Extract compact AST early-return / guard / except line digests per Python callable event.

    Gracefully returns ``{}`` for non-Python files, empty inputs, or sources with syntax errors.
    """
    if max_per_event <= 0 or not source or not events:
        return {}
    callables = [ev for ev in events if ev.kind in ("func", "async_func", "method")]
    if not callables:
        return {}
    sample_ext = Path(callables[0].path).suffix.lower()
    if sample_ext and sample_ext not in (".py", ".pyw", ".pyi"):
        return {}
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, TypeError):
        return {}

    high_terms = frozenset({
        "lib", "fallback", "disabled", "native", "status", "st", "ok",
        "err", "error", "abi", "prism_ok", "stage", "batch", "hasattr",
        "none", "cached", "require", "required", "failed", "failure",
    })
    gen_terms = frozenset({
        "not", "len", "empty", "valid", "exists", "is_file", "isfile",
        "isinstance", "parse", "py", "items", "ptr", "value", "flag", "flags",
    })
    call_hints = (
        "fallback", "free", "reset", "abort", "fail", "warn", "close",
        "clear", "disable", "_py_", "py_", "pure", "skip", "drop",
    )
    try_types: tuple[type[ast.AST], ...] = (
        (ast.Try, getattr(ast, "TryStar")) if hasattr(ast, "TryStar") else (ast.Try,)
    )
    match_type: type[ast.AST] | None = getattr(ast, "Match", None)
    cf_types: tuple[type[ast.AST], ...] = (
        ast.If,
        ast.With,
        ast.AsyncWith,
        ast.For,
        ast.AsyncFor,
        ast.While,
        *try_types,
        *((match_type,) if match_type is not None else ()),
    )
    max_len = 28

    def _compact(raw: str, *, limit: int = max_len) -> str:
        s = " ".join(raw.split()).strip()
        if len(s) <= limit:
            return s
        for sep in (" or ", " and "):
            pos = s.find(sep)
            if 4 <= pos <= limit - len(sep) - 3:
                return s[: pos + len(sep)] + "..."
        return s[: max(1, limit - 3)].rstrip() + "..."

    def _is_sentinel(expr: ast.expr | None) -> bool:
        if expr is None:
            return True
        if isinstance(expr, ast.Constant):
            return expr.value in (None, False, 0, "", b"")
        if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.USub) and isinstance(expr.operand, ast.Constant):
            return expr.operand.value == 1
        if isinstance(expr, (ast.List, ast.Tuple, ast.Set)):
            return (not expr.elts) or any(isinstance(el, ast.Constant) and el.value is None for el in expr.elts)
        if isinstance(expr, ast.Dict):
            return not expr.keys
        if isinstance(expr, ast.Call):
            callee = _safe_unparse(expr.func).lower()
            return any(h in callee for h in call_hints)
        return False

    def _cond_signal(test: ast.expr, cond_text: str) -> tuple[float, bool]:
        low = cond_text.lower()
        terms = set(re.findall(r"[a-z_][a-z0-9_]*", low))
        h_hits = len(terms & high_terms)
        g_hits = len(terms & gen_terms)
        has_op = False
        for sub in ast.walk(test):
            if isinstance(sub, ast.Compare):
                for op in sub.ops:
                    if isinstance(op, (ast.Is, ast.IsNot, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
                        has_op = True
                        if isinstance(op, (ast.NotEq, ast.Is, ast.IsNot)):
                            g_hits += 1
            elif isinstance(sub, ast.UnaryOp) and isinstance(sub.op, ast.Not):
                has_op = True
                g_hits += 1
            elif isinstance(sub, ast.Constant) and sub.value is None:
                h_hits += 1
                has_op = True
        return min(3.6, 1.2 * h_hits) + min(1.8, 0.6 * g_hits), (h_hits > 0 or g_hits > 0 or has_op)

    def _inspect_body(
        stmts: Sequence[ast.stmt],
        *,
        direct_only: bool = False,
    ) -> tuple[str | None, float, ast.stmt | None]:
        best_kind: str | None = None
        best_score = 0.0
        best_stmt: ast.stmt | None = None

        def _visit(block: Sequence[ast.stmt], *, in_loop: bool, nested_branch: bool) -> None:
            nonlocal best_kind, best_score, best_stmt
            for st in block:
                if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if isinstance(st, ast.Return):
                    if not nested_branch:
                        if _is_sentinel(st.value):
                            if 5.0 > best_score:
                                best_kind, best_score, best_stmt = "return_sentinel", 5.0, st
                        elif 4.0 > best_score:
                            best_kind, best_score, best_stmt = "return", 4.0, st
                    continue
                if isinstance(st, ast.Raise):
                    if not nested_branch and 4.6 > best_score:
                        best_kind, best_score, best_stmt = "raise", 4.6, st
                    continue
                if isinstance(st, (ast.Continue, ast.Break)):
                    if not in_loop and not nested_branch and 2.6 > best_score:
                        best_kind, best_score, best_stmt = "loop_exit", 2.6, st
                    continue
                if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
                    callee = _safe_unparse(st.value.func).lower()
                    if any(h in callee for h in call_hints) and 3.8 > best_score:
                        best_kind, best_score, best_stmt = "alt_call", 3.8, st
                elif isinstance(st, ast.Assign):
                    if isinstance(st.value, ast.Call):
                        callee = _safe_unparse(st.value.func).lower()
                        if any(h in callee for h in call_hints) and 3.8 > best_score:
                            best_kind, best_score, best_stmt = "alt_call", 3.8, st
                    elif not nested_branch and _is_sentinel(st.value) and 3.0 > best_score:
                        best_kind, best_score, best_stmt = "alt_assign", 3.0, st
                elif isinstance(st, (ast.With, ast.AsyncWith)):
                    _visit(st.body, in_loop=in_loop, nested_branch=nested_branch)
                elif not direct_only:
                    if isinstance(st, ast.If):
                        _visit(st.body, in_loop=in_loop, nested_branch=True)
                        _visit(st.orelse, in_loop=in_loop, nested_branch=True)
                    elif isinstance(st, try_types):
                        _visit(st.body, in_loop=in_loop, nested_branch=True)
                        for h in st.handlers:
                            _visit(h.body, in_loop=in_loop, nested_branch=True)
                        _visit(st.orelse, in_loop=in_loop, nested_branch=True)
                        _visit(st.finalbody, in_loop=in_loop, nested_branch=True)
                    elif isinstance(st, (ast.For, ast.AsyncFor, ast.While)):
                        _visit(st.body, in_loop=True, nested_branch=True)
                        _visit(st.orelse, in_loop=in_loop, nested_branch=True)
                    elif match_type is not None and isinstance(st, match_type):
                        for case in getattr(st, "cases", ()):
                            _visit(case.body, in_loop=in_loop, nested_branch=True)

        _visit(stmts, in_loop=False, nested_branch=False)
        return best_kind, best_score, best_stmt

    def _format_else_exit_label(exit_stmt: ast.stmt | None) -> str:
        if isinstance(exit_stmt, ast.Return):
            if exit_stmt.value is None:
                return "else: return"
            val_node = exit_stmt.value.func if isinstance(exit_stmt.value, ast.Call) else exit_stmt.value
            val_txt = " ".join(_safe_unparse(val_node).split()).strip()
            if isinstance(exit_stmt.value, ast.Call) and val_txt:
                val_txt += "()"
            return f"else: {_compact(f'return {val_txt}', limit=max_len - 6)}" if val_txt else "else: return"
        if isinstance(exit_stmt, ast.Raise):
            if exit_stmt.exc is None:
                return "else: raise"
            exc_node = exit_stmt.exc.func if isinstance(exit_stmt.exc, ast.Call) else exit_stmt.exc
            exc_txt = " ".join(_safe_unparse(exc_node).split()).strip()
            return f"else: {_compact(f'raise {exc_txt}', limit=max_len - 6)}" if exc_txt else "else: raise"
        return "else: exit"

    def _collect_fn(fn_node: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[tuple[int, str], ...]:
        candidates: list[tuple[float, int, str]] = []

        def _walk_block(
            stmts: Sequence[ast.stmt],
            depth: int,
            *,
            is_elif: bool = False,
            closure_prefix: str = "",
        ) -> None:
            for st in stmts:
                if isinstance(st, ast.ClassDef):
                    continue
                if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if include_closures and not closure_prefix:
                        _walk_block(st.body, depth + 1, closure_prefix=f"{st.name}: ")
                    continue
                if isinstance(st, ast.If):
                    raw_cond = " ".join(_safe_unparse(st.test).split()).strip()
                    action_kind: str | None = None
                    cond_score = 0.0
                    is_guarded_if = bool(raw_cond and raw_cond != "TYPE_CHECKING" and not _is_main_guard(st.test))
                    if is_guarded_if:
                        action_kind, action_score, _ = _inspect_body(st.body)
                        cond_score, has_signal = _cond_signal(st.test, raw_cond)
                        if action_kind is not None:
                            if (
                                action_kind in ("return_sentinel", "return", "raise", "loop_exit")
                                or (action_kind == "alt_call" and has_signal)
                                or (action_kind == "alt_assign" and cond_score >= 1.8)
                            ):
                                depth_bonus = 1.0 if depth == 0 else (0.5 if depth == 1 else 0.0)
                                compact = _compact(raw_cond)
                                concise_bonus = 0.4 if len(raw_cond) <= max_len else 0.0
                                kw = "elif" if is_elif else "if"
                                candidates.append(
                                    (
                                        action_score + cond_score + depth_bonus + concise_bonus,
                                        int(st.lineno),
                                        f"{closure_prefix}{kw} {compact}",
                                    )
                                )
                    if any(isinstance(child, cf_types) for child in st.body):
                        _walk_block(st.body, depth + 1, closure_prefix=closure_prefix)
                    if len(st.orelse) == 1 and isinstance(st.orelse[0], ast.If):
                        next_is_elif = st.orelse[0].col_offset == st.col_offset
                        _walk_block(
                            st.orelse,
                            depth if next_is_elif else depth + 1,
                            is_elif=next_is_elif,
                            closure_prefix=closure_prefix,
                        )
                    elif st.orelse:
                        if is_guarded_if:
                            else_kind, else_score, else_stmt = _inspect_body(st.orelse, direct_only=True)
                            if (
                                else_kind in ("return_sentinel", "raise")
                                or (else_kind == "return" and action_kind is None)
                            ) and else_stmt is not None:
                                depth_bonus = 0.8 if depth == 0 else (0.4 if depth == 1 else 0.0)
                                else_lbl = _format_else_exit_label(else_stmt)
                                candidates.append(
                                    (
                                        else_score + 0.5 * cond_score + depth_bonus,
                                        int(else_stmt.lineno),
                                        f"{closure_prefix}{else_lbl}",
                                    )
                                )
                        _walk_block(st.orelse, depth + 1, closure_prefix=closure_prefix)
                elif isinstance(st, try_types):
                    _walk_block(st.body, depth, closure_prefix=closure_prefix)
                    for h in st.handlers:
                        exc_lbl = (
                            "except"
                            if h.type is None
                            else f"except {_compact(' '.join(_safe_unparse(h.type).split()).strip())}"
                        )
                        depth_bonus = 0.6 if depth == 0 else (0.3 if depth == 1 else 0.0)
                        candidates.append((5.8 + depth_bonus, int(h.lineno), f"{closure_prefix}{exc_lbl}"))
                        _walk_block(h.body, depth + 1, closure_prefix=closure_prefix)
                    _walk_block(st.orelse, depth + 1, closure_prefix=closure_prefix)
                    _walk_block(st.finalbody, depth + 1, closure_prefix=closure_prefix)
                elif isinstance(st, (ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)):
                    _walk_block(st.body, depth + 1, closure_prefix=closure_prefix)
                    if hasattr(st, "orelse"):
                        _walk_block(st.orelse, depth + 1, closure_prefix=closure_prefix)
                elif match_type is not None and isinstance(st, match_type):
                    for case in getattr(st, "cases", ()):
                        _walk_block(case.body, depth + 1, closure_prefix=closure_prefix)

        _walk_block(fn_node.body, 0)
        if not candidates:
            return ()

        by_line: dict[int, tuple[float, str]] = {}
        for sc, ln, lbl in candidates:
            prev = by_line.get(ln)
            if prev is None or sc > prev[0] or (sc == prev[0] and lbl < prev[1]):
                by_line[ln] = (sc, lbl)

        ranked_raw = sorted(by_line.items(), key=lambda item: (-round(item[1][0], 6), item[0], item[1][1]))
        seen_labels: set[str] = set()
        top: list[tuple[int, tuple[float, str]]] = []
        for item in ranked_raw:
            lbl = item[1][1]
            if lbl in seen_labels:
                continue
            seen_labels.add(lbl)
            top.append(item)
            if len(top) >= max_per_event:
                break
        top.sort(key=lambda item: (item[0], item[1][1]))
        return tuple((ln, lbl) for ln, (_sc, lbl) in top)

    fn_nodes: list[ast.FunctionDef | ast.AsyncFunctionDef] = []

    def _collect_defs(stmts: Sequence[ast.stmt]) -> None:
        for st in stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_nodes.append(st)
            elif isinstance(st, ast.ClassDef):
                _collect_defs(st.body)
            elif isinstance(st, ast.If):
                _collect_defs(st.body)
                _collect_defs(st.orelse)
            elif isinstance(st, try_types):
                _collect_defs(st.body)
                for h in st.handlers:
                    _collect_defs(h.body)
                _collect_defs(st.orelse)
                _collect_defs(st.finalbody)
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                _collect_defs(st.body)

    _collect_defs(tree.body)
    if not fn_nodes:
        return {}

    out: dict[str, tuple[tuple[int, str], ...]] = {}
    for ev in callables:
        ev_short = _seam_short_name(ev).rsplit(".", 1)[-1]
        exact_match: ast.FunctionDef | ast.AsyncFunctionDef | None = None
        fallback_match: ast.FunctionDef | ast.AsyncFunctionDef | None = None
        for node in fn_nodes:
            end_ln = getattr(node, "end_lineno", None) or node.lineno
            if ev.start_line <= node.lineno <= ev.end_line and end_ln <= ev.end_line:
                if node.name == ev_short:
                    if exact_match is None or node.lineno < exact_match.lineno:
                        exact_match = node
                elif fallback_match is None or node.lineno < fallback_match.lineno:
                    fallback_match = node
        matched_node = exact_match if exact_match is not None else fallback_match
        if matched_node is None:
            continue
        guards = _collect_fn(matched_node)
        if guards:
            out[ev.event_id] = guards
    return out


def _format_branch_guard_suffix(
    ev: SkeletonEvent,
    branch_guards: Mapping[str, Sequence[tuple[int, str]]] | None,
    *,
    include_line: bool = True,
) -> str:
    """Format compact branch-guard annotations (` # guards: L472(if lib is None), ...`)."""
    if not branch_guards or ev.kind not in ("func", "async_func", "method"):
        return ""
    guards = branch_guards.get(ev.event_id)
    if not guards:
        return ""
    parts: list[str] = []
    for ln, expr in guards:
        clean = " ".join(str(expr).split()).strip()
        if not clean:
            continue
        if include_line and ln > 0:
            parts.append(f"L{ln}({clean})")
        else:
            parts.append(f"({clean})")
    if not parts:
        return ""
    return " # guards: " + ", ".join(parts)


def _render_entry(
    ce: CompressedEvent,
    sources_by_path: Mapping[str, str],
    position_independent: bool = False,
    radiation_badges: bool = False,
    lines_by_path: Mapping[str, Sequence[str]] | None = None,
    call_edges: Mapping[str, Sequence[str]] | None = None,
    kind_by_id: Mapping[str, str] | None = None,
    line_by_id: Mapping[str, int] | None = None,
    short_path_by_path: Mapping[str, str] | None = None,
    branch_guards: Mapping[str, Sequence[tuple[int, str]]] | None = None,
) -> str:
    ev = ce.event
    if ce.mode == "full" and ev.path in sources_by_path:
        src_lines = lines_by_path[ev.path] if (lines_by_path is not None and ev.path in lines_by_path) else split_source_lines(sources_by_path[ev.path])
        body = "\n".join(src_lines[ev.start_line - 1 : ev.end_line])
        return f"\n{_render_head(ev, 'full')}\n{body}"
    entry = _render_head(ev, ce.mode, position_independent)
    if call_edges and ce.mode in ("stub", "addr"):
        entry += _format_call_edge_suffix(
            ev,
            call_edges,
            kind_by_id,
            line_by_id=line_by_id,
            short_path_by_path=short_path_by_path,
            include_line=not position_independent,
        )
    if branch_guards and ce.mode in ("stub", "addr"):
        entry += _format_branch_guard_suffix(
            ev,
            branch_guards,
            include_line=not position_independent,
        )
    if radiation_badges and ce.mode in ("stub", "addr") and ev.path in sources_by_path:
        pre_lines = lines_by_path.get(ev.path) if lines_by_path is not None else None
        rad = measure_event_radiation(ev, sources_by_path[ev.path], lines=pre_lines)
        if rad.badges:
            entry += " " + rad.format_badge()
    return entry


def collapse_elided_gap_runs(
    events: Sequence[SkeletonEvent | CompressedEvent],
    all_events_by_path: Mapping[str, Sequence[SkeletonEvent | CompressedEvent]],
) -> dict[str, list[tuple[int, int, int]]]:
    """Contiguous runs of elided entries per file, as `(start_line, end_line, count)` in line order.

    `events` are the entries that stay visible; every entry of `all_events_by_path` that is not
    among them (by `event_id`) is elided. Neighbouring elided entries with no visible entry
    starting between them form one run. Files without elided entries are left out.
    """
    kept_ids = {(e.event if isinstance(e, CompressedEvent) else e).event_id for e in events}
    runs: dict[str, list[tuple[int, int, int]]] = {}
    for path, all_evs in all_events_by_path.items():
        plain = [e.event if isinstance(e, CompressedEvent) else e for e in all_evs]
        plain.sort(key=lambda e: (e.start_line, e.end_line))
        out: list[tuple[int, int, int]] = []
        cur: list[int] | None = None
        seen: set[str] = set()
        for ev in plain:
            if ev.event_id in seen:
                continue
            seen.add(ev.event_id)
            if ev.event_id in kept_ids:
                if cur is not None:
                    out.append((cur[0], cur[1], cur[2]))
                    cur = None
                continue
            if cur is None:
                cur = [ev.start_line, ev.end_line, 1]
            else:
                cur[1] = max(cur[1], ev.end_line)
                cur[2] += 1
        if cur is not None:
            out.append((cur[0], cur[1], cur[2]))
        if out:
            runs[path] = out
    return runs


def _gap_marker(run: tuple[int, int, int]) -> str:
    start, end, count = run
    return f"# [-{max(1, end - start + 1)}L: L{start}-L{end}, {count} elided]"


def _render_collapsed_body(
    compressed: CompressedSkeleton,
    sources_by_path: Mapping[str, str],
    *,
    collapse_gaps: bool,
    suppress_repeat_headers: bool,
    all_events_by_path: Mapping[str, Sequence[SkeletonEvent | CompressedEvent]] | None,
    position_independent: bool = False,
    radiation_badges: bool = False,
    lines_by_path: Mapping[str, Sequence[str]] | None = None,
    call_edges: Mapping[str, Sequence[str]] | None = None,
    kind_by_id: Mapping[str, str] | None = None,
    line_by_id: Mapping[str, int] | None = None,
    short_path_by_path: Mapping[str, str] | None = None,
    branch_guards: Mapping[str, Sequence[tuple[int, str]]] | None = None,
) -> str:
    """Body lines for the opt-in compact rendering (gap markers and/or one path header per file run)."""
    by_path: dict[str, list[CompressedEvent]] = {}
    for ce in compressed.events:
        by_path.setdefault(ce.event.path, []).append(ce)

    # What stays a visible entry: everything, unless gaps collapse without a separate
    # `all_events_by_path` universe -- in that legacy mode contiguous `addr` runs are elided
    # (a lone `addr` between visible entries is cheaper than its marker and stays as it is).
    # When `all_events_by_path` IS supplied (e.g. budgeted packets/skeletons), every event in
    # `compressed.events` (including kept `addr` entries) stays visible and ONLY truly dropped
    # events from `all_events_by_path` collapse into gap markers.
    visible: set[str] = {ce.event.event_id for ce in compressed.events}
    lead: dict[str, list[str]] = {}            # path -> markers before its first rendered entry
    trail: dict[str, list[str]] = {}           # event_id -> markers right after that entry
    orphan: list[tuple[str, list[str]]] = []   # files with nothing left but markers
    if collapse_gaps:
        universe: dict[str, list[SkeletonEvent | CompressedEvent]] = {p: list(v) for p, v in by_path.items()}
        for p, evs in (all_events_by_path or {}).items():
            universe.setdefault(p, []).extend(evs)
        if all_events_by_path:
            present_addr: dict[str, CompressedEvent] = {}
            kept = list(compressed.events)
        else:
            present_addr = {ce.event.event_id: ce for ce in compressed.events if ce.mode == "addr"}
            kept = [ce for ce in compressed.events if ce.mode != "addr"]
        runs = collapse_elided_gap_runs(kept, universe)
        for p, p_runs in runs.items():
            plain = {(e.event if isinstance(e, CompressedEvent) else e).event_id: (e.event if isinstance(e, CompressedEvent) else e) for e in universe[p]}
            kept_p = sorted((ce.event for ce in kept if ce.event.path == p), key=lambda e: (e.start_line, e.end_line))
            markers: list[tuple[int, str]] = []
            for run in p_runs:
                if run[2] == 1 and present_addr:
                    lone = next(
                        (e for e in plain.values() if e.event_id in present_addr and (e.start_line, e.end_line) == run[:2]),
                        None,
                    )
                    if lone is not None:
                        continue  # stays a plain `[addr]` line
                marker_txt = _gap_marker(run)
                gap_badges: list[str] = []
                for e in plain.values():
                    if run[0] <= e.start_line and e.end_line <= run[1]:
                        if e.event_id in present_addr:
                            visible.discard(e.event_id)
                        if radiation_badges and p in sources_by_path and e.event_id not in visible:
                            pre_l = lines_by_path.get(p) if lines_by_path is not None else None
                            rad_e = measure_event_radiation(e, sources_by_path[p], lines=pre_l)
                            for b in rad_e.badges:
                                if b not in gap_badges:
                                    gap_badges.append(b)
                if gap_badges:
                    gap_badges.sort(key=lambda b: (0 if b.startswith("γ:") else 1, b))
                    marker_txt += " [" + " ".join(gap_badges[:4]) + "]"
                markers.append((run[0], marker_txt))
            for start, marker in markers:
                before = [e for e in kept_p if e.start_line <= start]
                still_shown = [ce for ce in by_path.get(p, []) if ce.event.event_id in visible]
                if before:
                    trail.setdefault(before[-1].event_id, []).append(marker)
                elif still_shown:
                    lead.setdefault(p, []).append(marker)
                else:
                    if not orphan or orphan[-1][0] != p:
                        orphan.append((p, []))
                    orphan[-1][1].append(marker)

    out: list[str] = []
    last_path: str | None = None

    def head_for(path: str) -> None:
        nonlocal last_path
        if suppress_repeat_headers and path != last_path:
            out.append(f"## {path}")
        last_path = path

    def tag(marker: str, path: str) -> str:
        return marker if suppress_repeat_headers else f"{marker} {path}"

    led: set[str] = set()
    for ce in compressed.events:
        ev = ce.event
        if ev.event_id not in visible:
            continue
        head_for(ev.path)
        if ev.path not in led:
            led.add(ev.path)
            out.extend(tag(m, ev.path) for m in lead.get(ev.path, ()))
        entry = _render_entry(
            ce,
            sources_by_path,
            position_independent,
            radiation_badges,
            lines_by_path,
            call_edges,
            kind_by_id,
            line_by_id,
            short_path_by_path,
            branch_guards,
        )
        if suppress_repeat_headers and ev.event_id.startswith(ev.path) and len(ev.event_id) > len(ev.path):
            if position_independent and ce.mode in ("stub", "addr"):
                entry = entry.replace(f"] {ev.event_id}", f"] {ev.event_id[len(ev.path):]}", 1)
            else:
                entry = entry.replace(f"] {ev.event_id} (L", f"] {ev.event_id[len(ev.path):]} (L", 1)
        out.append(entry)
        out.extend(tag(m, ev.path) for m in trail.get(ev.event_id, ()))
    for p, markers in orphan:
        head_for(p)
        out.extend(tag(m, p) for m in markers)
    return "\n".join(out)


def render_skeleton(
    compressed: CompressedSkeleton,
    sources_by_path: Mapping[str, str],
    *,
    collapse_gaps: bool = False,
    suppress_repeat_headers: bool = True,
    all_events_by_path: Mapping[str, Sequence[SkeletonEvent | CompressedEvent]] | None = None,
    position_independent: bool = False,
    blind: bool = False,
    blind_path_order: Sequence[str] | None = None,
    radiation_badges: bool = False,
    call_edges: Mapping[str, Sequence[str]] | None = None,
    branch_guards: Mapping[str, Sequence[tuple[int, str]]] | None = None,
    verbatim_on_bloat: bool = False,
) -> str:
    """Render skeleton text (or verbatim source on bloat).

    Header reports file tokens and rendered tokens unless `verbatim_on_bloat` emits raw source.

    `radiation_badges` appends boundary radiation badges to visible stub and addr lines
    when source is available. Blind rendering ignores this option.

    `call_edges` (optional, off by default): appends compact outgoing callable targets
    (` -> callee1, callee2`) to visible stub/addr declarations. Ignored in blind mode.

    `branch_guards` (optional, off by default): appends compact early-return / fallback /
    except guard annotations (` # guards: L471(if lib is None), ...`) to visible stub/addr
    callable declarations. Ignored in blind mode and on `full` entries.

    `suppress_repeat_headers` (on by default): a `## path` line opens each contiguous run of
    entries of one file and the entries under it drop the repeated path (`::Class.method`
    instead of `path::Class.method`), eliminating 11-26% repeated-path token overhead with zero
    semantic loss. Pass `suppress_repeat_headers=False` for flat per-line paths.

    `blind` (off by default): address-only alpha-normalized rendering (`## @F0 (.ext)`,
    `[BAND:addr] L1-L12`, and user identifiers stripped to `f0`, `v0`, `v1`, ... while keeping
    keywords, types, operators, and OS/IO/DB/crypto primitives intact) for unbiased security
    auditing and identifier-noise-free structural compression measurement.

    `position_independent` (off by default; 7-Zip BCJ style): `[BAND:stub]` / `[BAND:addr]` lines omit
    their volatile `(Lstart-Lend)`, so inserting lines near the top of a file leaves the rendered line
    of every untouched symbol below byte-identical. `full` entries keep their line range.

    `collapse_gaps` (opt-in, off by default): when `all_events_by_path` is provided, every entry
    retained in `compressed` (including compact `[BAND:addr]` entries) stays visible and each
    contiguous run of truly dropped/omitted entries becomes one marker
    `# [-{n_lines}L: L{s}-L{e}, {count} elided]`. Without `all_events_by_path`, contiguous runs of
    two or more `addr` entries collapse into markers.

    `verbatim_on_bloat` (opt-in, off by default): when `not blind`, `not compressed.sidechain_active`,
    `not position_independent`, no focused/task-pinned entries are present, and no events in
    `all_events_by_path` were omitted, compares the rendered skeleton against raw source(s):
    for a single file, emits clean raw source with zero wrapper (guaranteeing a `>= 1.00x` floor);
    for multiple files, emits `## path` sections preserving trailing newlines only when strictly
    cheaper (by tokens, or UTF-8 bytes on a tie) than the rendered skeleton.
    """
    if blind:
        from prism.blind_prime import render_blind_skeleton

        return render_blind_skeleton(
            compressed,
            sources_by_path,
            position_independent=position_independent,
            path_order=blind_path_order,
        ).text
    lines_by_path: dict[str, tuple[str, ...]] = (
        {p: split_source_lines(s) for p, s in sources_by_path.items()}
        if (radiation_badges or any(ce.mode == "full" for ce in compressed.events))
        else {}
    )
    kind_by_id: dict[str, str] | None = None
    line_by_id: dict[str, int] | None = None
    short_path_by_path: dict[str, str] | None = None
    if call_edges:
        kind_by_id = {ce.event.event_id: ce.event.kind for ce in compressed.events}
        line_by_id = {ce.event.event_id: ce.event.start_line for ce in compressed.events}
        known_paths: set[str] = {ce.event.path for ce in compressed.events}
        known_paths.update(sources_by_path.keys())
        if all_events_by_path:
            for p_key, evs in all_events_by_path.items():
                known_paths.add(p_key)
                for e in evs:
                    ev_obj = e.event if isinstance(e, CompressedEvent) else e
                    kind_by_id.setdefault(ev_obj.event_id, ev_obj.kind)
                    line_by_id.setdefault(ev_obj.event_id, ev_obj.start_line)
                    known_paths.add(ev_obj.path)
        for targets in call_edges.values():
            for tgt in targets:
                tp, sep, _ = tgt.partition("::")
                if sep and tp:
                    known_paths.add(tp)
        short_path_by_path = _build_short_path_labels(known_paths)
    if collapse_gaps or suppress_repeat_headers:
        body = _render_collapsed_body(
            compressed,
            sources_by_path,
            collapse_gaps=collapse_gaps,
            suppress_repeat_headers=suppress_repeat_headers,
            all_events_by_path=all_events_by_path,
            position_independent=position_independent,
            radiation_badges=radiation_badges,
            lines_by_path=lines_by_path,
            call_edges=call_edges,
            kind_by_id=kind_by_id,
            line_by_id=line_by_id,
            short_path_by_path=short_path_by_path,
            branch_guards=branch_guards,
        )
    else:
        body = "\n".join(
            _render_entry(
                ce,
                sources_by_path,
                position_independent,
                radiation_badges,
                lines_by_path,
                call_edges,
                kind_by_id,
                line_by_id,
                short_path_by_path,
                branch_guards,
            )
            for ce in compressed.events
        )
    paths = dict.fromkeys(ce.event.path for ce in compressed.events)
    if collapse_gaps and all_events_by_path:
        for p in all_events_by_path:
            paths.setdefault(p, None)
    raw = sum(estimate_tokens(sources_by_path[p]) for p in paths if p in sources_by_path) or compressed.raw_total_tokens
    shown = estimate_tokens(body)
    text = ""
    for _ in range(10):  # the header holds its own count; settle it (a digit more or less)
        header = (
            f"# PRISM SKELETON: {raw:,} tok in the files -> {shown:,} tok here ({raw / max(1, shown):.1f}x)"
            f" | sidechain {'on' if compressed.sidechain_active else 'off'}"
        )
        text = f"{header}\n{body}\n"
        counted = estimate_tokens(text)
        if counted == shown:
            break
        shown = counted
    if (
        verbatim_on_bloat
        and not compressed.sidechain_active
        and not position_independent
        and compressed.events
        and all(ce.reason in ("multiband_fit", "multiband_limit", "full_cheaper_than_stub") for ce in compressed.events)
    ):
        comp_paths = dict.fromkeys(ce.event.path for ce in compressed.events)
        if set(paths) == set(comp_paths) and all(p in sources_by_path for p in comp_paths):
            complete_events = True
            if all_events_by_path is not None:
                kept_ids = {ce.event.event_id for ce in compressed.events}
                for raw_evs in all_events_by_path.values():
                    for raw_ev in raw_evs:
                        ev_id = raw_ev.event.event_id if isinstance(raw_ev, CompressedEvent) else raw_ev.event_id
                        if ev_id not in kept_ids:
                            complete_events = False
                            break
                    if not complete_events:
                        break
            if complete_events:
                raw_sources = [sources_by_path[p] for p in comp_paths]
                if any(s for s in raw_sources):
                    if len(comp_paths) == 1:
                        verbatim = raw_sources[0]
                    else:
                        comp_path_list = list(comp_paths)
                        parts: list[str] = []
                        for idx, p in enumerate(comp_path_list):
                            src_p = sources_by_path[p]
                            parts.append(f"## {p}\n{src_p}")
                            if idx + 1 < len(comp_path_list):
                                parts.append("\n" if src_p.endswith(("\n", "\r")) else "\n\n")
                        verbatim = "".join(parts)
                    verbatim_tok = estimate_tokens(verbatim)
                    rendered_tok = estimate_tokens(text)
                    if rendered_tok > verbatim_tok or (
                        rendered_tok == verbatim_tok and len(text.encode("utf-8")) > len(verbatim.encode("utf-8"))
                    ):
                        return verbatim
    return text


def hydrate_spans(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
    requested_ids: Sequence[str],
) -> tuple[HydratedSpan, ...]:
    """The exact source lines of the requested entries, in request order; unknown ids are skipped.

    Accepts canonical full IDs (`path::symbol` / `path#heading`), and also resolves unambiguous
    short suffix IDs (`::symbol` / `#heading`) emitted under `## path` file headers (failing
    closed if a short suffix matches more than one file).

    A class comes back whole: its own lines and all its members'.
    """
    by_id = {e.event_id: e for e in events}
    suffix_matches: dict[str, list[SkeletonEvent]] = {}
    for e in events:
        if e.event_id.startswith(e.path):
            suf = e.event_id[len(e.path):]
            if suf:
                suffix_matches.setdefault(suf, []).append(e)
    out: list[HydratedSpan] = []
    for eid in requested_ids:
        ev = by_id.get(eid)
        if ev is None and eid in suffix_matches and len(suffix_matches[eid]) == 1:
            ev = suffix_matches[eid][0]
        if ev is None or ev.path not in sources_by_path:
            continue
        full_eid = ev.event_id
        end = ev.end_line
        if ev.kind == "class" or ev.container_end_line > end:
            end = max(
                [end, ev.container_end_line]
                + [m.end_line for m in events if m.path == ev.path and m.event_id.startswith(full_eid + ".")]
            )
        raw = "\n".join(split_source_lines(sources_by_path[ev.path])[ev.start_line - 1 : end])
        out.append(HydratedSpan(ev.event_id, ev.path, ev.start_line, end, raw, estimate_tokens(raw)))
    return tuple(out)


@dataclass(frozen=True)
class PrefixTurnResult:
    """KV-cache-aware turn output comparing append-only prefix stability vs. naive top re-renders."""

    turn_index: int
    prefix_sha256: str
    prefix_intact: bool
    cached_prefix_tokens: int
    appended_delta_tokens: int
    total_prompt_tokens: int
    effective_cached_cost: float
    naive_rerender_cost: float
    cache_savings_ratio: float
    prompt_text: str


class FrozenPrefixSession:
    """Append-only skeleton session that keeps KV prompt caches warm across intra-phase turns.

    - Turn 1 renders a deterministic base skeleton sorted by `(path, start_line, event_id)`
      and freezes its exact byte prefix (`prefix_sha256`).
    - Subsequent turns never rewrite bytes `0..len(prefix)`; hydrations, positional focus
      cues, and notes append strictly to the tail (deduplicated).
    - Call `reset_prefix(...)` only when crossing a phase or model-family switch where a KV
      cache does not transfer anyway.
    """

    def __init__(
        self,
        events: Sequence[SkeletonEvent],
        sources_by_path: Mapping[str, str],
        *,
        rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
        sidechain_key_ids: Sequence[str] = (),
        focus_ids: Sequence[str] = (),
        task: str = "",
        include_neighbors: bool = True,
        cache_read_weight: float = 0.10,
        cache_write_weight: float = 1.25,
    ) -> None:
        self.events = tuple(sorted(events, key=lambda e: (e.path, e.start_line, e.event_id)))
        self.sources_by_path = dict(sources_by_path)
        self.cache_read_weight = float(cache_read_weight)
        self.cache_write_weight = float(cache_write_weight)
        self.call_edges = extract_call_edges(self.events, self.sources_by_path) if include_neighbors else {}
        self.turn_index = 0
        self.prefix_busts = 0
        self.cache_hits = 0
        self._deltas: list[str] = []
        self._hydrated_seen: set[str] = set()
        self.frozen_prefix = ""
        self.prefix_sha256 = ""
        self.frozen_prefix_tokens = 0
        self._build_frozen_prefix(rack=rack, sidechain_key_ids=sidechain_key_ids, focus_ids=focus_ids, task=task)

    def _neighbors_for(self, key_ids: Sequence[str]) -> tuple[str, ...]:
        nb: set[str] = set()
        for kid in key_ids:
            nb.update(self.call_edges.get(kid, ()))
        return tuple(sorted(nb))

    def _build_frozen_prefix(
        self,
        *,
        rack: Mapping[str, BandCompressorSpec],
        sidechain_key_ids: Sequence[str],
        focus_ids: Sequence[str],
        task: str = "",
    ) -> None:
        comp = compress_skeleton(
            self.events,
            rack=rack,
            sidechain_key_ids=sidechain_key_ids,
            focus_ids=focus_ids,
            neighbor_ids=self._neighbors_for(sidechain_key_ids),
            task=task,
        )
        self.frozen_prefix = render_skeleton(comp, self.sources_by_path)
        self.prefix_sha256 = hashlib.sha256(self.frozen_prefix.encode("utf-8")).hexdigest()[:16]
        self.frozen_prefix_tokens = estimate_tokens(self.frozen_prefix)
        self._deltas = []
        full_ids = {ce.event.event_id for ce in comp.events if ce.mode == "full"}
        # A container (`class`, `struct`, `namespace`, `impl`) rendered `[full]` only emits its
        # header span when its methods/members were split into child events; do not mark it seen
        # unless every child member is also `[full]`, so whole-container hydration still works.
        self._hydrated_seen = {
            ce.event.event_id
            for ce in comp.events
            if ce.mode == "full"
            and not (
                ce.event.kind in ("class", "struct", "namespace", "impl", "module")
                and any(
                    other.event.event_id.startswith(ce.event.event_id + ".")
                    and other.event.event_id not in full_ids
                    for other in comp.events
                )
            )
        }

    def turn_one(self) -> PrefixTurnResult:
        """Emit Turn 1 (initial cache write of the frozen base skeleton)."""
        self.turn_index = 1
        cost = round(self.frozen_prefix_tokens * self.cache_write_weight, 1)
        return PrefixTurnResult(
            turn_index=1,
            prefix_sha256=self.prefix_sha256,
            prefix_intact=True,
            cached_prefix_tokens=0,
            appended_delta_tokens=self.frozen_prefix_tokens,
            total_prompt_tokens=self.frozen_prefix_tokens,
            effective_cached_cost=cost,
            naive_rerender_cost=cost,
            cache_savings_ratio=1.0,
            prompt_text=self.frozen_prefix,
        )

    def append_delta(
        self,
        *,
        hydrate_ids: Sequence[str] = (),
        focus_cue_ids: Sequence[str] = (),
        note: str = "",
    ) -> PrefixTurnResult:
        """Append tail-only deltas while keeping bytes `0..len(frozen_prefix)` 100% cache-intact."""
        if self.turn_index == 0:
            self.turn_one()

        prior_prompt = self.frozen_prefix + "".join(self._deltas)
        prior_tokens = estimate_tokens(prior_prompt)

        new_chunks: list[str] = []
        to_pull = [eid for eid in (*focus_cue_ids, *hydrate_ids) if eid not in self._hydrated_seen]
        if focus_cue_ids:
            nb = [n for n in self._neighbors_for(focus_cue_ids) if n not in self._hydrated_seen]
            cue_hdr = f"\n# +FOCUS_CUE (bias-free pointer): {', '.join(focus_cue_ids)}"
            if nb:
                cue_hdr += f" | 1-hop neighbors: {', '.join(nb[:6])}"
            new_chunks.append(cue_hdr + "\n")
        if to_pull:
            spans = hydrate_spans(self.events, self.sources_by_path, to_pull)
            for sp in spans:
                self._hydrated_seen.add(sp.event_id)
                new_chunks.append(f"\n# +HYDRATE {sp.event_id} (L{sp.start_line}-L{sp.end_line})\n{sp.source}\n")
        if note.strip():
            new_chunks.append(f"\n# +DELTA_NOTE\n{note.strip()}\n")

        delta_block = "".join(new_chunks)
        if delta_block:
            self._deltas.append(delta_block)

        self.turn_index += 1
        self.cache_hits += 1
        full_prompt = self.frozen_prefix + "".join(self._deltas)
        assert full_prompt.startswith(self.frozen_prefix)
        delta_tok = estimate_tokens(delta_block) if delta_block else 0
        total_tok = estimate_tokens(full_prompt)
        eff_cost = round(prior_tokens * self.cache_read_weight + delta_tok * 1.0, 1)
        naive_cost = round(total_tok * self.cache_write_weight, 1)
        savings = round(naive_cost / max(0.1, eff_cost), 2)
        return PrefixTurnResult(
            turn_index=self.turn_index,
            prefix_sha256=self.prefix_sha256,
            prefix_intact=True,
            cached_prefix_tokens=prior_tokens,
            appended_delta_tokens=delta_tok,
            total_prompt_tokens=total_tok,
            effective_cached_cost=eff_cost,
            naive_rerender_cost=naive_cost,
            cache_savings_ratio=savings,
            prompt_text=full_prompt,
        )

    def reset_prefix(
        self,
        *,
        rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
        sidechain_key_ids: Sequence[str] = (),
        focus_ids: Sequence[str] = (),
        task: str = "",
    ) -> PrefixTurnResult:
        """Intentionally rebuild the frozen prefix (use across phase/model switches)."""
        self.prefix_busts += 1
        self._build_frozen_prefix(rack=rack, sidechain_key_ids=sidechain_key_ids, focus_ids=focus_ids, task=task)
        self.turn_index += 1
        cost = round(self.frozen_prefix_tokens * self.cache_write_weight, 1)
        return PrefixTurnResult(
            turn_index=self.turn_index,
            prefix_sha256=self.prefix_sha256,
            prefix_intact=False,
            cached_prefix_tokens=0,
            appended_delta_tokens=self.frozen_prefix_tokens,
            total_prompt_tokens=self.frozen_prefix_tokens,
            effective_cached_cost=cost,
            naive_rerender_cost=cost,
            cache_savings_ratio=1.0,
            prompt_text=self.frozen_prefix,
        )


# ------------------------------------------------------------------ command line


def _is_sensitive_file(path: Path) -> bool:
    for part in path.parts:
        low = part.lower()
        if (
            low in _SENSITIVE_NAMES
            or low.startswith(".env.")
            or Path(low).suffix in _SENSITIVE_SUFFIXES
        ):
            return True
    return False


def _is_blocked_path(path: Path) -> bool:
    from prism.security_gate import _matches_deny_list

    return _is_sensitive_file(path) or _matches_deny_list(str(path))


def _walk(path: Path, skipped: Callable[[str, OSError | str], object] = lambda name, why: None) -> Iterator[Path]:
    """Yield supported non-sensitive files strictly inside `path` (refusing escaping/sensitive symlinks and >2 MB files).

    `skipped` gets the name of what is too large or can't be read, with the reason.
    """
    def _shut(exc: OSError) -> None:
        if exc.filename:
            p = Path(os.fsdecode(exc.filename))
            if not _is_blocked_path(p):
                s = p.as_posix()
                skipped(s if s.endswith("/") else f"{s}/", exc)

    if _is_blocked_path(path):
        return
    too_large = f"over {MAX_SOURCE_BYTES // 1_000_000} MB"
    try:
        st_path = path.stat()
        root_res = path.resolve()
        if stat.S_ISREG(st_path.st_mode):
            if not _is_blocked_path(root_res):
                if root_res.stat().st_size <= MAX_SOURCE_BYTES:
                    yield path
                else:
                    skipped(path.as_posix(), too_large)
            return
        candidates = sorted(
            p
            for p in files_below(path, lambda name: name in _SKIP_DIRS or name.startswith("."), _shut)
            if p.suffix.lower() in SUPPORTED_SKELETON_SUFFIXES or p.name in SUPPORTED_SKELETON_FILENAMES
        )
    except OSError as exc:
        skipped(path.as_posix(), exc)
        return
    for p in candidates:
        if _is_blocked_path(p):
            continue
        try:
            st_p = p.stat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            skipped(p.as_posix(), exc)
            continue
        if not stat.S_ISREG(st_p.st_mode):
            continue
        try:
            resolved = p.resolve()
            if not resolved.is_relative_to(root_res) or _is_blocked_path(resolved):
                continue
            if resolved.stat().st_size > MAX_SOURCE_BYTES:
                skipped(p.as_posix(), too_large)
                continue
        except OSError as exc:
            skipped(p.as_posix(), exc)
            continue
        yield p


@ends_quietly
def main(argv: Sequence[str] | None = None) -> int:
    _utf8_output()
    parser = argparse.ArgumentParser(
        prog="python -m prism",
        description="Print a token skeleton of code and Markdown files: one line per entry, with its line range.",
    )
    parser.add_argument("paths", nargs="+", type=Path, help="Files, or folders to walk for supported code and Markdown files.")
    parser.add_argument("--task", default="", help="What you are about to do; the entries that match it best are shown in full.")
    parser.add_argument("--key", action="append", default=[], help="An entry id to show in full while everything else shrinks (repeatable).")
    parser.add_argument("--focus", action="append", default=[], help="An entry id to show in full (repeatable).")
    parser.add_argument("--blind", action="store_true", help="Address-only alpha-normalized mode (strip user names & paths).")
    parser.add_argument("--radiation", action="store_true", default=False, help="Show radiation badges on stub and addr lines.")
    parser.add_argument("--flat", action="store_true", help="Emit flat per-line paths instead of grouped `## path` file headers.")
    args = parser.parse_args(argv)

    sources: dict[str, str] = {}
    left_out: dict[str, set[str]] = {}

    def skipped(name: str, why: OSError | str) -> None:
        left_out.setdefault(str(getattr(why, "strerror", None) or why), set()).add(name)

    for root in args.paths:
        try:
            root.stat()
        except OSError as exc:
            if _is_missing_path_error(exc):
                parser.error(f"no such file or folder: {root}")
            if not _is_blocked_path(root):
                skipped(root.as_posix(), exc)
            continue
        for f in _walk(root, skipped):
            try:
                sources[f.as_posix()] = read_text_file(f)
            except OSError as exc:
                skipped(f.as_posix(), exc)
    for why, names in left_out.items():
        print(f"Skipped {_first_names(sorted(names))}: {why}", file=sys.stderr)
    events = [ev for rel, src in sources.items() for ev in extract_skeleton(src, rel)]
    if not events:
        print("No supported code or Markdown entries found.", file=sys.stderr)
        return 1
    comp = compress_skeleton(
        events,
        sidechain_key_ids=args.key,
        focus_ids=args.focus,
        task=args.task,
        amortize_paths=not args.flat and not args.blind,
    )
    sys.stdout.write(render_skeleton(
        comp, sources, suppress_repeat_headers=not args.flat, blind=args.blind, radiation_badges=args.radiation,
    ))
    return 0


register_core_extractor("python", extract_python_skeleton)
register_core_extractor("ts", extract_ts_skeleton)
register_core_extractor("cpp", extract_cpp_skeleton)
register_core_extractor("compress", compress_skeleton)
register_core_extractor("extract", extract_skeleton)


if __name__ == "__main__":
    raise SystemExit(main())
