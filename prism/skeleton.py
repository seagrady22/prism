"""Prism Pre-LLM Token Skeleton — Multiband Compression, Relative Layer Ranking & Exact-Span Hydration.

Directly adapts audio arrangement engineering to token streams:
1. Pre-LLM Analysis -> Address-Tagged Event Skeleton (`extract_python_skeleton`, `extract_markdown_skeleton`):
   Compresses raw source files and prose documents into compact, address-tagged events
   before an LLM sees a single token (zero LLM cost, millisecond local CPU).
2. Relative Layer Ranking (`assign_relative_tiers`):
   Ranks events relatively within the current task into low/mid/high attention tiers
   rather than relying on rigid hardcoded byte cutoffs.
3. Multiband Compression + Sidechain Ducking (`compress_skeleton`):
   Applies independent per-band thresholds and ceilings (`DEFAULT_MULTIBAND_RACK`) so
   bloated low-end bands (monolith docs/process) are hard-limited while high-value seams
   (types/contracts/unit tests) stay crisp; when a high-priority transient hits
   (`sidechain_key_ids`, e.g., a failing test or seam error), competing background events
   automatically duck down to stub/address resolution so the key signal punches clean.
4. On-Demand Exact-Span Hydration (`hydrate_spans`):
   Once an agent reasons on the compact skeleton and picks exact event IDs to edit,
   hydrates ONLY those exact `file:L1-L2` line ranges back to 100% lossless raw source.
"""
from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from prism.envelope import (
    DEFAULT_MULTIBAND_RACK,
    BandCompressorSpec,
    multiband_compress_bands,
)

__all__ = [
    "SUPPORTED_SKELETON_SUFFIXES",
    "SkeletonEvent",
    "CompressedEvent",
    "CompressedSkeleton",
    "HydratedSpan",
    "PrefixTurnResult",
    "FrozenPrefixSession",
    "infer_se_band",
    "extract_python_skeleton",
    "extract_markdown_skeleton",
    "extract_ts_skeleton",
    "extract_rust_skeleton",
    "extract_sql_skeleton",
    "extract_file_skeleton",
    "extract_call_edges",
    "assign_relative_tiers",
    "compress_skeleton",
    "render_skeleton",
    "hydrate_spans",
]

SUPPORTED_SKELETON_SUFFIXES: frozenset[str] = frozenset({
    ".py", ".md", ".ts", ".tsx", ".js", ".jsx", ".rs", ".sql",
})

_WORD_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_COMMON_STOP = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "return", "self", "none",
    "true", "false", "def", "class", "import", "else", "elif", "not", "are", "was",
})


@dataclass(frozen=True)
class SkeletonEvent:
    """One address-tagged structural unit inside a pre-LLM Token Skeleton."""

    event_id: str          # e.g. "prism/envelope.py::sidechain_compress_signal" or "notes/06.md#section-2"
    path: str
    start_line: int        # 1-indexed inclusive
    end_line: int          # 1-indexed inclusive
    kind: str              # "func" | "async_func" | "class" | "const" | "heading"
    band: str              # one of SE_BIN_KEYS
    signature: str         # compact 1-line stub (signature + first docstring line)
    raw_tokens: int
    stub_tokens: int
    addr_tokens: int
    novelty_crest: float   # 0.0..1.0: lexical uniqueness / rare-concept density
    section_progress: float  # 0.0..1.0 position within file
    relative_tier: str = "mid"  # "high" | "mid" | "low" (set by assign_relative_tiers)


@dataclass(frozen=True)
class CompressedEvent:
    """A skeleton event with its multiband/sidechain-assigned resolution mode."""

    event: SkeletonEvent
    mode: str              # "full" | "stub" | "addr"
    tokens_used: int
    reason: str            # "sidechain_key" | "focus" | "multiband_fit" | "multiband_limit" | "sidechain_ducked"


@dataclass(frozen=True)
class CompressedSkeleton:
    """Result of multiband-compressing & sidechain-ducking a full Token Skeleton."""

    events: tuple[CompressedEvent, ...]
    raw_total_tokens: int
    compressed_total_tokens: int
    compression_ratio: float
    per_band_raw: Mapping[str, int]
    per_band_compressed: Mapping[str, int]
    sidechain_active: bool


