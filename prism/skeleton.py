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
import re
import sys
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterator, Mapping, Sequence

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

from prism.lang_builtin import (
    _CPP_SUFFIXES,
    _GO_MASK_RX,
    _ZIG_MASK_RX,
    _mask_code,
    extract_cpp_skeleton,
    extract_go_skeleton,
    extract_markdown_skeleton,
    extract_rust_skeleton,
    extract_sql_skeleton,
    extract_ts_skeleton,
    extract_zig_skeleton,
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


def _def_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    decs = " ".join(f"@{ast.unparse(d)}" for d in node.decorator_list)
    ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    sig = f"{decs + ' ' if decs else ''}{'async ' if isinstance(node, ast.AsyncFunctionDef) else ''}def {node.name}({ast.unparse(node.args)}){ret}"
    doc = _first_doc_line(node)
    return sig + (f"  # {doc}" if doc else "")


def _class_signature(node: ast.ClassDef) -> str:
    decs = " ".join(f"@{ast.unparse(d)}" for d in node.decorator_list)
    bases = [ast.unparse(b) for b in node.bases] + [ast.unparse(k) for k in node.keywords]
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
            add(", ".join(ast.unparse(t).strip("()") for t in targets), "const", start, end, _first_line(node, lines))
        elif isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'":
            add("__main__", "block", start, end, _first_line(node, lines))
        else:
            add(f"{type(node).__name__.lower()}@L{node.lineno}", "block", start, end, _first_line(node, lines))
    return events


def extract_python_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """One entry per top-level statement of a Python file, plus one per method of each class.

    A file that does not parse becomes a single `path::__file__` entry covering all of it.
    """
    lines = _split_lines_lf(source)
    if not lines:
        return ()
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        msg = getattr(exc, "msg", None) or str(exc)
        lineno = getattr(exc, "lineno", None)
        sig = f"(not parsed: {msg} at line {lineno})" if lineno else f"(not parsed: {msg})"
        return (_make_event(path, f"{path}::__file__", "file", 1, len(lines), sig, lines, band),)
    evs = tuple(_statement_events(tree.body, path, lines, band))
    if not evs:
        nonblank = [idx for idx, ln in enumerate(lines) if ln.strip()]
        if nonblank:
            first_ln = lines[nonblank[0]].strip()
            return (_make_event(path, f"{path}::__comments__", "doc", nonblank[0] + 1, nonblank[-1] + 1, _clip(first_ln), lines, band),)
    return evs



# Bind all 1,246 lazy polyglot extractors directly into module scope
# (preserves dir(), hasattr(), direct imports, and monkeypatch.setattr).
_MOD_GLOBALS = globals()
for _export_name, (_mod_name, _fn_name) in LANG_WRAPPERS.items():
    _MOD_GLOBALS[_export_name] = make_lazy_extractor(_export_name, _mod_name, _fn_name)
del _export_name, _mod_name, _fn_name


def extract_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Entries of a supported source or Markdown file, by its suffix; other files have none."""
    if source.startswith("\ufeff"):
        source = source.lstrip("\ufeff")
    fn_name = resolve_extractor_name(path, source)
    if fn_name is None:
        return ()
    fn = _MOD_GLOBALS.get(fn_name)
    if fn is None:
        return ()
    return fn(source, path, band=band)



extract_file_skeleton = extract_skeleton


_CALL_EDGE_DECL_RX = re.compile(
    r"^\s*(?:(?:export|pub|async|static|inline)\s+)*(?:def|class|function|fn|struct)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)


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
    sym_to_ids: dict[str, list[str]] = {}
    for ev in events:
        if "::" not in ev.event_id or ev.kind in ("doc", "imports", "block"):
            continue
        raw_sym = ev.event_id.rsplit("::", 1)[1].split("@", 1)[0]
        short_sym = raw_sym.rsplit(".", 1)[-1]
        for sym in {raw_sym, short_sym}:
            if len(sym) >= 3 and sym not in (
                "imports", "__doc__", "__main__", "__file__", "__init__",
                "extern_c", "anonymous_namespace", "_fields", "static_assert", "using",
            ):
                sym_to_ids.setdefault(sym, []).append(ev.event_id)

    if not sym_to_ids:
        return {}

    lines_by_path: dict[str, list[str]] = {
        path: split_source_lines(src) for path, src in sources_by_path.items() if src
    }
    adj: dict[str, set[str]] = {ev.event_id: set() for ev in events}
    for ev in events:
        file_lines = lines_by_path.get(ev.path)
        if not file_lines:
            continue
        own_raw = ev.event_id.rsplit("::", 1)[1].split("@", 1)[0] if "::" in ev.event_id else ""
        own_short = own_raw.rsplit(".", 1)[-1]
        own_syms = {s for s in (own_raw, own_short) if s}
        ev_lines = file_lines[ev.start_line - 1 : ev.end_line]
        # Strip own declared symbol from its declaration line(s) so two unrelated `def main()`
        # functions across different files never fabricate a phantom call edge to each other.
        tokens: set[str] = set()
        for ln in ev_lines:
            ln_toks = set(_WORD_RX.findall(ln))
            if own_short and own_short in ln_toks:
                m_decl = _CALL_EDGE_DECL_RX.match(ln)
                if m_decl is not None and m_decl.group(1) == own_short:
                    ln_toks -= own_syms
            tokens |= ln_toks
        for tok in tokens:
            targets = sym_to_ids.get(tok)
            if not targets:
                continue
            for tid in targets:
                if tid != ev.event_id:
                    adj[ev.event_id].add(tid)
                    if not directed:
                        adj[tid].add(ev.event_id)
    return {k: tuple(sorted(v)) for k, v in adj.items() if v}


# ------------------------------------------------------------------ ranking and compression


def assign_relative_tiers(events: Sequence[SkeletonEvent]) -> tuple[SkeletonEvent, ...]:
    """Rank events against each other into high/mid/low thirds by novelty (no fixed thresholds)."""
    if not events:
        return ()
    order = sorted(range(len(events)), key=lambda i: events[i].novelty_crest)
    n = len(events)
    tier_by_idx: dict[int, str] = {}
    for rank, idx in enumerate(order):
        frac = (rank + 1) / n
        tier_by_idx[idx] = "low" if frac <= 1 / 3 else "mid" if frac <= 2 / 3 else "high"
    return tuple(replace(e, relative_tier=tier_by_idx[i]) for i, e in enumerate(events))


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


def compress_skeleton(
    events: Sequence[SkeletonEvent],
    *,
    rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
    sidechain_key_ids: Sequence[str] = (),
    focus_ids: Sequence[str] = (),
    neighbor_ids: Sequence[str] = (),
    task: str = "",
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

    tier_pri = {"high": 0, "mid": 1, "low": 2}
    order = sorted(
        range(len(ranked)),
        key=lambda i: (
            0 if is_key[i] else 1 if is_focus[i] else 2 if is_neighbor[i] else 3,
            -relevance[i],
            tier_pri.get(ranked[i].relative_tier, 1),
            -ranked[i].novelty_crest,
        ),
    )

    def take(i: int, mode: str, reason: str) -> None:
        ev = ranked[i]
        cost = {"full": ev.full_tokens, "stub": ev.stub_tokens, "addr": ev.addr_tokens}[mode]
        chosen[i] = CompressedEvent(ev, mode, cost, reason)
        remaining[ev.band] = max(0, remaining.get(ev.band, 0) - cost)

    chosen: dict[int, CompressedEvent] = {}
    for i in order:
        ev = ranked[i]
        rem = remaining.get(ev.band, 0)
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
                take(i, "stub" if detail and rem >= ev.stub_tokens else "addr", "sidechain_ducked")
            continue
        spec = rack.get(ev.band, BandCompressorSpec(4_000, 3.0, 12_000))
        if task_terms:
            if relevance[i] > 0 and task_fulls < _TASK_FULL and rem >= ev.full_tokens:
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
            if spec.ratio < 8.0 and tier_allowed and ev.kind in _NOVEL_FULL_KINDS and rem >= ev.full_tokens:
                take(i, "full", "multiband_fit")
                continue
        if rem >= ev.stub_tokens:
            take(i, "stub", "multiband_limit")
        else:
            take(i, "addr", "multiband_limit")

    ordered = tuple(chosen[i] for i in range(len(ranked)))
    comp_by_band: dict[str, int] = {}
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


def _render_entry(
    ce: CompressedEvent,
    sources_by_path: Mapping[str, str],
    position_independent: bool = False,
    radiation_badges: bool = False,
    lines_by_path: Mapping[str, Sequence[str]] | None = None,
) -> str:
    ev = ce.event
    if ce.mode == "full" and ev.path in sources_by_path:
        src_lines = lines_by_path[ev.path] if (lines_by_path is not None and ev.path in lines_by_path) else split_source_lines(sources_by_path[ev.path])
        body = "\n".join(src_lines[ev.start_line - 1 : ev.end_line])
        return f"\n{_render_head(ev, 'full')}\n{body}"
    entry = _render_head(ev, ce.mode, position_independent)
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
) -> str:
    """Body lines for the opt-in compact rendering (gap markers and/or one path header per file run)."""
    by_path: dict[str, list[CompressedEvent]] = {}
    for ce in compressed.events:
        by_path.setdefault(ce.event.path, []).append(ce)

    # What stays a visible entry: everything, unless gaps collapse -- then `addr` entries are elided
    # (a lone `addr` between visible entries is cheaper than its marker and stays as it is).
    visible: set[str] = {ce.event.event_id for ce in compressed.events}
    lead: dict[str, list[str]] = {}            # path -> markers before its first rendered entry
    trail: dict[str, list[str]] = {}           # event_id -> markers right after that entry
    orphan: list[tuple[str, list[str]]] = []   # files with nothing left but markers
    if collapse_gaps:
        universe: dict[str, list[SkeletonEvent | CompressedEvent]] = {p: list(v) for p, v in by_path.items()}
        for p, evs in (all_events_by_path or {}).items():
            universe.setdefault(p, []).extend(evs)
        present_addr = {ce.event.event_id: ce for ce in compressed.events if ce.mode == "addr"}
        kept = [ce for ce in compressed.events if ce.mode != "addr"]
        runs = collapse_elided_gap_runs(kept, universe)
        for p, p_runs in runs.items():
            plain = {(e.event if isinstance(e, CompressedEvent) else e).event_id: (e.event if isinstance(e, CompressedEvent) else e) for e in universe[p]}
            kept_p = sorted((ce.event for ce in kept if ce.event.path == p), key=lambda e: (e.start_line, e.end_line))
            markers: list[tuple[int, str]] = []
            for run in p_runs:
                if run[2] == 1:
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
                        if radiation_badges and p in sources_by_path:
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
        entry = _render_entry(ce, sources_by_path, position_independent, radiation_badges, lines_by_path)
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
) -> str:
    """The skeleton as text. Its header gives the files' tokens and the tokens of this text.

    `radiation_badges` appends boundary radiation badges to visible stub and addr lines
    when source is available. Blind rendering ignores this option.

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

    `collapse_gaps` (opt-in, off by default): each contiguous run of elided entries (two or more
    `addr` entries, plus any entry of `all_events_by_path` that was gated out of `compressed`)
    becomes one marker `# [-{n_lines}L: L{s}-L{e}, {count} elided]`.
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
        )
    else:
        body = "\n".join(
            _render_entry(ce, sources_by_path, position_independent, radiation_badges, lines_by_path)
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
    name = path.name.lower()
    return (
        name in _SENSITIVE_NAMES
        or name.startswith(".env.")
        or path.suffix.lower() in _SENSITIVE_SUFFIXES
    )


def _walk(path: Path) -> Iterator[Path]:
    """Yield supported non-sensitive files strictly inside `path` (refusing escaping/sensitive symlinks and >2 MB files)."""
    from prism.security_gate import _matches_deny_list

    def _is_blocked(p: Path) -> bool:
        return _is_sensitive_file(p) or _matches_deny_list(str(p))

    if path.is_file():
        try:
            resolved = path.resolve()
            if not _is_blocked(path) and not _is_blocked(resolved) and resolved.stat().st_size <= MAX_SOURCE_BYTES:
                yield path
        except OSError:
            pass
        return
    root_res = path.resolve()
    for p in sorted(path.rglob("*")):
        rel_parts = p.relative_to(path).parts
        if any(part in _SKIP_DIRS or part.startswith(".") for part in rel_parts[:-1]):
            continue
        if not p.is_file() or _is_blocked(p):
            continue
        if p.suffix.lower() not in SUPPORTED_SKELETON_SUFFIXES and p.name not in SUPPORTED_SKELETON_FILENAMES:
            continue
        try:
            resolved = p.resolve()
            if not resolved.is_relative_to(root_res):
                continue
            if _is_blocked(resolved):
                continue
            if resolved.stat().st_size > MAX_SOURCE_BYTES:
                continue
        except OSError:
            continue
        yield p


def main(argv: Sequence[str] | None = None) -> int:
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
    for root in args.paths:
        if not root.exists():
            parser.error(f"no such file or folder: {root}")
        for f in _walk(root):
            sources[f.as_posix()] = f.read_text(encoding="utf-8", errors="replace")
    events = [ev for rel, src in sources.items() for ev in extract_skeleton(src, rel)]
    if not events:
        print("No supported code or Markdown entries found.", file=sys.stderr)
        return 1
    comp = compress_skeleton(events, sidechain_key_ids=args.key, focus_ids=args.focus, task=args.task)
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
