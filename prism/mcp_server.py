"""Zero-dependency Blue-Team-hardened MCP stdio server (JSON-RPC 2.0) for Prism.

Exposes 5 ultra-lean, strictly read-only filesystem tools (< 1,000 tokens total schema):
  1. ``prism_skeleton``  — Compress files into addressed token skeletons (Python, C/C++, TS/JS, Rust, SQL, Markdown).
  2. ``prism_hydrate``   — Lossless byte-exact span hydration via ``hydrate_spans`` before editing.
  3. ``prism_session``   — Stateful KV-cache ``FrozenPrefixSession`` (start | delta | status | close, LRU-bounded).
  4. ``prism_spectrum``  — Measure tokens, BND%, Shannon entropy H, rework risk R, and skeleton compression ratio.
  5. ``prism_packet``    — Build a bounded multi-file context packet for a task under a token budget.

Run over stdio::

    python3 -m prism.mcp_server --root /path/to/repo
    # or via PRISM_ALLOWED_ROOTS=/path/a:/path/b prism-mcp

All JSON-RPC 2.0 frames are emitted as newline-delimited UTF-8 JSON to ``stdout``.
No diagnostics or logs are ever written to ``stdout`` (debug logs go strictly to ``stderr``).
Zero third-party dependencies (100% Python standard library + ``prism`` core).
"""
from __future__ import annotations

import argparse
from collections import Counter, OrderedDict
from dataclasses import dataclass
import importlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import threading
from typing import Any, Callable, Mapping, Sequence, TextIO

from prism.bands import (
    DEFAULT_MULTIBAND_RACK,
    SE_BIN_KEYS,
    BandCompressorSpec,
)
from prism.skeleton import (
    CompressedEvent,
    CompressedSkeleton,
    FrozenPrefixSession,
    SkeletonEvent,
    compress_skeleton,
    estimate_tokens,
    extract_call_edges,
    extract_cpp_skeleton,
    extract_skeleton,
    hydrate_spans,
    infer_se_band,
    render_skeleton,
)

__all__ = [
    "SERVER_NAME",
    "SERVER_VERSION",
    "DEFAULT_PROTOCOL_VERSION",
    "SUPPORTED_PROTOCOL_VERSIONS",
    "MAX_FILE_BYTES",
    "MAX_TOTAL_BYTES",
    "MAX_FILES_PER_CALL",
    "MAX_SESSIONS",
    "TOOL_DEFINITIONS",
    "SecurityError",
    "PrismMCPServer",
    "serve_stdio",
    "main",
]

SERVER_NAME = "prism-mcp"
SERVER_VERSION = "0.1.0"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
SUPPORTED_PROTOCOL_VERSIONS: frozenset[str] = frozenset(
    {
        "2024-11-05",
        "2025-03-26",
        "2025-06-18",
        "2025-11-25",
    }
)

SERVER_INSTRUCTIONS = (
    "Prism token-skeleton MCP server (read-only). Survey large/multi-file targets with "
    "prism_skeleton or prism_packet, hydrate exact lines with prism_hydrate before editing, "
    "hold KV-cache prefixes with prism_session, and measure BND%/H/R with prism_spectrum."
)

# ---------------------------------------------------------------------------
# Blue-Team Security Limits & Unconditional Deny-List
# ---------------------------------------------------------------------------

MAX_FILE_BYTES = 1_000_000      # 1 MB per-file hard ceiling
MAX_TOTAL_BYTES = 4_000_000     # 4 MB aggregate per-call ceiling
MAX_FILES_PER_CALL = 64         # max files per tool invocation
MAX_SESSIONS = 16               # LRU-bounded in-memory FrozenPrefixSession cap
MAX_SESSION_TURNS = 128         # cap per-session delta appends
MAX_NOTE_CHARS = 16_384         # cap note length on session delta
MAX_BUDGET_TOKENS = 128_000     # upper bound for prism_packet budget_tokens
MIN_BUDGET_TOKENS = 128         # lower bound for prism_packet budget_tokens
MIN_MAX_TOKENS = 64             # lower bound for prism_skeleton max_tokens
DEFAULT_PACKET_BUDGET = 4_000

_SESSION_ID_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

_DENY_EXACT_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".secrets",
        ".claude.json",
    }
)
_ALLOW_ENV_EXCEPTIONS: frozenset[str] = frozenset({".env.example"})
_DENY_SUFFIXES: tuple[str, ...] = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".db",
    ".db-wal",
    ".db-shm",
    ".sqlite",
    ".sqlite-wal",
    ".sqlite-shm",
    ".sqlite3",
    ".sqlite3-wal",
    ".sqlite3-shm",
)
_DENY_KEY_PREFIXES: tuple[str, ...] = (
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "id_dsa",
)
_EXTRA_CPP_SUFFIXES: frozenset[str] = frozenset({".c", ".cxx", ".hh", ".hxx"})


class SecurityError(ValueError):
    """Raised when a path or input violates Blue-Team confinement or deny-list rules."""


def _split_components_lower(raw_path: str) -> list[str]:
    norm = raw_path.replace("\\", "/")
    return [part.lower() for part in norm.split("/") if part and part != "."]


def _matches_deny_list(raw_path: str) -> bool:
    """Return True if ANY component or basename violates the unconditional deny-list."""
    parts = _split_components_lower(raw_path)
    if not parts:
        return False

    # Block .claude/projects anywhere in path (case-insensitive)
    for idx in range(len(parts) - 1):
        if parts[idx] == ".claude" and parts[idx + 1] == "projects":
            return True

    # Block any directory or file segment matching .secrets*, .claude.json, or .env* (except .env.example)
    for part in parts:
        if part == ".secrets" or part.startswith(".secrets."):
            return True
        if part == ".claude.json":
            return True
        if part == ".env" or (part.startswith(".env.") and part not in _ALLOW_ENV_EXCEPTIONS):
            return True

    base = parts[-1]
    if base in _ALLOW_ENV_EXCEPTIONS:
        return False
    if base in _DENY_EXACT_NAMES:
        return True
    if any(base.endswith(suf) for suf in _DENY_SUFFIXES):
        return True
    if any(base.startswith(pfx) for pfx in _DENY_KEY_PREFIXES):
        return True
    return False


def _is_within_root(real_path: str, real_root: str) -> bool:
    try:
        return os.path.commonpath([real_path, real_root]) == real_root
    except ValueError:
        return False