@dataclass(frozen=True)
class HydratedSpan:
    """Exact, 100% lossless raw source span hydrated on demand from a skeleton address."""

    event_id: str
    path: str
    start_line: int
    end_line: int
    source: str
    tokens: int


def _est_tokens(text: str) -> int:
    return max(1, round(len(text.encode("utf-8")) / 4.0))


def _novelty_crest(text: str) -> float:
    words = [w.lower() for w in _WORD_RX.findall(text) if w.lower() not in _COMMON_STOP]
    if not words:
        return 0.0
    unique_ratio = len(set(words)) / len(words)
    long_ratio = sum(1 for w in words if len(w) >= 8) / len(words)
    return round(min(1.0, 0.65 * unique_ratio + 0.35 * long_ratio), 4)


def infer_se_band(path: str, *, kind: str = "", signature: str = "") -> str:
    """Infer the 12-band SE channel from repo path & AST kind."""
    low = path.replace("\\", "/").lower()
    sig_low = signature.lower()
    if low.endswith(".md"):
        if any(k in low for k in ("deploy", "infra", "ci", "devops")):
            return "DEVOPS"
        if any(k in low for k in ("backlog", "process", "agreement", "agents", "skill")):
            return "PROCESS"
        if any(k in low for k in ("frontend", "design", "ui")):
            return "INTERACTION"
        return "ARCH"
    if "test" in low:
        return "INTEGRATION" if any(k in low for k in ("e2e", "smoke", "integration")) else "UNIT"
    if low.endswith(".sql") or any(k in low for k in ("schema", "types", "contract", "protocol", "migration")) or "dataclass" in sig_low:
        return "TYPES"
    if any(k in low for k in ("router", "route", "endpoint", "openapi")) or "@router." in sig_low:
        return "CONTRACT"
    if low.startswith(("ui/", "web/", "frontend/")) or low.endswith((".tsx", ".jsx")):
        return "VIEW"
    if low.startswith(("api/", "server/", "bin/")) or low.endswith(".rs") and "main.rs" in low:
        return "CONTROLLER"
    return "MODEL"


def _first_doc_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else None
    if not doc:
        return ""
    first = doc.strip().splitlines()[0].strip()
    return first[:96] + ("..." if len(first) > 96 else "")


