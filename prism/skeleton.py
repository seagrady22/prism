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
import re
from dataclasses import dataclass
from typing import Mapping, Sequence

from prism.envelope import (
    DEFAULT_MULTIBAND_RACK,
    BandCompressorSpec,
    multiband_compress_bands,
)

__all__ = [
    "SkeletonEvent",
    "CompressedEvent",
    "CompressedSkeleton",
    "HydratedSpan",
    "infer_se_band",
    "extract_python_skeleton",
    "extract_markdown_skeleton",
    "assign_relative_tiers",
    "compress_skeleton",
    "render_skeleton",
    "hydrate_spans",
]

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
    if any(k in low for k in ("schema", "types", "contract", "protocol")) or "dataclass" in sig_low:
        return "TYPES"
    if any(k in low for k in ("router", "route", "endpoint", "openapi")) or "@router." in sig_low:
        return "CONTRACT"
    if low.startswith(("ui/", "web/", "frontend/")) or low.endswith((".tsx", ".jsx")):
        return "VIEW"
    if low.startswith(("api/", "server/", "bin/")):
        return "CONTROLLER"
    return "MODEL"


def _first_doc_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else None
    if not doc:
        return ""
    first = doc.strip().splitlines()[0].strip()
    return first[:96] + ("..." if len(first) > 96 else "")


def extract_python_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Parse a Python source file into address-tagged SkeletonEvents (zero LLM)."""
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
        start, end = int(node.lineno), int(node.end_lineno)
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
            methods = [b.name for b in node.body if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef))][:6]
            doc = _first_doc_line(node)
            m_str = f" [{', '.join(methods)}]" if methods else ""
            sig = f"class {node.name}{m_str}"
            if doc:
                sig += f"  # {doc}"
            eid = f"{path}::{node.name}"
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
) -> CompressedSkeleton:
    """Run Multiband Compression + Sidechain Ducking over a Token Skeleton.

    - Each SE band receives its own compressed token ceiling via `multiband_compress_bands`.
    - `sidechain_key_ids` (e.g., failing tests or seam errors) always stay `"full"` (0 dB),
      and when active they sidechain-duck competing non-key bands down to `"stub"` or `"addr"`.
    """
    ranked = assign_relative_tiers(events)
    keys = set(sidechain_key_ids)
    focus = set(focus_ids)
    sidechain_active = bool(keys)

    # 1. Measure raw tokens per band & compute per-band multiband ceilings
    raw_by_band: dict[str, int] = {}
    for e in ranked:
        raw_by_band[e.band] = raw_by_band.get(e.band, 0) + e.raw_tokens
    mb = multiband_compress_bands(raw_by_band, rack=rack)

    # 2. Allocate mode ("full" | "stub" | "addr") within each band's multiband ceiling
    remaining = dict(mb.per_band_compressed)
    # Priority: sidechain keys -> explicit focus -> high relative_tier -> mid -> low
    tier_pri = {"high": 0, "mid": 1, "low": 2}
    order = sorted(
        range(len(ranked)),
        key=lambda i: (
            0 if ranked[i].event_id in keys else 1 if ranked[i].event_id in focus else 2,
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

        # Sidechain active: duck non-key background events immediately so key punches clean!
        if sidechain_active:
            if ev.relative_tier == "high" and remaining.get(ev.band, 0) >= ev.stub_tokens:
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