def _resolve_roots(
    cli_roots: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """Resolve allowed root directories via ``os.path.realpath``.

    Precedence: explicit ``cli_roots`` > ``PRISM_ALLOWED_ROOTS`` env var > current working directory.
    """
    raw_entries: list[str] = []
    if cli_roots:
        raw_entries = [str(r).strip() for r in cli_roots if str(r).strip()]
    else:
        env_map = env if env is not None else os.environ
        env_raw = env_map.get("PRISM_ALLOWED_ROOTS", "").strip()
        if env_raw:
            raw_entries = [p.strip() for p in env_raw.split(os.pathsep) if p.strip()]
        else:
            raw_entries = [os.getcwd()]

    roots: list[str] = []
    seen: set[str] = set()
    for entry in raw_entries:
        expanded = os.path.expanduser(entry)
        real = os.path.realpath(expanded)
        if not os.path.isdir(real):
            if cli_roots:
                raise ValueError(f"Allowed root does not exist or is not a directory: {entry!r}")
            continue
        if real not in seen:
            seen.add(real)
            roots.append(real)

    if not roots:
        raise ValueError("No valid allowed root directories configured.")
    return tuple(roots)


def _build_root_aliases(roots: Sequence[str]) -> dict[str, str]:
    """Assign collision-free short aliases for multi-root canonical labels (never leaking host paths)."""
    aliases: dict[str, str] = {}
    used: Counter[str] = Counter()
    for root in roots:
        base = os.path.basename(root.rstrip(os.sep)) or "root"
        used[base] += 1
        aliases[root] = base if used[base] == 1 else f"{base}_{used[base]}"
    return aliases


# ---------------------------------------------------------------------------
# Pure-Stdlib 12-Pole Spectrum & Entropy Engine (parity with lab.spectrum)
# ---------------------------------------------------------------------------

_TOK_RX = re.compile(
    r"\n[ \t]*"
    r"|==|!=|<=|>=|->|:=|\*\*|//"
    r"|[A-Za-z_][A-Za-z0-9_]*"
    r"|\d+(?:\.\d+)?"
    r"|[^\sA-Za-z0-9_]"
)
_SEMANTIC_TOK_RX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$|^\d+(?:\.\d+)?$")
_POLES_12: tuple[str, ...] = (
    "ENT", "SET", "BND", "GEN", "TRN", "END", "LNK", "SEP", "ORD", "MAG", "TRU", "ERR",
)
_FRONTEND_SUFFIXES: tuple[str, ...] = (".ts", ".tsx", ".js", ".jsx", ".css", ".html")

_STDLIB_ANOMALY_WORDS = frozenset({
    "error", "err", "fatal", "panic", "fail", "failed", "failure", "oom",
    "deadlock", "corrupt", "corruption", "crash", "exception", "raise",
    "warn", "warning", "timeout", "expired", "retry", "drift", "noise",
    "bug", "defect", "invalid", "missing", "overflow", "blocked", "stuck",
})

_STDLIB_POLE_LEXICONS: tuple[tuple[str, frozenset[str]], ...] = (
    ("ERR", _STDLIB_ANOMALY_WORDS | frozenset({"false", "clutter", "mud", "loss", "gap", "mismatch"})),
    ("TRU", frozenset({
        "true", "ok", "info", "valid", "pass", "passed", "clean", "exact", "lossless",
        "signal", "clarity", "fidelity", "assert", "verify", "test", "check", "confirm",
        "coherence", "pure", "crisp", "truth", "proof", "invariant", "green", "ready",
    })),
    ("MAG", frozenset({
        "ratio", "gain", "strength", "depth", "weight", "mass", "volume", "size", "count",
        "total", "sum", "mean", "peak", "db", "log", "log10", "log2", "abs", "norm", "cost",
        "budget", "score", "level", "power", "energy", "over", "desired", "coeff", "alpha",
        "beta", "scale", "magnitude", "spend", "tokens", "height", "width", "radius",
    })),
    ("ORD", frozenset({
        "time", "ts", "ms", "tick", "step", "steps", "index", "idx", "i", "j", "pos", "rank",
        "order", "phase", "freq", "frequency", "octave", "octaves", "period", "rate", "fps",
        "age", "before", "after", "next", "prev", "range", "sort", "sorted", "len", "n", "t",
        "dt", "start", "first", "last", "lifetime", "timeline", "sequence", "series",
    })),
    ("SEP", frozenset({
        "split", "sep", "separate", "filter", "diff", "delta", "if", "elif", "else", "or",
        "not", "except", "slice", "chunk", "band", "bands", "bin", "bins", "prism", "refract",
        "branch", "fork", "cut", "contrast", "partition", "mask", "screen", "notch",
    })),
    ("LNK", frozenset({
        "link", "links", "bind", "join", "merge", "connect", "attach", "pair", "pairs", "match",
        "in", "is", "as", "with", "and", "from", "import", "for", "sync", "lock", "chord",
        "chords", "bridge", "edge", "edges", "cause", "relate", "hook", "wire", "route", "seam",
    })),
    ("END", frozenset({
        "stop", "end", "close", "exit", "break", "clear", "drop", "trim", "prune", "kill",
        "release", "decay", "mute", "muted", "attenuate", "reduce", "drain", "delete", "remove",
        "pop", "pass", "none", "null", "floor", "zero", "zeros", "cancel", "collapse", "quit",
    })),
    ("TRN", frozenset({
        "transform", "map", "shift", "move", "flow", "compress", "compressed", "duck", "ducked",
        "ducking", "sidechain", "envelop", "envelope", "modulate", "modulator", "carrier",
        "advect", "project", "convert", "encode", "decode", "parse", "sample", "eval",
        "evaluate", "compute", "calculate", "update", "run", "dispatch", "relay", "rotate",
        "sweep", "pump", "sculpt", "shape", "shaped", "fft", "rfft", "irfft", "dft",
    })),
    ("GEN", frozenset({
        "create", "make", "build", "init", "new", "add", "emit", "spawn", "open", "attack",
        "rise", "grow", "inject", "write", "render", "compose", "hydrate", "hydrated", "expand",
        "yield", "return", "generate", "start_level", "boost", "surge", "splat", "seed",
    })),
    ("BND", frozenset({
        "threshold", "limit", "limiter", "bound", "bounds", "ceiling", "cap", "max", "min",
        "clip", "clamp", "wall", "walls", "guard", "rule", "rules", "schema", "contract",
        "type", "types", "class", "def", "float", "int", "str", "bool", "protocol", "frame",
        "scope", "border", "baffle", "piston", "gate", "spec", "profile", "config", "hdr",
        "interface", "readonly", "export", "string", "number", "boolean", "record", "promise",
        "struct", "enum", "trait", "optional", "nullable", "typedef", "dataclass", "frozen",
    })),
    ("SET", frozenset({
        "list", "dict", "set", "tuple", "array", "asarray", "mapping", "np", "numpy", "ones",
        "all", "group", "pool", "graph", "repo", "spectrum", "field", "stream", "events",
        "gains", "curves", "nodes", "files", "rack", "deck", "hub", "basin", "tank", "grid",
        "matrix", "table", "vocab", "corpus", "skeleton", "context", "cluster", "cloud",
    })),
)


def _shannon_entropy(items: Sequence[str]) -> float:
    """Exact Shannon entropy in bits per symbol (0.0 for empty input)."""
    n = len(items)
    if n == 0:
        return 0.0
    counts = Counter(items)
    return round(-sum((c / n) * math.log2(c / n) for c in counts.values()), 3)


def _stdlib_classify_pole(tok: str) -> str:
    if tok.startswith("\n"):
        return "BND"
    if tok[0].isdigit():
        return "MAG"
    if tok in ("{", "}", "[", "]"):
        return "SET"
    if tok in ("(", ")", ":", "'", '"', "`", "\\"):
        return "BND"
    if tok in (",", ";", "!=", "<", ">", "<=", ">="):
        return "SEP"
    if tok in (".", "==", "@"):
        return "LNK"
    if tok in ("+", "+="):
        return "GEN"
    if tok in ("-", "-="):
        return "END"
    if tok in ("=", "->", ":=", "*", "/", "//", "**", "%", "|", "&", "^", "~"):
        return "TRN"
    if tok == "!":
        return "ERR"

    low = tok.lower()
    parts = [p for p in re.split(r"[_-]+", low) if p]
    for pole, vocab in _STDLIB_POLE_LEXICONS:
        if low in vocab:
            return pole
    for pole, vocab in _STDLIB_POLE_LEXICONS:
        if any(p in vocab for p in parts):
            return pole
    if len(tok) >= 2 and tok[0].isupper() and any(c.islower() for c in tok[1:]):
        return "BND"
    return "ENT"


def _stdlib_assess_spectrum(text: str, path: str) -> dict[str, Any]:
    """Pure-stdlib 12-pole spectroscopy with exact parity to ``lab.spectrum.assess_rework_risk``."""
    toks = _TOK_RX.findall(text)
    sem_toks = [t for t in toks if _SEMANTIC_TOK_RX.match(t)]
    n = len(sem_toks)
    h_bits = _shannon_entropy(toks)
    if n == 0:
        return {
            "engine": "prism.stdlib",
            "lex_tokens": len(toks),
            "semantic_tokens": 0,
            "shannon_entropy_h": h_bits,
            "bnd_pct": 0.0,
            "pressure_pct": 0.0,
            "tru_mag_pct": 0.0,
            "rework_risk_r": 0.0,
            "risk_score": 0.0,
            "risk_tier": "low",
            "est_rework_prob": 0.15,
            "recommended_preset": "lean_pocket",
            "pole_shares": {p: 0.0 for p in _POLES_12},
        }

    bc = Counter(_stdlib_classify_pole(t) for t in sem_toks)
    shares = {p: round(bc.get(p, 0) / n, 4) for p in _POLES_12}
    bnd = shares["BND"]
    pressure = shares["SEP"] + shares["ORD"] + shares["END"]
    ratio = round(pressure / (bnd + 0.01), 3)
    mag_tru = round(shares["MAG"] + shares["TRU"], 4)
    mag_tru_deficit = n >= 40 and mag_tru < 0.055

    low_path = path.lower()
    elev_th, high_th = (0.30, 0.60) if any(low_path.endswith(ext) for ext in _FRONTEND_SUFFIXES) else (0.75, 1.35)
    raw_score = ratio / max(0.1, high_th * 1.35)
    if mag_tru_deficit:
        raw_score += 0.14
    risk_score = round(max(0.0, min(1.0, raw_score)), 3)

    if ratio >= high_th or risk_score >= 0.72:
        risk_tier = "high"
    elif ratio >= elev_th or mag_tru_deficit or risk_score >= 0.42:
        risk_tier = "elevated"
    else:
        risk_tier = "low"

    est_prob = round(min(0.75, max(0.14, 0.16 + 0.56 * risk_score)), 3)
    if risk_tier == "high":
        preset = "decompressed_focus" if n >= 600 else "seam_shield"
    elif risk_tier == "elevated":
        preset = "seam_shield"
    else:
        preset = "lean_pocket"

    return {
        "engine": "prism.stdlib",
        "lex_tokens": len(toks),
        "semantic_tokens": n,
        "shannon_entropy_h": h_bits,
        "bnd_pct": round(bnd * 100.0, 1),
        "pressure_pct": round(pressure * 100.0, 1),
        "tru_mag_pct": round(mag_tru * 100.0, 1),
        "rework_risk_r": ratio,
        "risk_score": risk_score,
        "risk_tier": risk_tier,
        "est_rework_prob": est_prob,
        "recommended_preset": preset,
        "pole_shares": shares,
    }


def _compute_text_spectrum(text: str, path: str) -> dict[str, Any]:
    """Delegate cleanly to ``lab.spectrum`` when importable; otherwise run the pure-stdlib engine."""
    try:
        lab_spec = importlib.import_module("lab.spectrum")
    except Exception:
        return _stdlib_assess_spectrum(text, path)

    toks = lab_spec.tokenize(text)
    rr = lab_spec.assess_rework_risk(text, path=path)
    return {
        "engine": "lab.spectrum",
        "lex_tokens": len(toks),
        "semantic_tokens": rr.semantic_tokens,
        "shannon_entropy_h": _shannon_entropy(toks),
        "bnd_pct": round(rr.bnd_share * 100.0, 1),
        "pressure_pct": round(rr.pressure_share * 100.0, 1),
        "tru_mag_pct": round(rr.mag_tru_share * 100.0, 1),
        "rework_risk_r": rr.rework_ratio,
        "risk_score": rr.risk_score,
        "risk_tier": rr.risk_tier,
        "est_rework_prob": rr.est_rework_prob,
        "recommended_preset": rr.recommended_preset,
        "pole_shares": dict(rr.pole_shares),
    }


# ---------------------------------------------------------------------------
# Band-Gain Rack & Budget-Capped Skeleton Rendering Helpers
# ---------------------------------------------------------------------------


def _build_gain_rack(
    band_gains: Mapping[str, Any] | None,
    base_rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
) -> dict[str, BandCompressorSpec]:
    """Compile optional per-band EQ gains (0.0..2.0) into a multiband compressor rack."""
    if not band_gains:
        return dict(base_rack)
    if not isinstance(band_gains, Mapping):
        raise ValueError("'band_gains' must be a JSON object mapping SE band names to numbers")

    valid_bands = set(SE_BIN_KEYS)
    gains: dict[str, float] = {}
    for raw_k, raw_v in band_gains.items():
        key = str(raw_k).strip().upper()
        if key not in valid_bands:
            raise ValueError(f"Unknown band {raw_k!r}; valid bands: {', '.join(SE_BIN_KEYS)}")
        if isinstance(raw_v, bool) or not isinstance(raw_v, (int, float)) or not math.isfinite(float(raw_v)):
            raise ValueError(f"band_gains[{raw_k!r}] must be a finite number")
        gains[key] = max(0.0, min(2.0, float(raw_v)))

    out: dict[str, BandCompressorSpec] = {}
    for band in SE_BIN_KEYS:
        base = base_rack.get(band, BandCompressorSpec(4_000, 3.0, 12_000))
        gain = gains.get(band, 1.0)
        if gain == 1.0:
            out[band] = base
        elif gain <= 0.05:
            out[band] = BandCompressorSpec(threshold_tokens=1, ratio=16.0, ceiling_tokens=1)
        else:
            if gain >= 1.65:
                ratio = 1.0
            elif gain >= 1.45:
                ratio = 1.08
            elif gain > 1.0:
                ratio = max(1.15, round(base.ratio / gain, 2))
            elif gain < 0.85:
                ratio = min(14.0, round(base.ratio / max(0.35, gain), 2))
            else:
                ratio = base.ratio
            out[band] = BandCompressorSpec(
                threshold_tokens=max(64, int(round(base.threshold_tokens * gain))),
                ratio=ratio,
                ceiling_tokens=max(128, int(round(base.ceiling_tokens * gain))),
            )
    return out


def _extract_file_events(source: str, label: str) -> tuple[SkeletonEvent, ...]:
    """Extract skeleton events for any supported file (including extra C/C++ suffixes)."""
    events = extract_skeleton(source, label)
    if events:
        return events
    if Path(label).suffix.lower() in _EXTRA_CPP_SUFFIXES:
        return extract_cpp_skeleton(source, label)
    return ()


def _demote_compressed_to_budget(
    comp: CompressedSkeleton,
    sources_by_path: Mapping[str, str],
    max_tokens: int,
) -> tuple[CompressedSkeleton, int, bool]:
    """Progressively demote non-key full->stub->addr, then drop lowest-priority entries to fit ``max_tokens``."""
    items: list[CompressedEvent] = list(comp.events)
    if estimate_tokens(render_skeleton(comp, sources_by_path)) <= max_tokens:
        return comp, 0, False

    def _rebuild(curr: Sequence[CompressedEvent]) -> CompressedSkeleton:
        per_comp: dict[str, int] = {}
        for ce in curr:
            per_comp[ce.event.band] = per_comp.get(ce.event.band, 0) + ce.tokens_used
        comp_total = sum(per_comp.values())
        return CompressedSkeleton(
            events=tuple(curr),
            raw_total_tokens=comp.raw_total_tokens,
            compressed_total_tokens=comp_total,
            compression_ratio=round(comp.raw_total_tokens / max(1, comp_total), 2),
            per_band_raw=comp.per_band_raw,
            per_band_compressed=per_comp,
            sidechain_active=comp.sidechain_active,
        )

    tier_rank = {"high": 2, "mid": 1, "low": 0}
    reason_rank = {
        "sidechain_key": 5,
        "focus": 4,
        "neighbor_guard": 3,
        "task": 2,
        "multiband_fit": 1,
        "multiband_limit": 0,
        "sidechain_ducked": 0,
    }

    def _drop_order(indices: Sequence[int]) -> list[int]:
        return sorted(
            indices,
            key=lambda i: (
                reason_rank.get(items[i].reason, 0),
                tier_rank.get(items[i].event.relative_tier, 1),
                items[i].event.novelty_crest,
                -items[i].tokens_used,
            ),
        )

    # Pass 1: Demote non-key full -> stub
    full_idxs = [i for i, ce in enumerate(items) if ce.mode == "full" and ce.reason != "sidechain_key"]
    for idx in _drop_order(full_idxs):
        ev = items[idx].event
        items[idx] = CompressedEvent(ev, "stub", ev.stub_tokens, "budget_demote")
        cand = _rebuild(items)
        if estimate_tokens(render_skeleton(cand, sources_by_path)) <= max_tokens:
            return cand, 0, False

    # Pass 2: Demote non-key, non-neighbor stub -> addr
    stub_idxs = [i for i, ce in enumerate(items) if ce.mode == "stub" and ce.reason != "sidechain_key"]
    for idx in _drop_order(stub_idxs):
        ev = items[idx].event
        items[idx] = CompressedEvent(ev, "addr", ev.addr_tokens, "budget_demote")
        cand = _rebuild(items)
        if estimate_tokens(render_skeleton(cand, sources_by_path)) <= max_tokens:
            return cand, 0, False

    # Pass 3: Drop lowest-priority non-key entries
    omitted = 0
    keep_flags = [True] * len(items)
    droppable = _drop_order([i for i, ce in enumerate(items) if ce.reason != "sidechain_key"])
    for idx in droppable:
        keep_flags[idx] = False
        omitted += 1
        kept = [ce for k, ce in enumerate(items) if keep_flags[k]]
        cand = _rebuild(kept)
        if estimate_tokens(render_skeleton(cand, sources_by_path)) <= max_tokens:
            return cand, omitted, True

    kept = [ce for k, ce in enumerate(items) if keep_flags[k]]
    return _rebuild(kept), omitted, True


def _resolve_event_ids(
    requested_ids: Sequence[str],
    events: Sequence[SkeletonEvent],
) -> tuple[list[str], list[str]]:
    """Map exact or suffix-matched requested IDs to canonical ``SkeletonEvent.event_id``s."""
    by_exact = {e.event_id: e.event_id for e in events}
    by_suffix: dict[str, list[str]] = {}
    for ev in events:
        if "::" in ev.event_id:
            suf = ev.event_id.split("::", 1)[1]
            by_suffix.setdefault(suf, []).append(ev.event_id)
        elif "#" in ev.event_id:
            suf = ev.event_id.split("#", 1)[1]
            by_suffix.setdefault(suf, []).append(ev.event_id)

    resolved: list[str] = []
    missing: list[str] = []
    for raw in requested_ids:
        rid = raw.strip()
        if rid in by_exact:
            resolved.append(by_exact[rid])
            continue
        candidate_suf = rid.split("::", 1)[1] if "::" in rid else (rid.split("#", 1)[1] if "#" in rid else rid)
        matches = by_suffix.get(candidate_suf, [])
        if len(matches) == 1:
            resolved.append(matches[0])
        else:
            missing.append(rid)
    return resolved, missing


# ---------------------------------------------------------------------------
# Stateful MCP Server Instance (Blue-Team Confinement + LRU Sessions)
# ---------------------------------------------------------------------------


@dataclass
class _SessionRecord:
    session_id: str
    files: tuple[str, ...]
    session: FrozenPrefixSession
    task: str


class PrismMCPServer:
    """Blue-Team-hardened MCP server holding root confinement and LRU-bounded sessions."""

    def __init__(
        self,
        allowed_roots: Sequence[str] | None = None,
        *,
        env: Mapping[str, str] | None = None,
        max_sessions: int = MAX_SESSIONS,
        debug: bool = False,
    ) -> None:
        self.allowed_roots: tuple[str, ...] = _resolve_roots(allowed_roots, env=env)
        self._root_aliases: dict[str, str] = _build_root_aliases(self.allowed_roots)
        self.max_sessions = max(1, int(max_sessions))
        self.debug = bool(debug)
        self._lock = threading.RLock()
        self._sessions: OrderedDict[str, _SessionRecord] = OrderedDict()

        self._tool_handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "prism_skeleton": self.tool_prism_skeleton,
            "prism_hydrate": self.tool_prism_hydrate,
            "prism_session": self.tool_prism_session,
            "prism_spectrum": self.tool_prism_spectrum,
            "prism_packet": self.tool_prism_packet,
        }

    def _log(self, msg: str) -> None:
        if self.debug:
            sys.stderr.write(f"[prism-mcp] {msg}\n")
            sys.stderr.flush()

    def _canonical_label(self, real_path: str, matched_root: str) -> str:
        rel = Path(os.path.relpath(real_path, matched_root)).as_posix()
        if len(self.allowed_roots) == 1:
            return rel
        return f"{self._root_aliases[matched_root]}/{rel}"

    def _resolve_allowed_file(self, raw_path: str) -> tuple[str, str]:
        """Resolve ``raw_path`` into ``(canonical_label, real_abs_path)`` or raise ``SecurityError`` / ``FileNotFoundError``.

        Checks null bytes, unconditional deny-list (on BOTH logical and resolved realpath),
        and ``os.path.realpath`` root confinement BEFORE touching file contents.
        Never leaks host paths outside allowed roots in error strings.
        """
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("Path must be a non-empty string.")
        if "\x00" in raw_path:
            raise SecurityError("Access denied: invalid path.")

        cleaned = raw_path.strip()

        # Check unconditional deny-list on the raw/logical path FIRST (catches non-existent .env / .claude/projects)
        if _matches_deny_list(cleaned):
            raise SecurityError("Access denied: path matches security deny-list.")

        expanded = os.path.expanduser(cleaned)
        if expanded != cleaned and _matches_deny_list(expanded):
            raise SecurityError("Access denied: path matches security deny-list.")

        if os.path.isabs(expanded):
            real = os.path.realpath(expanded)
            matched_root: str | None = None
            for root in self.allowed_roots:
                if _is_within_root(real, root):
                    matched_root = root
                    break
            if matched_root is None:
                raise SecurityError("Access denied: path escapes allowed roots.")
            if _matches_deny_list(real):
                raise SecurityError("Access denied: path matches security deny-list.")
            if not os.path.exists(real):
                raise FileNotFoundError(f"File not found within allowed roots: {self._canonical_label(real, matched_root)}")
            return self._canonical_label(real, matched_root), real

        # Relative path: evaluate against allowed roots in order
        saw_escape = False
        first_valid_missing: tuple[str, str] | None = None
        norm_rel = cleaned.replace("\\", "/")

        for root in self.allowed_roots:
            candidates = [os.path.join(root, norm_rel)]
            if len(self.allowed_roots) > 1:
                alias = self._root_aliases[root]
                if norm_rel.startswith(alias + "/"):
                    candidates.insert(0, os.path.join(root, norm_rel[len(alias) + 1 :]))

            for cand in candidates:
                real = os.path.realpath(cand)
                if not _is_within_root(real, root):
                    saw_escape = True
                    continue
                if _matches_deny_list(real):
                    raise SecurityError("Access denied: path matches security deny-list.")
                label = self._canonical_label(real, root)
                if os.path.exists(real):
                    return label, real
                if first_valid_missing is None:
                    first_valid_missing = (label, real)

        if saw_escape and first_valid_missing is None:
            raise SecurityError("Access denied: path escapes allowed roots.")
        if first_valid_missing is not None:
            raise FileNotFoundError(f"File not found within allowed roots: {first_valid_missing[0]}")
        raise SecurityError("Access denied: path escapes allowed roots.")

    def _read_safe_file(self, raw_path: str) -> tuple[str, str, int]:
        """Validate and read a single bounded UTF-8 text file -> ``(label, text, byte_len)``."""
        label, real = self._resolve_allowed_file(raw_path)
        try:
            st = os.stat(real)
        except OSError as exc:
            raise FileNotFoundError(f"Unable to read file: {label}") from exc

        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Path is not a regular file: {label}")
        if st.st_size > MAX_FILE_BYTES:
            raise ValueError(f"File {label!r} exceeds per-file size limit ({MAX_FILE_BYTES:,} bytes).")

        with open(real, "rb") as fh:
            raw = fh.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError(f"File {label!r} exceeds per-file size limit ({MAX_FILE_BYTES:,} bytes).")
        if b"\x00" in raw[:8192]:
            raise ValueError(f"Binary file refused: {label}")

        text = raw.decode("utf-8", errors="replace")
        return label, text, len(raw)

    def _load_paths(self, raw_paths: Any) -> tuple[list[str], dict[str, str], list[SkeletonEvent]]:
        """Validate, bound, read, and extract skeletons for a list of file paths."""
        if not isinstance(raw_paths, list) or not raw_paths:
            raise ValueError("'paths' must be a non-empty list of file path strings.")
        if len(raw_paths) > MAX_FILES_PER_CALL:
            raise ValueError(f"Too many files ({len(raw_paths)} > {MAX_FILES_PER_CALL}).")

        ordered_labels: list[str] = []
        sources: dict[str, str] = {}
        events: list[SkeletonEvent] = []
        total_bytes = 0

        for item in raw_paths:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("Every entry in 'paths' must be a non-empty string.")
            label, text, byte_len = self._read_safe_file(item)
            if label in sources:
                continue
            total_bytes += byte_len
            if total_bytes > MAX_TOTAL_BYTES:
                raise ValueError(f"Total read size exceeds per-call limit ({MAX_TOTAL_BYTES:,} bytes).")
            ordered_labels.append(label)
            sources[label] = text
            events.extend(_extract_file_events(text, label))

        return ordered_labels, sources, events

    # -----------------------------------------------------------------------
    # Tool 1: prism_skeleton
    # -----------------------------------------------------------------------

    def tool_prism_skeleton(self, arguments: dict[str, Any]) -> dict[str, Any]:
        raw_paths = arguments.get("paths")
        task = arguments.get("task", "")
        if task is None:
            task = ""
        if not isinstance(task, str):
            raise ValueError("'task' must be a string.")

        raw_keys = arguments.get("sidechain_key_ids", [])
        if raw_keys is None:
            raw_keys = []
        if not isinstance(raw_keys, list) or not all(isinstance(k, str) for k in raw_keys):
            raise ValueError("'sidechain_key_ids' must be a list of strings.")

        band_gains = arguments.get("band_gains")
        rack = _build_gain_rack(band_gains) if band_gains is not None else DEFAULT_MULTIBAND_RACK

        raw_max_tokens = arguments.get("max_tokens")
        max_tokens: int | None = None
        if raw_max_tokens is not None:
            if isinstance(raw_max_tokens, bool) or not isinstance(raw_max_tokens, int):
                raise ValueError("'max_tokens' must be an integer.")
            if raw_max_tokens < MIN_MAX_TOKENS:
                raise ValueError(f"'max_tokens' must be >= {MIN_MAX_TOKENS}.")
            max_tokens = raw_max_tokens

        files, sources, events = self._load_paths(raw_paths)
        raw_total = sum(estimate_tokens(t) for t in sources.values())
        if not events:
            return {
                "ok": True,
                "files": files,
                "raw_tokens": raw_total,
                "skeleton_tokens": 0,
                "compression_ratio": 1.0,
                "savings_pct": 0.0,
                "sidechain_active": False,
                "event_ids": [],
                "events_summary": {"total": 0, "full": 0, "stub": 0, "addr": 0},
                "skeleton": "(No supported skeleton entries found.)",
            }

        resolved_keys, _ = _resolve_event_ids(raw_keys, events) if raw_keys else ([], [])
        neighbor_ids: tuple[str, ...] = ()
        if resolved_keys:
            edges = extract_call_edges(events, sources)
            nb: set[str] = set()
            for kid in resolved_keys:
                nb.update(edges.get(kid, ()))
            neighbor_ids = tuple(sorted(nb))

        comp = compress_skeleton(
            events,
            rack=rack,
            sidechain_key_ids=resolved_keys,
            neighbor_ids=neighbor_ids,
            task=task,
        )
        omitted = 0
        truncated = False
        if max_tokens is not None:
            comp, omitted, truncated = _demote_compressed_to_budget(comp, sources, max_tokens)

        rendered = render_skeleton(comp, sources)
        skel_tokens = estimate_tokens(rendered)
        ratio = round(raw_total / max(1, skel_tokens), 2) if raw_total else 1.0
        savings_pct = round(100.0 * (1.0 - skel_tokens / max(1, raw_total)), 1) if raw_total else 0.0

        mode_counts = Counter(ce.mode for ce in comp.events)
        return {
            "ok": True,
            "files": files,
            "raw_tokens": raw_total,
            "skeleton_tokens": skel_tokens,
            "compression_ratio": ratio,
            "savings_pct": savings_pct,
            "sidechain_active": comp.sidechain_active,
            "truncated": truncated,
            "omitted_events": omitted,
            "event_ids": [ce.event.event_id for ce in comp.events],
            "events_summary": {
                "total": len(comp.events),
                "full": mode_counts.get("full", 0),
                "stub": mode_counts.get("stub", 0),
                "addr": mode_counts.get("addr", 0),
            },
            "skeleton": rendered,
        }

    # -----------------------------------------------------------------------
    # Tool 2: prism_hydrate
    # -----------------------------------------------------------------------

    def tool_prism_hydrate(self, arguments: dict[str, Any]) -> dict[str, Any]:
        raw_path = arguments.get("path")
        raw_ids = arguments.get("event_ids")
        if not isinstance(raw_ids, list) or not raw_ids or not all(isinstance(x, str) and x.strip() for x in raw_ids):
            raise ValueError("'event_ids' must be a non-empty list of event_id strings.")

        label, text, _ = self._read_safe_file(raw_path)
        events = _extract_file_events(text, label)
        resolved_ids, missing_ids = _resolve_event_ids(raw_ids, events)
        spans = hydrate_spans(events, {label: text}, resolved_ids) if resolved_ids else ()

        span_dicts = [
            {
                "event_id": sp.event_id,
                "path": sp.path,
                "start_line": sp.start_line,
                "end_line": sp.end_line,
                "tokens": sp.tokens,
                "source": sp.source,
            }
            for sp in spans
        ]
        result: dict[str, Any] = {
            "ok": True,
            "path": label,
            "spans": span_dicts,
            "missing_ids": missing_ids,
            "total_tokens": sum(sp.tokens for sp in spans),
        }
        if not span_dicts and events:
            result["available_event_ids"] = [ev.event_id for ev in events[:25]]
        return result

    # -----------------------------------------------------------------------
    # Tool 3: prism_session
    # -----------------------------------------------------------------------

    def tool_prism_session(self, arguments: dict[str, Any]) -> dict[str, Any]:
        op = arguments.get("op")
        if op not in ("start", "delta", "status", "close"):
            raise ValueError("'op' must be one of: start, delta, status, close.")

        raw_sid = arguments.get("session_id")
        if raw_sid is not None:
            if not isinstance(raw_sid, str) or not _SESSION_ID_RX.fullmatch(raw_sid):
                raise ValueError("'session_id' must be 1-64 alphanumeric, '-', or '_' characters.")

        if op == "start":
            raw_paths = arguments.get("paths")
            task = arguments.get("task", "")
            if task is None:
                task = ""
            if not isinstance(task, str):
                raise ValueError("'task' must be a string.")

            files, sources, events = self._load_paths(raw_paths)
            if not events:
                raise ValueError("No supported skeleton entries found in the provided paths.")

            sess = FrozenPrefixSession(events, sources, task=task)
            turn1 = sess.turn_one()
            sid = raw_sid or f"s_{secrets.token_hex(6)}"

            evicted_id: str | None = None
            with self._lock:
                if sid in self._sessions:
                    self._sessions.move_to_end(sid)
                elif len(self._sessions) >= self.max_sessions:
                    evicted_id, _ = self._sessions.popitem(last=False)
                self._sessions[sid] = _SessionRecord(
                    session_id=sid,
                    files=tuple(files),
                    session=sess,
                    task=task,
                )

            payload: dict[str, Any] = {
                "ok": True,
                "op": "start",
                "session_id": sid,
                "files": files,
                "event_ids": [ev.event_id for ev in sess.events],
                "turn_index": turn1.turn_index,
                "prefix_sha256": turn1.prefix_sha256,
                "prefix_intact": turn1.prefix_intact,
                "cached_prefix_tokens": turn1.cached_prefix_tokens,
                "appended_delta_tokens": turn1.appended_delta_tokens,
                "total_prompt_tokens": turn1.total_prompt_tokens,
                "cache_savings_ratio": turn1.cache_savings_ratio,
                "prompt_text": turn1.prompt_text,
            }
            if evicted_id is not None:
                payload["evicted_session_id"] = evicted_id
            return payload

        if op == "status":
            with self._lock:
                if raw_sid is None:
                    summaries = [
                        {
                            "session_id": rec.session_id,
                            "files": list(rec.files),
                            "turn_index": rec.session.turn_index,
                            "prefix_sha256": rec.session.prefix_sha256,
                            "frozen_prefix_tokens": rec.session.frozen_prefix_tokens,
                            "cache_hits": rec.session.cache_hits,
                        }
                        for rec in self._sessions.values()
                    ]
                    return {
                        "ok": True,
                        "op": "status",
                        "active_sessions": len(summaries),
                        "max_sessions": self.max_sessions,
                        "sessions": summaries,
                    }
                rec = self._sessions.get(raw_sid)
                if rec is None:
                    raise ValueError(f"Unknown session_id: {raw_sid!r}")
                self._sessions.move_to_end(raw_sid)
                return {
                    "ok": True,
                    "op": "status",
                    "session_id": rec.session_id,
                    "files": list(rec.files),
                    "task": rec.task,
                    "turn_index": rec.session.turn_index,
                    "prefix_sha256": rec.session.prefix_sha256,
                    "frozen_prefix_tokens": rec.session.frozen_prefix_tokens,
                    "cache_hits": rec.session.cache_hits,
                    "prefix_busts": rec.session.prefix_busts,
                    "active_sessions": len(self._sessions),
                    "max_sessions": self.max_sessions,
                }

        if op == "close":
            if raw_sid is None:
                raise ValueError("'session_id' is required for op='close'.")
            with self._lock:
                if raw_sid not in self._sessions:
                    raise ValueError(f"Unknown session_id: {raw_sid!r}")
                del self._sessions[raw_sid]
                remaining = len(self._sessions)
            return {
                "ok": True,
                "op": "close",
                "session_id": raw_sid,
                "closed": True,
                "active_sessions": remaining,
            }

        # op == "delta"
        if raw_sid is None:
            raise ValueError("'session_id' is required for op='delta'.")

        raw_hyd = arguments.get("hydrate_ids", [])
        if raw_hyd is None:
            raw_hyd = []
        if not isinstance(raw_hyd, list) or not all(isinstance(x, str) for x in raw_hyd):
            raise ValueError("'hydrate_ids' must be a list of strings.")

        raw_cues = arguments.get("focus_cue_ids", [])
        if raw_cues is None:
            raw_cues = []
        if not isinstance(raw_cues, list) or not all(isinstance(x, str) for x in raw_cues):
            raise ValueError("'focus_cue_ids' must be a list of strings.")

        note = arguments.get("note", "")
        if note is None:
            note = ""
        if not isinstance(note, str):
            raise ValueError("'note' must be a string.")
        if len(note) > MAX_NOTE_CHARS:
            raise ValueError(f"'note' exceeds max length ({MAX_NOTE_CHARS} chars).")

        with self._lock:
            rec = self._sessions.get(raw_sid)
            if rec is None:
                raise ValueError(f"Unknown session_id: {raw_sid!r}")
            self._sessions.move_to_end(raw_sid)
            if rec.session.turn_index >= MAX_SESSION_TURNS:
                raise ValueError(f"Session {raw_sid!r} reached max turn cap ({MAX_SESSION_TURNS}).")

            hyd_ids, missing_hyd = _resolve_event_ids(raw_hyd, rec.session.events) if raw_hyd else ([], [])
            cue_ids, missing_cues = _resolve_event_ids(raw_cues, rec.session.events) if raw_cues else ([], [])
            prior_len = len(rec.session.frozen_prefix) + sum(len(d) for d in rec.session._deltas)
            turn = rec.session.append_delta(
                hydrate_ids=hyd_ids,
                focus_cue_ids=cue_ids,
                note=note,
            )
            delta_text = turn.prompt_text[prior_len:]

        return {
            "ok": True,
            "op": "delta",
            "session_id": raw_sid,
            "turn_index": turn.turn_index,
            "prefix_sha256": turn.prefix_sha256,
            "prefix_intact": turn.prefix_intact,
            "cached_prefix_tokens": turn.cached_prefix_tokens,
            "appended_delta_tokens": turn.appended_delta_tokens,
            "total_prompt_tokens": turn.total_prompt_tokens,
            "effective_cached_cost": turn.effective_cached_cost,
            "naive_rerender_cost": turn.naive_rerender_cost,
            "cache_savings_ratio": turn.cache_savings_ratio,
            "missing_ids": missing_hyd + missing_cues,
            "delta_text": delta_text,
            "prompt_text": turn.prompt_text,
        }

    # -----------------------------------------------------------------------
    # Tool 4: prism_spectrum
    # -----------------------------------------------------------------------

    def tool_prism_spectrum(self, arguments: dict[str, Any]) -> dict[str, Any]:
        raw_paths = arguments.get("paths")
        files, sources, all_events = self._load_paths(raw_paths)

        per_file: list[dict[str, Any]] = []
        engine_used = "prism.stdlib"
        total_bytes = 0
        total_est_tokens = 0
        total_skel_tokens = 0

        for label in files:
            text = sources[label]
            byte_len = len(text.encode("utf-8"))
            est_tok = estimate_tokens(text)
            spec = _compute_text_spectrum(text, label)
            engine_used = spec["engine"]

            file_events = _extract_file_events(text, label)
            if file_events:
                comp = compress_skeleton(file_events)
                skel_tok = estimate_tokens(render_skeleton(comp, {label: text}))
            else:
                skel_tok = est_tok

            comp_ratio = round(est_tok / max(1, skel_tok), 2) if est_tok else 1.0
            savings_pct = round(100.0 * (1.0 - skel_tok / max(1, est_tok)), 1) if est_tok else 0.0

            total_bytes += byte_len
            total_est_tokens += est_tok
            total_skel_tokens += skel_tok

            per_file.append(
                {
                    "path": label,
                    "band": infer_se_band(label),
                    "bytes": byte_len,
                    "lines": len(text.splitlines()),
                    "est_tokens": est_tok,
                    "lex_tokens": spec["lex_tokens"],
                    "semantic_tokens": spec["semantic_tokens"],
                    "bnd_pct": spec["bnd_pct"],
                    "shannon_entropy_h": spec["shannon_entropy_h"],
                    "rework_risk_r": spec["rework_risk_r"],
                    "risk_score": spec["risk_score"],
                    "risk_tier": spec["risk_tier"],
                    "est_rework_prob": spec["est_rework_prob"],
                    "recommended_preset": spec["recommended_preset"],
                    "pressure_pct": spec["pressure_pct"],
                    "tru_mag_pct": spec["tru_mag_pct"],
                    "skeleton_tokens": skel_tok,
                    "compression_ratio": comp_ratio,
                    "savings_pct": savings_pct,
                    "pole_shares": spec["pole_shares"],
                }
            )

        if len(per_file) == 1:
            only = per_file[0]
            totals = {
                "files": 1,
                "bytes": only["bytes"],
                "est_tokens": only["est_tokens"],
                "lex_tokens": only["lex_tokens"],
                "bnd_pct": only["bnd_pct"],
                "shannon_entropy_h": only["shannon_entropy_h"],
                "rework_risk_r": only["rework_risk_r"],
                "risk_tier": only["risk_tier"],
                "skeleton_tokens": only["skeleton_tokens"],
                "compression_ratio": only["compression_ratio"],
                "savings_pct": only["savings_pct"],
            }
        else:
            combined_text = "\n".join(sources[p] for p in files)
            worst = max(per_file, key=lambda r: (r["risk_score"], r["rework_risk_r"]))
            agg_spec = _compute_text_spectrum(combined_text, worst["path"])
            if all_events:
                agg_comp = compress_skeleton(all_events)
                agg_skel_tok = estimate_tokens(render_skeleton(agg_comp, sources))
            else:
                agg_skel_tok = total_skel_tokens
            totals = {
                "files": len(files),
                "bytes": total_bytes,
                "est_tokens": total_est_tokens,
                "lex_tokens": agg_spec["lex_tokens"],
                "bnd_pct": agg_spec["bnd_pct"],
                "shannon_entropy_h": agg_spec["shannon_entropy_h"],
                "rework_risk_r": worst["rework_risk_r"],
                "risk_tier": worst["risk_tier"],
                "skeleton_tokens": agg_skel_tok,
                "compression_ratio": round(total_est_tokens / max(1, agg_skel_tok), 2) if total_est_tokens else 1.0,
                "savings_pct": round(100.0 * (1.0 - agg_skel_tok / max(1, total_est_tokens)), 1) if total_est_tokens else 0.0,
            }

        return {
            "ok": True,
            "engine": engine_used,
            "totals": totals,
            "files": per_file,
        }

    # -----------------------------------------------------------------------
    # Tool 5: prism_packet
    # -----------------------------------------------------------------------

    def tool_prism_packet(self, arguments: dict[str, Any]) -> dict[str, Any]:
        raw_paths = arguments.get("paths")
        task = arguments.get("task")
        if not isinstance(task, str) or not task.strip():
            raise ValueError("'task' must be a non-empty string.")
        task = task.strip()

        raw_budget = arguments.get("budget_tokens", DEFAULT_PACKET_BUDGET)
        if isinstance(raw_budget, bool) or not isinstance(raw_budget, int):
            raise ValueError("'budget_tokens' must be an integer.")
        if raw_budget < MIN_BUDGET_TOKENS or raw_budget > MAX_BUDGET_TOKENS:
            raise ValueError(f"'budget_tokens' must be between {MIN_BUDGET_TOKENS} and {MAX_BUDGET_TOKENS}.")
        budget_tokens = raw_budget

        raw_keys = arguments.get("sidechain_key_ids", [])
        if raw_keys is None:
            raw_keys = []
        if not isinstance(raw_keys, list) or not all(isinstance(k, str) for k in raw_keys):
            raise ValueError("'sidechain_key_ids' must be a list of strings.")

        files, sources, events = self._load_paths(raw_paths)
        raw_total = sum(estimate_tokens(t) for t in sources.values())

        resolved_keys, _ = _resolve_event_ids(raw_keys, events) if raw_keys else ([], [])
        neighbor_ids: tuple[str, ...] = ()
        if resolved_keys:
            edges = extract_call_edges(events, sources)
            nb: set[str] = set()
            for kid in resolved_keys:
                nb.update(edges.get(kid, ()))
            neighbor_ids = tuple(sorted(nb))

        header = f"# PRISM PACKET | task: {task[:200]}\n# files ({len(files)}): {', '.join(files)}\n"
        # Reserve tokens for packet header + explicit footer
        overhead_reserve = estimate_tokens(header) + 56
        body_budget = max(64, budget_tokens - overhead_reserve)

        omitted = 0
        truncated = False
        if events:
            comp = compress_skeleton(
                events,
                sidechain_key_ids=resolved_keys,
                neighbor_ids=neighbor_ids,
                task=task,
            )
            comp, omitted, truncated = _demote_compressed_to_budget(comp, sources, body_budget)
            body = render_skeleton(comp, sources).rstrip("\n")
            included_ids = [ce.event.event_id for ce in comp.events]
        else:
            body = "(No supported skeleton entries found in the provided files.)"
            included_ids = []

        # Final hard safety clip if a single huge pinned entry still pushed past budget
        max_body_chars = max(256, body_budget * 4)
        if len(body.encode("utf-8")) > max_body_chars:
            lines_clipped: list[str] = []
            used_bytes = 0
            for ln in body.splitlines():
                ln_b = len(ln.encode("utf-8")) + 1
                if used_bytes + ln_b > max_body_chars - 32:
                    break
                lines_clipped.append(ln)
                used_bytes += ln_b
            body = "\n".join(lines_clipped) + "\n... [clipped to budget]"
            truncated = True

        # Settle exact packet token count in the explicit truncation/ratio footer
        pkt_tokens = estimate_tokens(header + "\n" + body) + 40
        packet = ""
        for _ in range(6):
            ratio = round(raw_total / max(1, pkt_tokens), 2) if raw_total else 1.0
            savings_pct = round(100.0 * (1.0 - pkt_tokens / max(1, raw_total)), 1) if raw_total else 0.0
            footer = (
                f"\n# PRISM PACKET FOOTER | raw={raw_total:,} tok -> packet={pkt_tokens:,} tok "
                f"({ratio:.2f}x, {savings_pct:.1f}% saved) | budget={budget_tokens:,} tok "
                f"| truncated={'yes' if truncated else 'no'} (omitted={omitted}) "
                f"| hydrate exact spans via prism_hydrate"
            )
            packet = f"{header}\n{body}\n{footer}\n"
            counted = estimate_tokens(packet)
            if counted == pkt_tokens:
                break
            pkt_tokens = counted

        ratio = round(raw_total / max(1, pkt_tokens), 2) if raw_total else 1.0
        savings_pct = round(100.0 * (1.0 - pkt_tokens / max(1, raw_total)), 1) if raw_total else 0.0
        return {
            "ok": True,
            "task": task,
            "files": files,
            "raw_tokens": raw_total,
            "packet_tokens": pkt_tokens,
            "budget_tokens": budget_tokens,
            "compression_ratio": ratio,
            "savings_pct": savings_pct,
            "truncated": truncated,
            "included_events": len(included_ids),
            "omitted_events": omitted,
            "event_ids": included_ids,
            "packet": packet,
        }

    # -----------------------------------------------------------------------
    # JSON-RPC 2.0 Dispatcher
    # -----------------------------------------------------------------------

    def handle_message(self, message: dict[str, Any]) -> dict[str, Any] | None:
        has_id = "id" in message
        req_id = message.get("id")
        method = message.get("method")
        params = message.get("params")

        if not isinstance(method, str) or not method:
            if not has_id:
                return None
            return _jsonrpc_error(req_id, -32600, "Invalid Request: missing 'method' string")

        # Notifications (no id, or notifications/*) produce zero output
        if not has_id or method.startswith("notifications/"):
            return None

        if params is None:
            params_dict: dict[str, Any] = {}
        elif isinstance(params, dict):
            params_dict = params
        else:
            return _jsonrpc_error(req_id, -32602, "Invalid params: expected JSON object")

        if method == "initialize":
            req_ver = params_dict.get("protocolVersion")
            negotiated = (
                req_ver
                if isinstance(req_ver, str) and req_ver in SUPPORTED_PROTOCOL_VERSIONS
                else DEFAULT_PROTOCOL_VERSION
            )
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": negotiated,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                    "instructions": SERVER_INSTRUCTIONS,
                },
            )

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": TOOL_DEFINITIONS})

        if method == "tools/call":
            tool_name = params_dict.get("name")
            raw_args = params_dict.get("arguments", {})

            if not isinstance(tool_name, str) or tool_name not in self._tool_handlers:
                return _jsonrpc_result(
                    req_id,
                    _tool_text_response(
                        {
                            "ok": False,
                            "error": f"Unknown tool: {tool_name!r}",
                            "available_tools": sorted(self._tool_handlers.keys()),
                        },
                        is_error=True,
                    ),
                )

            if raw_args is None:
                raw_args = {}
            if not isinstance(raw_args, dict):
                return _jsonrpc_result(
                    req_id,
                    _tool_text_response({"ok": False, "error": "'arguments' must be a JSON object"}, is_error=True),
                )

            try:
                output = self._tool_handlers[tool_name](raw_args)
            except (SecurityError, ValueError, FileNotFoundError, TypeError) as exc:
                self._log(f"tool {tool_name} rejected: {exc}")
                return _jsonrpc_result(
                    req_id,
                    _tool_text_response({"ok": False, "tool": tool_name, "error": str(exc)}, is_error=True),
                )
            except OSError:
                self._log(f"tool {tool_name} I/O error")
                return _jsonrpc_result(
                    req_id,
                    _tool_text_response({"ok": False, "tool": tool_name, "error": "I/O error reading allowed file."}, is_error=True),
                )
            except Exception as exc:
                self._log(f"tool {tool_name} internal error: {type(exc).__name__}: {exc}")
                return _jsonrpc_result(
                    req_id,
                    _tool_text_response({"ok": False, "tool": tool_name, "error": "Internal tool error."}, is_error=True),
                )

            return _jsonrpc_result(req_id, _tool_text_response(output, is_error=False))

        return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")