def extract_python_skeleton(
    source: str,
    path: str,
    *,
    band: str | None = None,
    include_registries: bool = False,
) -> tuple[SkeletonEvent, ...]:
    """Parse a Python source file into address-tagged SkeletonEvents (zero LLM).

    Set `include_registries=True` to also preserve top-level ALL_CAPS constants,
    `__all__`, and multi-line module registries alongside functions and classes.
    """
    lines = source.splitlines()
    total_lines = max(1, len(lines))
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ()

    events: list[SkeletonEvent] = []
    for node in tree.body:
        if not (hasattr(node, "lineno") and hasattr(node, "end_lineno")):
            continue
        decs_list = getattr(node, "decorator_list", ()) or ()
        start = min([int(node.lineno), *(int(d.lineno) for d in decs_list if hasattr(d, "lineno"))]) if include_registries else int(node.lineno)
        end = int(node.end_lineno)
        raw_chunk = "\n".join(lines[start - 1 : end])
        progress = round((start - 1) / total_lines, 3)

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = "async_func" if isinstance(node, ast.AsyncFunctionDef) else "func"
            args = ast.unparse(node.args)
            ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
            decs = " ".join(f"@{ast.unparse(d)}" for d in node.decorator_list)
            doc = _first_doc_line(node)
            prefix = f"{decs} " if decs else ""
            sig = f"{prefix}{'async ' if kind == 'async_func' else ''}def {node.name}({args}){ret}"
            if doc:
                sig += f"  # {doc}"
            eid = f"{path}::{node.name}"
        elif isinstance(node, ast.ClassDef):
            kind = "class"
            decs = " ".join(f"@{ast.unparse(d)}" for d in node.decorator_list) if include_registries else ""
            prefix = f"{decs} " if decs else ""
            methods = [b.name for b in node.body if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef))][:6]
            doc = _first_doc_line(node)
            m_str = f" [{', '.join(methods)}]" if methods else ""
            sig = f"{prefix}class {node.name}{m_str}"
            if doc:
                sig += f"  # {doc}"
            eid = f"{path}::{node.name}"
        elif include_registries and isinstance(node, (ast.Assign, ast.AnnAssign)):
            # Preserve module-level registries & constants (e.g. ALLOWED, ROUTES, DEFAULT_*, __all__)
            target_name = ""
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                target_name = node.target.id
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                target_name = node.targets[0].id
            span_lines = end - start + 1
            is_registry = bool(target_name) and (
                (target_name.isupper() and len(target_name) >= 3)
                or target_name == "__all__"
                or span_lines >= 4
            )
            if not is_registry:
                continue
            kind = "const"
            first_ln = lines[start - 1].strip()
            sig = first_ln[:110] + ("..." if len(first_ln) > 110 else "")
            if span_lines > 1:
                sig += f"  ({span_lines}L)"
            eid = f"{path}::{target_name}"
        else:
            continue

        ev_band = band or infer_se_band(path, kind=kind, signature=sig)
        addr_str = f"{eid} (L{start}-L{end})"
        events.append(
            SkeletonEvent(
                event_id=eid,
                path=path,
                start_line=start,
                end_line=end,
                kind=kind,
                band=ev_band,
                signature=sig,
                raw_tokens=_est_tokens(raw_chunk),
                stub_tokens=_est_tokens(f"{addr_str}: {sig}"),
                addr_tokens=_est_tokens(addr_str),
                novelty_crest=_novelty_crest(raw_chunk),
                section_progress=progress,
            )
        )
    return tuple(events)


def extract_markdown_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Slice a Markdown document by headings into address-tagged SkeletonEvents."""
    lines = source.splitlines()
    total_lines = max(1, len(lines))
    headings: list[tuple[int, str]] = []
    for i, ln in enumerate(lines, 1):
        if re.match(r"^#{1,3}\s+\S", ln):
            headings.append((i, ln.strip()))
    if not headings:
        headings = [(1, f"# {path}")]

    events: list[SkeletonEvent] = []
    for idx, (start, hdr) in enumerate(headings):
        end = headings[idx + 1][0] - 1 if idx + 1 < len(headings) else total_lines
        raw_chunk = "\n".join(lines[start - 1 : end])
        # First non-empty prose line after heading as compact contour
        body_lines = [l.strip() for l in lines[start:end] if l.strip() and not l.strip().startswith(("#", "|", "```"))]
        contour = (body_lines[0][:100] + "...") if body_lines and len(body_lines[0]) > 100 else (body_lines[0] if body_lines else "")
        slug = re.sub(r"[^a-z0-9]+", "-", hdr.lstrip("# ").lower()).strip("-") or f"s{idx + 1}"
        eid = f"{path}#{slug}"
        sig = f"{hdr} — {contour}" if contour else hdr
        ev_band = band or infer_se_band(path, kind="heading", signature=sig)
        addr_str = f"{eid} (L{start}-L{end})"
        events.append(
            SkeletonEvent(
                event_id=eid,
                path=path,
                start_line=start,
                end_line=end,
                kind="heading",
                band=ev_band,
                signature=sig,
                raw_tokens=_est_tokens(raw_chunk),
                stub_tokens=_est_tokens(f"{addr_str}: {sig}"),
                addr_tokens=_est_tokens(addr_str),
                novelty_crest=_novelty_crest(raw_chunk),
                section_progress=round((start - 1) / total_lines, 3),
            )
        )
    return tuple(events)


def _find_brace_block_end(lines: Sequence[str], start_idx: int) -> int:
    """Find 1-based inclusive end line for a brace-delimited block starting at 0-based `start_idx`."""
    depth = 0
    seen_open = False
    for idx in range(start_idx, len(lines)):
        ln = lines[idx]
        # Strip simple single-line comments to avoid stray braces in comments
        code = ln.split("//", 1)[0]
        for ch in code:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
                if seen_open and depth <= 0:
                    return idx + 1
        if not seen_open and code.rstrip().endswith(";"):
            return idx + 1
    return len(lines)


def _make_event(
    *,
    path: str,
    symbol: str,
    start: int,
    end: int,
    kind: str,
    sig: str,
    raw_chunk: str,
    total_lines: int,
    band: str | None = None,
) -> SkeletonEvent:
    eid = f"{path}::{symbol}"
    ev_band = band or infer_se_band(path, kind=kind, signature=sig)
    addr_str = f"{eid} (L{start}-L{end})"
    return SkeletonEvent(
        event_id=eid,
        path=path,
        start_line=start,
        end_line=end,
        kind=kind,
        band=ev_band,
        signature=sig,
        raw_tokens=_est_tokens(raw_chunk),
        stub_tokens=_est_tokens(f"{addr_str}: {sig}"),
        addr_tokens=_est_tokens(addr_str),
        novelty_crest=_novelty_crest(raw_chunk),
        section_progress=round((start - 1) / max(1, total_lines), 3),
    )


_TS_DECL_RX = re.compile(
    r"^(?:export\s+(?:default\s+)?)?"
    r"(?:(async)\s+)?"
    r"(function|class|interface|type|const|let)\s+"
    r"([A-Za-z_$][A-Za-z0-9_$]*)"
)


def extract_ts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract top-level functions, components, classes, interfaces & types from TS/TSX/JS/JSX."""
    lines = source.splitlines()
    total_lines = max(1, len(lines))
    events: list[SkeletonEvent] = []
    seen_names: set[str] = set()
    i = 0
    while i < len(lines):
        raw_ln = lines[i]
        # Top-level declarations only (no leading indent)
        if not raw_ln or raw_ln[0].isspace():
            i += 1
            continue
        m = _TS_DECL_RX.match(raw_ln)
        if not m:
            i += 1
            continue
        is_async, kw, name = m.group(1), m.group(2), m.group(3)
        # Skip trivial scalar consts unless exported, arrow/function, or multiline object
        if kw in ("const", "let"):
            is_interesting = (
                raw_ln.startswith("export ")
                or "=>" in raw_ln
                or "function" in raw_ln
                or raw_ln.rstrip().endswith(("{", "[", "("))
                or name.isupper()
            )
            if not is_interesting:
                i += 1
                continue
        start = i + 1
        end = _find_brace_block_end(lines, i)
        if kw == "type" and "{" not in raw_ln:
            # Scan to terminating semicolon for union/alias types
            end = start
            for k in range(i, len(lines)):
                if ";" in lines[k]:
                    end = k + 1
                    break
        sym = name if name not in seen_names else f"{name}_L{start}"
        seen_names.add(sym)
        kind = "class" if kw == "class" else "const" if kw in ("interface", "type", "const", "let") else ("async_func" if is_async else "func")
        ev_band = band or ("TYPES" if kw in ("interface", "type") else None)
        sig = raw_ln.strip()[:120]
        raw_chunk = "\n".join(lines[start - 1 : end])
        events.append(_make_event(path=path, symbol=sym, start=start, end=end, kind=kind, sig=sig, raw_chunk=raw_chunk, total_lines=total_lines, band=ev_band))
        i = max(i + 1, end)
    return tuple(events)


_RUST_DECL_RX = re.compile(
    r"^(?:pub(?:\([^)]*\))?\s+)?"
    r"(?:(async)\s+)?"
    r"(fn|struct|enum|trait|impl|const|static|mod)\s+"
    r"([A-Za-z_][A-Za-z0-9_<>:,\s]*?)(?:[(<{=;]|$)"
)