# ---------------------------------------------------------------------------
# Ultra-Lean MCP Tool Schemas (< 1,000 tokens total for tools/list!)
# ---------------------------------------------------------------------------

_RO_ANNOTATIONS: dict[str, Any] = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}
_SESSION_ANNOTATIONS: dict[str, Any] = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": False,
    "openWorldHint": False,
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "prism_skeleton",
        "description": "Compress files into an addressed token skeleton (Py, C/C++, TS/JS, Rust, SQL, Md).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}, "description": "Files in allowed roots."},
                "task": {"type": "string", "description": "Task query to rank matching symbols."},
                "sidechain_key_ids": {"type": "array", "items": {"type": "string"}, "description": "Event IDs kept full while ducking others."},
                "band_gains": {"type": "object", "additionalProperties": {"type": "number"}, "description": "Per-band EQ gains (0..2)."},
                "max_tokens": {"type": "integer", "minimum": MIN_MAX_TOKENS, "description": "Optional output token cap."},
            },
            "required": ["paths"],
            "additionalProperties": False,
        },
        "annotations": _RO_ANNOTATIONS,
    },
    {
        "name": "prism_hydrate",
        "description": "Return byte-exact source spans for stubbed event_ids before editing.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path in allowed roots."},
                "event_ids": {"type": "array", "items": {"type": "string"}, "description": "Event IDs from prism_skeleton."},
            },
            "required": ["path", "event_ids"],
            "additionalProperties": False,
        },
        "annotations": _RO_ANNOTATIONS,
    },
    {
        "name": "prism_session",
        "description": "KV-cache frozen-prefix skeleton session (start, delta, status, close).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["start", "delta", "status", "close"], "description": "Operation."},
                "session_id": {"type": "string", "description": "Session ID."},
                "paths": {"type": "array", "items": {"type": "string"}, "description": "Files for start."},
                "task": {"type": "string", "description": "Initial task focus."},
                "hydrate_ids": {"type": "array", "items": {"type": "string"}, "description": "Event IDs to hydrate on delta."},
                "focus_cue_ids": {"type": "array", "items": {"type": "string"}, "description": "Focus cue IDs for delta."},
                "note": {"type": "string", "description": "Delta note."},
            },
            "required": ["op"],
            "additionalProperties": False,
        },
        "annotations": _SESSION_ANNOTATIONS,
    },
    {
        "name": "prism_spectrum",
        "description": "Measure tokens, BND%, Shannon entropy H, rework risk R, and skeleton ratio.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}, "description": "Files in allowed roots."},
            },
            "required": ["paths"],
            "additionalProperties": False,
        },
        "annotations": _RO_ANNOTATIONS,
    },
    {
        "name": "prism_packet",
        "description": "Pack multi-file skeletons under a token budget for a task.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}, "description": "Files in allowed roots."},
                "task": {"type": "string", "description": "Task objective."},
                "budget_tokens": {"type": "integer", "minimum": MIN_BUDGET_TOKENS, "default": DEFAULT_PACKET_BUDGET, "description": "Target token budget."},
                "sidechain_key_ids": {"type": "array", "items": {"type": "string"}, "description": "Event IDs pinned full."},
            },
            "required": ["paths", "task"],
            "additionalProperties": False,
        },
        "annotations": _RO_ANNOTATIONS,
    },
]