def extract_rust_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract top-level Rust functions, structs, enums, traits, impls & constants (zero external deps)."""
    lines = source.splitlines()
    total_lines = max(1, len(lines))
    events: list[SkeletonEvent] = []
    seen_names: set[str] = set()
    i = 0
    while i < len(lines):
        raw_ln = lines[i]
        if not raw_ln or raw_ln[0].isspace():
            i += 1
            continue
        # Capture preceding #[...] attribute / /// doc line start
        attr_start = i
        while attr_start > 0 and lines[attr_start - 1].lstrip().startswith(("#[", "///")):
            attr_start -= 1
        m = _RUST_DECL_RX.match(raw_ln)
        if not m:
            i += 1
            continue
        is_async, kw, raw_name = m.group(1), m.group(2), m.group(3).strip()
        clean_name = re.sub(r"\s+", "_", raw_name.split("<", 1)[0].strip()) or f"{kw}_L{i + 1}"
        start = attr_start + 1
        end = _find_brace_block_end(lines, i)
        sym = clean_name if clean_name not in seen_names else f"{clean_name}_L{start}"
        seen_names.add(sym)
        kind = "class" if kw in ("struct", "enum", "trait", "impl") else "const" if kw in ("const", "static", "mod") else ("async_func" if is_async else "func")
        ev_band = band or ("TYPES" if kw in ("struct", "enum", "trait") else None)
        doc_lines = [lines[k].strip()[3:].strip() for k in range(attr_start, i) if lines[k].lstrip().startswith("///")]
        sig = raw_ln.strip().rstrip("{").strip()[:115]
        if doc_lines:
            sig += f"  // {doc_lines[0][:70]}"
        raw_chunk = "\n".join(lines[start - 1 : end])
        events.append(_make_event(path=path, symbol=sym, start=start, end=end, kind=kind, sig=sig, raw_chunk=raw_chunk, total_lines=total_lines, band=ev_band))
        i = max(i + 1, end)
    return tuple(events)


_SQL_DECL_RX = re.compile(
    r"^\s*(CREATE\s+(?:OR\s+REPLACE\s+)?(?:UNIQUE\s+)?(?:TABLE|VIEW|MATERIALIZED\s+VIEW|INDEX|FUNCTION|TRIGGER)|ALTER\s+TABLE)\s+"
    r"(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"`]+)",
    re.IGNORECASE,
)


def extract_sql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract SQL DDL statements (CREATE TABLE/VIEW/INDEX/FUNCTION, ALTER TABLE) with exact line spans."""
    lines = source.splitlines()
    total_lines = max(1, len(lines))
    events: list[SkeletonEvent] = []
    seen_names: set[str] = set()
    i = 0
    while i < len(lines):
        m = _SQL_DECL_RX.match(lines[i])
        if not m:
            i += 1
            continue
        stmt_kind, obj_name = m.group(1).upper(), m.group(2).strip('"`')
        start = i + 1
        end = start
        for k in range(i, len(lines)):
            if ";" in lines[k]:
                end = k + 1
                break
            end = k + 1
        sym = obj_name if obj_name not in seen_names else f"{obj_name}_L{start}"
        seen_names.add(sym)
        sig = f"{stmt_kind} {obj_name}"
        raw_chunk = "\n".join(lines[start - 1 : end])
        events.append(_make_event(path=path, symbol=sym, start=start, end=end, kind="const", sig=sig, raw_chunk=raw_chunk, total_lines=total_lines, band=band or "TYPES"))
        i = max(i + 1, end)
    return tuple(events)


def extract_file_skeleton(
    source: str,
    path: str,
    *,
    band: str | None = None,
    include_registries: bool = True,
) -> tuple[SkeletonEvent, ...]:
    """Unified polyglot extractor across .py, .md, .ts/.tsx/.js/.jsx, .rs, and .sql."""
    suf = Path(path).suffix.lower()
    if suf == ".py":
        return extract_python_skeleton(source, path, band=band, include_registries=include_registries)
    if suf == ".md":
        return extract_markdown_skeleton(source, path, band=band)
    if suf in (".ts", ".tsx", ".js", ".jsx"):
        return extract_ts_skeleton(source, path, band=band)
    if suf == ".rs":
        return extract_rust_skeleton(source, path, band=band)
    if suf == ".sql":
        return extract_sql_skeleton(source, path, band=band)
    return ()


def extract_call_edges(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
) -> dict[str, tuple[str, ...]]:
    """Build intra-slice 1-hop reference/caller graph (`event_id -> connected event_ids`) without an LLM."""
    sym_to_ids: dict[str, list[str]] = {}
    for ev in events:
        if "::" not in ev.event_id:
            continue
        sym = ev.event_id.rsplit("::", 1)[1]
        if len(sym) >= 3:
            sym_to_ids.setdefault(sym, []).append(ev.event_id)

    adj: dict[str, set[str]] = {ev.event_id: set() for ev in events}
    for ev in events:
        src = sources_by_path.get(ev.path)
        if not src:
            continue
        body = "\n".join(src.splitlines()[ev.start_line - 1 : ev.end_line])
        tokens = set(_WORD_RX.findall(body))
        for tok in tokens:
            targets = sym_to_ids.get(tok)
            if not targets:
                continue
            for tid in targets:
                if tid != ev.event_id:
                    adj[ev.event_id].add(tid)
                    adj[tid].add(ev.event_id)
    return {k: tuple(sorted(v)) for k, v in adj.items() if v}


def assign_relative_tiers(events: Sequence[SkeletonEvent]) -> tuple[SkeletonEvent, ...]:
    """Rank events relatively within the current set into high/mid/low tiers (no fixed thresholds)."""
    if not events:
        return ()
    scores = [e.novelty_crest for e in events]
    order = sorted(range(len(events)), key=lambda i: scores[i])
    n = len(events)
    tier_by_idx: dict[int, str] = {}
    for rank, idx in enumerate(order):
        frac = (rank + 1) / n
        tier_by_idx[idx] = "low" if frac <= 1 / 3 else "mid" if frac <= 2 / 3 else "high"
    return tuple(
        SkeletonEvent(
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
            relative_tier=tier_by_idx[i],
        )
        for i, e in enumerate(events)
    )