# ---------------------------------------------------------------------------
# Wire Framing & Stdio Loop
# ---------------------------------------------------------------------------


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _tool_text_response(payload: dict[str, Any], *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(payload, separators=(",", ":"), ensure_ascii=False, default=str),
            }
        ],
        "isError": is_error,
    }


def serve_stdio(
    server: PrismMCPServer | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> int:
    """Run the newline-delimited JSON-RPC 2.0 MCP server loop over stdio until EOF."""
    srv = server if server is not None else PrismMCPServer()
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout

    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue

        try:
            decoded = json.loads(line)
        except json.JSONDecodeError as exc:
            err_resp = _jsonrpc_error(None, -32700, f"Parse error: {exc.msg}")
            out_stream.write(json.dumps(err_resp, separators=(",", ":"), ensure_ascii=False) + "\n")
            out_stream.flush()
            continue

        if not isinstance(decoded, dict):
            err_resp = _jsonrpc_error(None, -32600, "Invalid Request: expected JSON object")
            out_stream.write(json.dumps(err_resp, separators=(",", ":"), ensure_ascii=False) + "\n")
            out_stream.flush()
            continue

        response = srv.handle_message(decoded)
        if response is not None:
            out_stream.write(json.dumps(response, separators=(",", ":"), ensure_ascii=False) + "\n")
            out_stream.flush()

    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="prism-mcp",
        description="Zero-dependency Blue-Team-hardened Prism MCP stdio server.",
    )
    parser.add_argument(
        "--root",
        action="append",
        default=None,
        help="Allowed filesystem root directory (repeatable; overrides PRISM_ALLOWED_ROOTS).",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Emit diagnostic messages to stderr (never stdout).",
    )
    args = parser.parse_args(argv)
    debug = bool(args.debug or os.environ.get("PRISM_MCP_DEBUG", "").strip() in ("1", "true", "yes"))

    try:
        server = PrismMCPServer(allowed_roots=args.root, debug=debug)
    except ValueError as exc:
        sys.stderr.write(f"prism-mcp configuration error: {exc}\n")
        return 2

    return serve_stdio(server)


if __name__ == "__main__":
    raise SystemExit(main())