def compress_skeleton(
    events: Sequence[SkeletonEvent],
    *,
    rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
    sidechain_key_ids: Sequence[str] = (),
    focus_ids: Sequence[str] = (),
    neighbor_ids: Sequence[str] = (),
) -> CompressedSkeleton:
    """Run Multiband Compression + Sidechain Ducking over a Token Skeleton.

    - Each SE band receives its own compressed token ceiling via `multiband_compress_bands`.
    - `sidechain_key_ids` (e.g., failing tests or seam errors) always stay `"full"` (0 dB),
      and when active they sidechain-duck competing non-key bands down to `"stub"` or `"addr"`.
    - `neighbor_ids` (1-hop callers/callees from `extract_call_edges`) stay at least `"stub"`
      even when sidechain ducking is active so signature changes never blindside callers.
    """
    ranked = assign_relative_tiers(events)
    keys = set(sidechain_key_ids)
    focus = set(focus_ids)
    neighbors = set(neighbor_ids)
    sidechain_active = bool(keys)

    # 1. Measure raw tokens per band & compute per-band multiband ceilings
    raw_by_band: dict[str, int] = {}
    for e in ranked:
        raw_by_band[e.band] = raw_by_band.get(e.band, 0) + e.raw_tokens
    mb = multiband_compress_bands(raw_by_band, rack=rack)

    # 2. Allocate mode ("full" | "stub" | "addr") within each band's multiband ceiling
    remaining = dict(mb.per_band_compressed)
    # Priority: sidechain keys -> explicit focus -> call-graph neighbors -> high relative_tier -> mid -> low
    tier_pri = {"high": 0, "mid": 1, "low": 2}
    order = sorted(
        range(len(ranked)),
        key=lambda i: (
            0 if ranked[i].event_id in keys else 1 if ranked[i].event_id in focus else 2 if ranked[i].event_id in neighbors else 3,
            tier_pri.get(ranked[i].relative_tier, 1),
            -ranked[i].novelty_crest,
        ),
    )

    chosen: dict[int, CompressedEvent] = {}
    for i in order:
        ev = ranked[i]
        if ev.event_id in keys:
            chosen[i] = CompressedEvent(ev, "full", ev.raw_tokens, "sidechain_key")
            remaining[ev.band] = max(0, remaining.get(ev.band, 0) - ev.raw_tokens)
            continue
        if ev.event_id in focus:
            chosen[i] = CompressedEvent(ev, "full", ev.raw_tokens, "focus")
            remaining[ev.band] = max(0, remaining.get(ev.band, 0) - ev.raw_tokens)
            continue

        # Sidechain active: duck non-key background events immediately, but protect 1-hop call neighbors at stub!
        if sidechain_active:
            if ev.event_id in neighbors:
                chosen[i] = CompressedEvent(ev, "stub", ev.stub_tokens, "neighbor_guard")
                remaining[ev.band] = max(0, remaining.get(ev.band, 0) - ev.stub_tokens)
            elif ev.relative_tier == "high" and remaining.get(ev.band, 0) >= ev.stub_tokens:
                chosen[i] = CompressedEvent(ev, "stub", ev.stub_tokens, "sidechain_ducked")
                remaining[ev.band] -= ev.stub_tokens
            else:
                chosen[i] = CompressedEvent(ev, "addr", ev.addr_tokens, "sidechain_ducked")
                remaining[ev.band] = max(0, remaining.get(ev.band, 0) - ev.addr_tokens)
            continue

        # Normal multiband allocation inside this band's own ceiling
        rem = remaining.get(ev.band, 0)
        # Hard-limited bands (ratio >= 8) stay at stub/addr unless explicitly focused
        spec = rack.get(ev.band, BandCompressorSpec(4_000, 3.0, 12_000))
        if spec.ratio < 8.0 and ev.relative_tier == "high" and rem >= ev.raw_tokens:
            chosen[i] = CompressedEvent(ev, "full", ev.raw_tokens, "multiband_fit")
            remaining[ev.band] -= ev.raw_tokens
        elif rem >= ev.stub_tokens:
            chosen[i] = CompressedEvent(ev, "stub", ev.stub_tokens, "multiband_limit")
            remaining[ev.band] -= ev.stub_tokens
        else:
            chosen[i] = CompressedEvent(ev, "addr", ev.addr_tokens, "multiband_limit")
            remaining[ev.band] = max(0, rem - ev.addr_tokens)

    ordered_events = tuple(chosen[i] for i in range(len(ranked)))
    comp_by_band: dict[str, int] = {}
    for ce in ordered_events:
        comp_by_band[ce.event.band] = comp_by_band.get(ce.event.band, 0) + ce.tokens_used

    raw_total = sum(raw_by_band.values())
    comp_total = sum(comp_by_band.values())
    return CompressedSkeleton(
        events=ordered_events,
        raw_total_tokens=raw_total,
        compressed_total_tokens=comp_total,
        compression_ratio=round(raw_total / max(1, comp_total), 2),
        per_band_raw=raw_by_band,
        per_band_compressed=comp_by_band,
        sidechain_active=sidechain_active,
    )


def render_skeleton(compressed: CompressedSkeleton, sources_by_path: Mapping[str, str]) -> str:
    """Render a multiband-compressed skeleton ready for pre-LLM prompt injection."""
    lines = [
        f"# PRISM TOKEN SKELETON ({compressed.raw_total_tokens:,} -> {compressed.compressed_total_tokens:,} tok, "
        f"{compressed.compression_ratio:.2f}x | sidechain={'ON' if compressed.sidechain_active else 'OFF'})",
    ]
    for ce in compressed.events:
        ev = ce.event
        tag = f"[{ev.band}:{ce.mode}]"
        if ce.mode == "full" and ev.path in sources_by_path:
            src_lines = sources_by_path[ev.path].splitlines()
            body = "\n".join(src_lines[ev.start_line - 1 : ev.end_line])
            lines.append(f"\n{tag} {ev.event_id} (L{ev.start_line}-L{ev.end_line})\n{body}")
        elif ce.mode == "stub":
            lines.append(f"{tag} {ev.event_id} (L{ev.start_line}-L{ev.end_line}): {ev.signature}")
        else:
            lines.append(f"{tag} {ev.event_id} (L{ev.start_line}-L{ev.end_line})")
    return "\n".join(lines) + "\n"


def hydrate_spans(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
    requested_ids: Sequence[str],
) -> tuple[HydratedSpan, ...]:
    """Assemble/hydrate ONLY the exact requested skeleton addresses back to 100% lossless raw source."""
    by_id = {e.event_id: e for e in events}
    out: list[HydratedSpan] = []
    for eid in requested_ids:
        ev = by_id.get(eid)
        if ev is None or ev.path not in sources_by_path:
            continue
        src_lines = sources_by_path[ev.path].splitlines()
        raw = "\n".join(src_lines[ev.start_line - 1 : ev.end_line])
        out.append(
            HydratedSpan(
                event_id=ev.event_id,
                path=ev.path,
                start_line=ev.start_line,
                end_line=ev.end_line,
                source=raw,
                tokens=_est_tokens(raw),
            )
        )
    return tuple(out)


# ------------------------------------------------ Frozen-Prefix / Append-Only Delta KV-Cache Renderer


@dataclass(frozen=True)
class PrefixTurnResult:
    """KV-cache-aware turn output proving prefix stability vs. naive prefix-busting re-renders."""

    turn_index: int
    prefix_sha256: str
    prefix_intact: bool
    cached_prefix_tokens: int
    appended_delta_tokens: int
    total_prompt_tokens: int
    effective_cached_cost: float     # cached_prefix * cache_read + delta * fresh (Turn 1 = prefix * cache_write)
    naive_rerender_cost: float       # what mutating the prefix from the top would cost (total * cache_write)
    cache_savings_ratio: float
    prompt_text: str


class FrozenPrefixSession:
    """Append-only skeleton session that keeps KV prompt caches warm across intra-phase turns.

    Solving the Prefix Churn Trap:
    - Turn 1 renders a deterministic base skeleton sorted by `(path, start_line, event_id)`
      and freezes its exact byte prefix (`prefix_sha256`).
    - Subsequent turns NEVER reorder or mutate bytes `0..len(prefix)`; instead, hydrations,
      sidechain focus cues, and user notes append strictly to the tail (deduplicated).
    - Call `reset_prefix(...)` ONLY when crossing a phase or model-family switch where KV cache
      does not transfer anyway (e.g. `Attack (high) -> Sustain (fast) -> Release (skeptic)`).
    """

    def __init__(
        self,
        events: Sequence[SkeletonEvent],
        sources_by_path: Mapping[str, str],
        *,
        rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
        sidechain_key_ids: Sequence[str] = (),
        focus_ids: Sequence[str] = (),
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
        self._build_frozen_prefix(rack=rack, sidechain_key_ids=sidechain_key_ids, focus_ids=focus_ids)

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
    ) -> None:
        comp = compress_skeleton(
            self.events,
            rack=rack,
            sidechain_key_ids=sidechain_key_ids,
            focus_ids=focus_ids,
            neighbor_ids=self._neighbors_for(sidechain_key_ids),
        )
        self.frozen_prefix = render_skeleton(comp, self.sources_by_path)
        self.prefix_sha256 = hashlib.sha256(self.frozen_prefix.encode("utf-8")).hexdigest()[:16]
        self.frozen_prefix_tokens = _est_tokens(self.frozen_prefix)
        self._deltas = []
        self._hydrated_seen = {ce.event.event_id for ce in comp.events if ce.mode == "full"}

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
        prior_tokens = _est_tokens(prior_prompt)

        new_chunks: list[str] = []
        # Hydrate requested + cue spans only if not already present in prefix or prior deltas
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
        delta_tok = _est_tokens(delta_block) if delta_block else 0
        total_tok = _est_tokens(full_prompt)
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
    ) -> PrefixTurnResult:
        """Intentionally rebuild the frozen prefix (use across phase/model switches)."""
        self.prefix_busts += 1
        self._build_frozen_prefix(rack=rack, sidechain_key_ids=sidechain_key_ids, focus_ids=focus_ids)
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
