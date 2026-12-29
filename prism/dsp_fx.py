"""Reiss & McPherson Digital Audio Effects Engine for Prism (100% pure stdlib).

Implements DSP primitives mapped directly from *Audio Effects: Theory, Implementation
and Application* (Joshua D. Reiss & Andrew P. McPherson, CRC Press, 2015), verified
against TOC pp. iv-vii and Ch. 12 Audio Production (pp. 293-304):

  1. **Ch. 7 Anti-Aliasing Oversampling Filter (`measure_event_slew`, `apply_anti_alias_oversample`)**:
     Detects high slew-rate / branch-dense / mutation-dense spans exceeding the Nyquist
     compression ceiling (p. 180) and pins/oversamples them at the front of the chain
     (Ch. 12 p. 298 #1) to prevent semantic aliasing (LLM hallucination / 4x rework).
  2. **Ch. 12 Pre-Compression Noise Gate & Split-Band De-Esser (`apply_split_band_deesser`)**:
     Fig. 12.10 (pp. 294-295), Order Summary #2 (p. 298), & Fig. 12.14a (pp. 300-301):
     compresses sibilant structural chatter (`const`/`imports`/`doc`/boilerplate) in its
     own split band and gates zero-relevance noise floors BEFORE compression so monolith
     noise never starves real business logic.
  3. **Ch. 4 & Ch. 12 Dynamic Unmasking EQ `H(w, L)` (`apply_cross_adaptive_unmask`)**:
     Reiss's multi-track unmasking + Ch. 12 Dynamic EQ (pp. 302-303): when >= 2 files
     collide in the same SE band, notch depth scales monotonically with band level L_w
     on masked companions while leaving dominant tracks & pinned harmonics intact.
  4. **Ch. 6 & Ch. 12 Lookahead Soft-Knee + Sidechain HPF + Parallel Upward Compression
     (`apply_lookahead_soft_knee`)**:
     Soft-knee gain curve (Ch. 6 p. 141) + Sidechain High-Pass (Ch. 12 p. 301) + Parallel
     dry+wet upward boost (Ch. 12 pp. 298-299, Fig. 12.12) lifting lean companion files
     without crushing hot-path transients.
  5. **Ch. 9 Mid/Side (`M/S`) Stereo Matrix (`mid_side_encode`)**:
     Decomposes >= 2 correlated files into Mid (shared imports, identical blocks, shared
     signature contracts emitted ONCE) and Side (per-file unique deltas + compact diffs),
     reporting Stereo Width W in [0, 1].
  6. **Ch. 8 Channel Vocoder + Ch. 5 Ring-Mod Difference Sideband (`vocoder_cross_synth`)**:
     Extracts the 12-band spectral envelope + symbol excitation from a Modulator file
     (e.g. failing test / spec / diff) and shapes Carrier implementation files through it,
     isolating high-slew unexcited carrier symbols as `f_carrier - f_modulator`.
  7. **Ch. 11 Convolution Repo IR (`build_repo_ir`)**, **Ch. 2-3 IIR Comb Notch
     (`comb_notch_note`)**, & **Ch. 10 Spatial Doppler Shift (`doppler_trajectory_shift`)**.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import difflib
import hashlib
import math
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from prism._safe_io import files_named_in
from prism.bands import SE_BIN_KEYS
from prism.radiation import RadiationSpectrum, measure_event_radiation
from prism.recursive import POLES_12, _score_unit_poles
from prism.skeleton_types import split_source_lines
from prism.skeleton import (
    CompressedEvent,
    CompressedSkeleton,
    SkeletonEvent,
    _file_header_tokens,
    _terms,
    estimate_tokens,
    event_mode_tokens,
    extract_call_edges,
    header_tokens_by_band,
    score_task_relevance,
)

__all__ = [
    "measure_event_slew",
    "measure_imd_crosstalk",
    "apply_anti_alias_oversample",
    "apply_split_band_deesser",
    "apply_cross_adaptive_unmask",
    "apply_lookahead_soft_knee",
    "update_session_envelope",
    "mid_side_encode",
    "solve_vbap_3d",
    "ambisonic_bformat_encode",
    "vocoder_cross_synth",
    "build_repo_ir",
    "comb_notch_note",
    "doppler_trajectory_shift",
    "KNOB_PRESETS",
    "select_knob_preset",
    "compute_frame_stats",
    "should_passthrough_cost_based",
    "compute_token_ledger",
]

# ---------------------------------------------------------------------------
# Ch. 7 (p. 180): Slew-Rate Curvature & Anti-Aliasing Oversampling Filter
# ---------------------------------------------------------------------------

_BRANCH_RX = re.compile(
    r"\b(?:if|elif|else|except|finally|match|case|switch|catch|for|while)\b|&&|\|\||\?[^?]"
)
_GUARD_RX = re.compile(
    r"\b(?:raise|assert|throw|abort|exit|nullptr|EINVAL|errno|return\s+(?:None|False|0|nullptr|-1))\b"
)
_MUTATION_RX = re.compile(
    r"\b(?:global|nonlocal|ctypes|CDLL|c_void_p|reinterpret_cast|DELETE|UPDATE|INSERT|"
    r"COMMIT|ROLLBACK|subprocess|environ|mutex|atomic|volatile|unsafe|memcpy|memmove)\b"
)
_IMPORT_LINE_RX = re.compile(
    r"^\s*(?:import\s+|from\s+\S+\s+import\s+|#include\s+[<\"])"
)
_CALL_IDENT_RX = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]{2,48})\s*\(")
_ATTR_IDENT_RX = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]{2,48})\b")
_IDENT_RX = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]{2,48})\b")

_PINNED_REASONS: frozenset[str] = frozenset(
    {"sidechain_key", "fm_modulator", "focus", "anti_alias"}
)
_CODE_KINDS: frozenset[str] = frozenset(
    {"func", "async_func", "method", "class"}
)
_MOD_STOP: frozenset[str] = frozenset(
    {
        # Python / JS / TS / Go / Rust / C / C++ syntax & ubiquitous boilerplate
        "def", "class", "return", "none", "true", "false", "self", "cls", "assert",
        "pytest", "test", "import", "from", "with", "pass", "raise", "except", "try",
        "elif", "else", "for", "while", "async", "await", "yield", "lambda", "and",
        "not", "str", "int", "float", "bool", "dict", "list", "set", "tuple", "any",
        "path", "len", "range", "print", "type", "isinstance", "getattr", "setattr",
        "void", "const", "static", "struct", "enum", "union", "typedef", "inline",
        "extern", "sizeof", "auto", "nullptr", "null", "nil", "var", "func", "pub",
        "mut", "let", "impl", "trait", "match", "switch", "case", "break", "continue",
        "default", "include", "define", "ifdef", "ifndef", "endif", "pragma",
        "unsigned", "signed", "long", "short", "double", "char", "byte", "string",
        "uint", "uint8", "uint16", "uint32", "uint64", "int8", "int16", "int32", "int64",
        "size_t", "ssize_t", "uintptr_t", "intptr_t", "usize", "isize",
        "this", "super", "public", "private", "protected", "override", "virtual",
        "final", "namespace", "using", "template", "typename", "package", "interface",
        "defer", "select", "goto", "new", "delete", "throw", "catch", "finally",
        "err", "error", "ctx", "val", "value", "ret", "res", "result", "tmp", "idx",
        "index", "ptr", "cap", "size", "count", "num", "data", "buf", "buffer",
        "info", "flag", "flags", "mode", "state", "name", "item", "node", "next",
        "prev", "head", "tail", "start", "end", "min", "max", "get", "set", "add",
        "init", "free", "make", "copy", "check", "status", "offset", "length",
        "handle", "context", "config", "options", "params", "args", "out", "src", "dst",
        "key", "keys", "msg", "req", "resp", "file", "line", "lines", "char", "bytes",
        "ok", "done", "ready", "valid", "empty", "full", "first", "last", "cur", "curr",
        "tostring", "hashcode", "equals", "clone", "display", "debug", "format", "fmt",
        "println", "printf", "fprintf", "snprintf", "assert_eq", "expect", "unwrap",
        "strcmp", "strlen", "memcpy", "memset", "memmove",
    }
)
_PROSE_SUFFIXES: frozenset[str] = frozenset({".md", ".markdown", ".txt", ".rst", ".org", ".adoc"})
_PROSE_DATE_RX = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}:\d{2}(?:\s?[AP]M)?\b", re.IGNORECASE)
_PROSE_WORD_RX = re.compile(r"[a-z][a-z0-9_.-]{2,}")
_PROSE_FILE_RX = re.compile(
    r"\b([A-Za-z0-9_-]{2,48}\.(?:py|ts|tsx|js|jsx|rs|go|cpp|hpp|c|h|sql|sh|ps1|md|json|yaml|yml|toml))\b"
)
_PROSE_BACKTICK_RX = re.compile(r"`([A-Za-z_][A-Za-z0-9_.:/-]{1,64})`")
_PROSE_NEG_BOUND_RX = re.compile(
    r"\b(?:never|must\s+not|do\s+not|don't|only|without|refuse|forbid|exclude|"
    r"fail[- ]closed|read[- ]only|cannot|no\s+(?:writes?|deletes?|network|loop))\b",
    re.IGNORECASE,
)
_DIFF_DEF_RX = re.compile(
    r"^[+-]\s*(?:def|async\s+def|class|function|export\s+(?:async\s+)?function|const|struct|fn)\s+"
    r"([A-Za-z_][A-Za-z0-9_]{2,48})\b",
    re.MULTILINE,
)
_DIFF_FILE_RX = re.compile(r"^(?:\+\+\+\s+b/|---\s+a/)([^\s\t]+)", re.MULTILINE)
_PROSE_STOP: frozenset[str] = frozenset(
    {
        "the", "and", "that", "this", "with", "from", "have", "been", "were", "what",
        "when", "where", "which", "their", "there", "these", "those", "about", "into",
        "over", "under", "after", "before", "only", "just", "also", "more", "most",
        "some", "each", "very", "such", "than", "then", "them", "they", "will", "would",
        "could", "should", "does", "done", "make", "made", "your", "here", "none",
        "still", "same", "next", "first", "last", "work", "file", "files", "line",
        "lines", "commit", "diff", "change", "changes", "note", "notes", "date",
    }
)


def _prose_token_set(text: str) -> set[str]:
    """Normalize prose/markdown into date-stripped content words for fuzzy matching."""
    cleaned = _PROSE_DATE_RX.sub(" ", text).lower()
    return {
        tok
        for tok in _PROSE_WORD_RX.findall(cleaned)
        if tok not in _PROSE_STOP and tok not in _MOD_STOP and not tok.isdigit()
    }


def _prose_bigrams(text: str) -> set[tuple[str, str]]:
    """Extract per-line content-word bigrams for cross-band prose/diff resonance."""
    out: set[tuple[str, str]] = set()
    for ln in text.splitlines():
        cleaned = _PROSE_DATE_RX.sub(" ", ln).lower()
        words = [
            tok
            for tok in _PROSE_WORD_RX.findall(cleaned)
            if tok not in _PROSE_STOP and tok not in _MOD_STOP and not tok.isdigit()
        ]
        for a, b in zip(words, words[1:]):
            if a != b:
                out.add((a, b))
    return out


def _is_prose_carrier(
    carrier_sources: Mapping[str, str],
    carrier_events: Sequence[SkeletonEvent],
    carrier_mode: str,
) -> bool:
    if carrier_mode == "prose":
        return True
    if carrier_mode == "code":
        return False
    if carrier_mode != "auto":
        raise ValueError(f"carrier_mode must be 'auto', 'code', or 'prose'; got {carrier_mode!r}")
    if any(ev.kind in _CODE_KINDS for ev in carrier_events):
        return False
    if carrier_sources and all(
        any(p.lower().endswith(suf) for suf in _PROSE_SUFFIXES) for p in carrier_sources
    ):
        return True
    return bool(carrier_events) and all(ev.kind not in _CODE_KINDS for ev in carrier_events)

_LICENSE_BANNER_RX = re.compile(
    r"\b(?:copyright|all rights reserved|spdx-license-identifier|apache license|mit license|bsd license|permission is hereby granted)\b",
    re.IGNORECASE,
)

# Cross-language architectural motif detectors for language-agnostic Mid/Side contrast
_ARCH_MOTIF_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("durability_watermark", re.compile(r"\b(?:commit(?:ted|Index|To)|fsync|fdatasync|wal_[a-z0-9_]+|checkpoint|durable|watermark|appliedIndex|sync_data)\b", re.IGNORECASE)),
    ("checksum_integrity", re.compile(r"\b(?:crc32|crc64|xxhash|sha256|checksum|digest|corrupt(?:ion)?|verify_?hash)\b", re.IGNORECASE)),
    ("duty_cycle_pacing", re.compile(r"\b(?:token_?bucket|rate_?limit|pacer|pacing|burst|tenacity|time_?limit|budget_?us|throttle|backpressure|duty_?cycle|dutyCycle|slowTick)\b", re.IGNORECASE)),
    ("atomic_cas_gate", re.compile(r"\b(?:compare_?exchange|CompareAndSwap|atomic_?fetch|cas_|__sync_bool_compare|__sync_val_compare)\b")),
    ("memory_ordering_fence", re.compile(r"\b(?:atomic_?load|atomic_?store|memory_order_(?:acquire|release|acq_rel|seq_cst)|atomic_thread_fence|smp_[rw]?mb|__atomic_load)\b")),
    ("rwlock_generation", re.compile(r"\b(?:RLock|RUnlock|shared_lock|unique_lock|rwlock|genid|seq_?lock|tbl_chng_cnt|read_?lock|write_?lock)\b")),
    ("event_loop_poll", re.compile(r"\b(?:epoll|kqueue|io_uring|aeProcessEvents|uv__io|poll|selector|event_?loop|wakeup|async_?cb)\b")),
    ("timer_deadline", re.compile(r"\b(?:timer|deadline|timeout|earliest_?timer|monotonic|steady_clock|elapsed|backoff|jitter)\b", re.IGNORECASE)),
    ("ring_buffer_queue", re.compile(r"\b(?:ring_?buff?(?:er)?|circular_?buff?(?:er)?|mpsc|spsc|fifo|queue_?push|dequeue|work_?queue|backlog|sequence_?barrier|gating_?seq)\b", re.IGNORECASE)),
    ("eviction_cache_sweep", re.compile(r"\b(?:evict(?:ion)?|lru|lfu|sweep|cache_?count|maxmemory|expire|ttl|reclaim)\b", re.IGNORECASE)),
    ("state_machine_reset", re.compile(r"\b(?:reset|become(?:Leader|Follower|Candidate)|transition|step_?down|term|quorum|election|unwind)\b|catch\s*\(\s*\.\.\.\s*\)")),
    ("arena_pool_alloc", re.compile(r"\b(?:arena|slab|freelist|bump_?alloc|pool_?alloc|refcount|rc_inc|rc_dec|mmap)\b", re.IGNORECASE)),
    ("trie_radix_btree", re.compile(r"\b(?:trie|radix_?tree|b_?tree|btree|sublist|prefix_?tree|patricia)\b", re.IGNORECASE)),
    ("zero_alloc_hotpath", re.compile(r"\b(?:noexcept|static_assert|stack_?alloc|fixed_?cap|prealloc|realtime|audio_?thread|no_?alloc)\b", re.IGNORECASE)),
    ("fail_closed_invariant", re.compile(r"\b(?:abort|panic|unreachable|invariant|fail_?closed|sodium_misuse|ORT_ENFORCE|debug_assert)\b")),
    ("capability_confinement", re.compile(r"\b(?:sandbox|confin|capability|allowlist|denylist|bounds_?check|mprotect|pledge|unveil)\b", re.IGNORECASE)),
    ("backpressure_flow_control", re.compile(r"\b(?:backpressure|flow_?control|credit|window_?size|high_?water|low_?water|congestion|cwnd|offer_?failed|wait_for_capacity)\b", re.IGNORECASE)),
    ("epoch_reclamation", re.compile(r"\b(?:quiescent|rcu_[a-z0-9_]+|hazard_?ptr|retire_?[a-z0-9_]*|defer_?free|gc_?step|gc_?sweep|epoch_?reclaim)\b", re.IGNORECASE)),
    ("lifecycle_phase_guard", re.compile(r"\b(?:Finalize|is_?finalized|freeze|frozen|sealed|Forbid|DemandFinalized|assert_?phase|immutable_?after)\b")),
)


_NOT_IMPL_STUB_RX = re.compile(
    r"\b(?:NotImplemented(?:Exception|Error)|UnsupportedOperationException|unimplemented!|todo!|NotImplementedError)\b"
)
_PRINT_DUMP_LEAF_RX = re.compile(r"(?:^|_)(?:print|dump|debug|format|show|trace|stringify)(?:_|$)", re.IGNORECASE)
_INLINE_TEST_LEAF_RX = re.compile(r"^(?:TEST_CASE|TEST_F|TEST_P|TEST|BENCHMARK|test_[a-z0-9_]+)$")
_NON_ENT_POLES: tuple[str, ...] = tuple(p for p in POLES_12 if p != "ENT")


def _strip_block_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)


def _compute_12pole_vector(text: str) -> dict[str, float]:
    counts = _score_unit_poles(text)
    total = float(sum(counts.values()))
    if total <= 0.0:
        return {p: 0.0 for p in POLES_12}
    return {p: round(counts.get(p, 0.0) / total, 4) for p in POLES_12}


def _cosine_similarity(vec_a: Mapping[str, float], vec_b: Mapping[str, float], keys: Sequence[str] = POLES_12) -> float:
    dot = sum(vec_a.get(k, 0.0) * vec_b.get(k, 0.0) for k in keys)
    na = math.sqrt(sum(vec_a.get(k, 0.0) ** 2 for k in keys))
    nb = math.sqrt(sum(vec_b.get(k, 0.0) ** 2 for k in keys))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def _detect_arch_motifs(text: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for name, rx in _ARCH_MOTIF_PATTERNS:
        cnt = len(rx.findall(text))
        if cnt >= 2:
            found[name] = cnt
    return found


def _rebuild_comp(
    comp: CompressedSkeleton,
    items: Sequence[CompressedEvent],
    *,
    amortize_paths: bool = False,
) -> CompressedSkeleton:
    raw_by_b: dict[str, int] = {}
    comp_by_b = header_tokens_by_band(items, amortize_paths=amortize_paths)
    for ce in items:
        raw_by_b[ce.event.band] = raw_by_b.get(ce.event.band, 0) + ce.event.raw_tokens
        comp_by_b[ce.event.band] = comp_by_b.get(ce.event.band, 0) + ce.tokens_used
    comp_tot = sum(comp_by_b.values())
    raw_tot = comp.raw_total_tokens
    return CompressedSkeleton(
        events=tuple(items),
        raw_total_tokens=raw_tot,
        compressed_total_tokens=comp_tot,
        compression_ratio=round(raw_tot / max(1, comp_tot), 2),
        per_band_raw=raw_by_b,
        per_band_compressed=comp_by_b,
        sidechain_active=comp.sidechain_active,
    )


def _slice_event_body(ev: SkeletonEvent, source_text: str) -> str:
    if not source_text:
        return ""
    from prism.skeleton import split_source_lines
    lines = split_source_lines(source_text)
    s = max(0, ev.start_line - 1)
    e = min(len(lines), ev.end_line)
    return "\n".join(lines[s:e])


def measure_event_slew(ev: SkeletonEvent, source_text: str) -> dict[str, Any]:
    """Measure local nonlinear slew rate (branch/guard/mutation density) for a SkeletonEvent.

    Reiss & McPherson Ch. 6: spans exceeding the Nyquist slew ceiling risk semantic
    aliasing (hallucinated edge cases / rework) if aggressively downsampled.
    """
    body = _slice_event_body(ev, source_text)
    non_empty = [ln for ln in body.splitlines() if ln.strip() and not ln.strip().startswith(("#", "//", "/*", "*"))]
    body_lines = max(1, len(non_empty))
    joined = "\n".join(non_empty)

    from prism.bio_primitives import classify_line_blast_slot

    slot2_lines = 0
    slot3_lines = 0
    for raw_ln in body.splitlines():
        if not raw_ln.strip():
            continue
        sl, _ = classify_line_blast_slot(raw_ln)
        if sl == 2:
            slot2_lines += 1
        elif sl == 3:
            slot3_lines += 1

    branches = len(_BRANCH_RX.findall(joined))
    guards = len(_GUARD_RX.findall(joined))
    mutations = len(_MUTATION_RX.findall(joined))
    # Weighted transient energy: guards & FFI/DB mutations alias harder than plain loops
    transients = branches + int(round(1.5 * guards)) + int(round(2.0 * mutations))
    slew_rate = round(transients / body_lines, 3)
    slot2_density = round(slot2_lines / body_lines, 3)
    # Boundary radiation is length-independent: one gamma emitter in a 200-line
    # function is never diluted by body_lines.
    rad = measure_event_radiation(ev, source_text)
    nyquist_exceeded = (
        ev.kind in _CODE_KINDS
        and body_lines >= 4
        and ((slew_rate >= 0.30 and transients >= 3) or (mutations >= 2 and transients >= 4))
    ) or (ev.kind in _CODE_KINDS and rad.gamma >= 1)
    return {
        "event_id": ev.event_id,
        "body_lines": body_lines,
        "branches": branches,
        "guards": guards,
        "mutations": mutations,
        "transients": transients,
        "slew_rate": slew_rate,
        "slot2_switches": slot2_lines,
        "slot3_wobble": slot3_lines,
        "slot2_density": slot2_density,
        "nyquist_exceeded": nyquist_exceeded,
        "beta_emitters": rad.beta,
        "gamma_emitters": rad.gamma,
        "radiation_tier": rad.tier,
        "radiation_badges": list(rad.badges),
    }


def _build_radiation_receipt(
    items: Sequence[CompressedEvent],
    rad_by_idx: Mapping[int, RadiationSpectrum],
    *,
    limit: int = 12,
) -> list[dict[str, Any]]:
    rows: list[tuple[int, int, str, dict[str, Any]]] = []
    for idx, rad in rad_by_idx.items():
        ce = items[idx]
        if ce.mode == "full" or ce.event.kind not in _CODE_KINDS or not rad.emits_radiation:
            continue
        rows.append(
            (
                -rad.gamma,
                -rad.beta,
                ce.event.event_id,
                {"event_id": ce.event.event_id, "mode": ce.mode, "tier": rad.tier, "badges": list(rad.badges)},
            )
        )
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    return [r[3] for r in rows[:limit]]


def apply_anti_alias_oversample(
    comp: CompressedSkeleton,
    sources_by_path: Mapping[str, str],
    *,
    task: str = "",
    max_oversample_tokens: int = 260,
    max_upgrades: int = 5,
    headroom_tokens: int | None = None,
    amortize_paths: bool = False,
) -> tuple[CompressedSkeleton, dict[str, Any]]:
    """Ch. 6 Anti-Aliasing Oversampling Filter: promote Nyquist-exceeding spans to prevent rework."""
    if not comp.events:
        return comp, {
            "oversampled": 0,
            "oversampled_ids": [],
            "nyquist_hotspots": [],
            "max_slew_rate": 0.0,
            "radiation_receipt": [],
        }

    events = [ce.event for ce in comp.events]
    rel = score_task_relevance(events, task, include_path_terms=True) if task.strip() else [0.0] * len(events)

    slew_rows: list[tuple[int, dict[str, Any], float]] = []
    max_slew = 0.0
    hotspots: list[dict[str, Any]] = []
    rad_by_idx: dict[int, RadiationSpectrum] = {}
    lines_by_path: dict[str, tuple[str, ...]] = {p: split_source_lines(s) for p, s in sources_by_path.items()}
    for idx, ce in enumerate(comp.events):
        if ce.event.kind not in _CODE_KINDS:
            continue
        src = sources_by_path.get(ce.event.path, "")
        m = measure_event_slew(ce.event, src)
        rad_by_idx[idx] = measure_event_radiation(ce.event, src, lines=lines_by_path.get(ce.event.path))
        if m["slew_rate"] > max_slew:
            max_slew = m["slew_rate"]
        if m["nyquist_exceeded"]:
            hotspots.append({"event_id": ce.event.event_id, "slew_rate": m["slew_rate"], "transients": m["transients"]})
            slew_rows.append((idx, m, rel[idx]))

    hotspots.sort(key=lambda r: (-r["slew_rate"], -r["transients"], r["event_id"]))
    if not slew_rows:
        return comp, {
            "oversampled": 0,
            "oversampled_ids": [],
            "nyquist_hotspots": [],
            "max_slew_rate": round(max_slew, 3),
            "radiation_receipt": _build_radiation_receipt(comp.events, rad_by_idx),
        }

    # Rank candidates by combined relevance + slew curvature
    slew_rows.sort(key=lambda r: (-(1.0 + 2.5 * r[2]) * r[1]["slew_rate"], -r[1]["transients"]))

    items = list(comp.events)
    oversampled_ids: list[str] = []
    added_tokens = 0
    for idx, m, r_score in slew_rows:
        if len(oversampled_ids) >= max_upgrades:
            break
        ce = items[idx]
        rad = rad_by_idx.get(idx)
        # Gamma emitters ducked to addr may surface as stub (never full) inside headroom.
        gamma_duck = ce.reason == "synergy_duck" and ce.mode == "addr" and rad is not None and rad.gamma >= 1
        if (ce.reason == "synergy_duck" and not gamma_duck) or ce.mode == "full":
            continue
        # Only oversample task-relevant or structurally adjacent spans when a task is set
        in_scope = (
            gamma_duck
            or (not task.strip())
            or (r_score > 0.0)
            or (ce.reason in ("reverb_1hop", "neighbor_guard", "synergy_fuse", "focus"))
        )
        if not in_scope:
            continue

        ev = ce.event
        stub_t = event_mode_tokens(ev, "stub", amortize_paths=amortize_paths)
        full_t = event_mode_tokens(ev, "full", amortize_paths=True) if amortize_paths else ev.raw_tokens
        if gamma_duck:
            new_mode, new_tok = "stub", stub_t
        elif ce.mode == "addr":
            # Promote addr -> full only if compact & directly relevant; else addr -> stub
            if ev.raw_tokens <= max_oversample_tokens and (r_score >= 0.25 or ce.reason in ("synergy_fuse", "focus")):
                new_mode, new_tok = "full", full_t
            else:
                new_mode, new_tok = "stub", stub_t
        elif ce.mode == "stub" and ev.raw_tokens <= max_oversample_tokens and (r_score > 0.0 or ce.reason in ("reverb_1hop", "synergy_fuse", "focus")):
            new_mode, new_tok = "full", full_t
        else:
            continue

        delta = max(0, new_tok - ce.tokens_used)
        if headroom_tokens is not None and (added_tokens + delta) > headroom_tokens:
            # Try degrading full target to stub if that still upgrades addr -> stub inside headroom
            if ce.mode == "addr" and new_mode == "full":
                stub_delta = max(0, stub_t - ce.tokens_used)
                if added_tokens + stub_delta <= headroom_tokens:
                    new_mode, new_tok, delta = "stub", stub_t, stub_delta
                else:
                    continue
            else:
                continue

        items[idx] = CompressedEvent(ev, new_mode, new_tok, "anti_alias")
        added_tokens += delta
        oversampled_ids.append(ev.event_id)

    rebuilt = _rebuild_comp(comp, items, amortize_paths=amortize_paths) if oversampled_ids else comp
    return rebuilt, {
        "oversampled": len(oversampled_ids),
        "oversampled_ids": oversampled_ids,
        "nyquist_hotspots": hotspots[:6],
        "max_slew_rate": round(max_slew, 3),
        "radiation_receipt": _build_radiation_receipt(items, rad_by_idx),
    }


_GENERIC_HARMONIC_LEAVES: frozenset[str] = frozenset(
    {
        "main", "run", "init", "__init__", "get", "set", "handle", "process",
        "execute", "build", "parse", "load", "save", "read", "write", "update",
        "check", "validate", "render", "format", "helper", "wrapper", "close",
    }
)


def measure_imd_crosstalk(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
    *,
    max_pairs: int = 6,
) -> dict[str, Any]:
    """Ch. 7 (p. 177, Eq. 7.12-7.15) Intermodulation Distortion (IMD) Cross-Talk Guard.

    When two non-harmonically related high-slew nonlinear spans (distinct files with no
    direct call-graph edge and no shared contract) enter one nonlinear context window
    simultaneously, cross-terms `sin(f1)*sin(f2) -> f1 +/- f2` create discordant
    intermodulation (LLM cross-file rule bleed / hallucination). Measures pairwise
    non-harmonic `s_i * s_j` cross-talk energy and flags isolation candidates.
    """
    hotspots_by_path: dict[str, list[tuple[SkeletonEvent, float, int]]] = defaultdict(list)
    for ev in events:
        if ev.kind not in _CODE_KINDS:
            continue
        m = measure_event_slew(ev, sources_by_path.get(ev.path, ""))
        if m["nyquist_exceeded"]:
            hotspots_by_path[ev.path].append((ev, float(m["slew_rate"]), int(m["transients"])))

    if len(hotspots_by_path) < 2:
        return {"imd_risk": 0.0, "severity": "none", "non_harmonic_pairs": []}

    # Keep top-4 hotspots PER FILE (capped at 16 total) so one noisy monolith never starves cross-file pairs
    per_file_top: list[tuple[SkeletonEvent, float, int]] = []
    for plist in hotspots_by_path.values():
        plist.sort(key=lambda h: (-h[1], -h[2], h[0].event_id))
        per_file_top.extend(plist[:4])
    per_file_top.sort(key=lambda h: (-h[1], -h[2], h[0].event_id))
    top_h = per_file_top[:16]
    # Guarantee >= 2 distinct files survive the global 16-item cap
    if len({h[0].path for h in top_h}) < 2:
        first_p = top_h[0][0].path
        other = next((h for h in per_file_top if h[0].path != first_p), None)
        if other is not None:
            top_h[-1] = other

    edges = extract_call_edges([h[0] for h in top_h], sources_by_path)

    pairs: list[dict[str, Any]] = []
    total_imd = 0.0
    for i in range(len(top_h)):
        ev_a, s_a, _ = top_h[i]
        leaf_a = _leaf_name(ev_a)
        for j in range(i + 1, len(top_h)):
            ev_b, s_b, _ = top_h[j]
            if ev_a.path == ev_b.path:
                continue
            # Harmonic coupling check: direct call edge OR non-generic shared contract name
            leaf_b = _leaf_name(ev_b)
            shared_contract = (
                leaf_a == leaf_b
                and leaf_a.lower() not in _GENERIC_HARMONIC_LEAVES
                and len(leaf_a) >= 5
            )
            is_harmonic = (
                ev_b.event_id in edges.get(ev_a.event_id, ())
                or ev_a.event_id in edges.get(ev_b.event_id, ())
                or shared_contract
            )
            if is_harmonic:
                continue
            product = round(s_a * s_b, 3)
            total_imd += product
            pairs.append(
                {
                    "a": ev_a.event_id,
                    "b": ev_b.event_id,
                    "bands": f"{ev_a.band} x {ev_b.band}",
                    "imd_product": product,
                }
            )

    pairs.sort(key=lambda r: (-r["imd_product"], r["a"], r["b"]))
    total_imd = round(total_imd, 3)
    if total_imd >= 3.0:
        sev = "high"
    elif total_imd >= 0.8:
        sev = "moderate"
    elif total_imd > 0.0:
        sev = "low"
    else:
        sev = "none"

    out: dict[str, Any] = {
        "imd_risk": total_imd,
        "severity": sev,
        "non_harmonic_pairs": pairs[:max_pairs],
    }
    if sev in ("moderate", "high") and pairs:
        out["warning"] = (
            f"Ch. 7 IMD cross-talk ({sev}, risk={total_imd:.2f}): {len(pairs)} non-harmonic "
            "high-slew pair(s) share this window; hydrate or edit sequentially to avoid rule bleed."
        )
    return out


# ---------------------------------------------------------------------------
# Ch. 12 (pp. 294-295, 298, 300-301): Pre-Compression Noise Gate & Split-Band De-Esser
# ---------------------------------------------------------------------------

_SIBILANT_KINDS: frozenset[str] = frozenset({"const", "imports", "doc"})
_SIBILANT_BANDS: frozenset[str] = frozenset({"IMPORTS", "BOILERPLATE", "DOCS", "DATA"})


def apply_split_band_deesser(
    comp: CompressedSkeleton,
    budget_tokens: int,
    *,
    task: str = "",
    addr_floor_cap_ratio: float = 0.45,
    addr_floor_cap_min: int = 240,
    amortize_paths: bool = False,
) -> tuple[CompressedSkeleton, list[str], dict[str, Any]]:
    """Ch. 12 Fig. 12.10 & Fig. 12.14a: Split-Band De-Esser + Pre-Compression Noise Gate.

    `addr_floor_cap_ratio` / `addr_floor_cap_min` are live knobs (see `KNOB_PRESETS`): the `[addr]`
    floor may take at most `max(addr_floor_cap_min, addr_floor_cap_ratio * budget_tokens)` tokens
    before the gate starts dropping the lowest-relevance tail.

    Runs BEFORE Dynamic EQ and Soft-Knee Compression (Order Summary #2, p. 298):
      1. Split-Band De-Esser (Fig. 12.14a, p. 300): isolates sibilant structural chatter
         (`const`/`imports`/`doc` or `IMPORTS`/`BOILERPLATE`/`DOCS`/`DATA` with zero task
         relevance) and compresses ONLY that band to `addr` without touching real logic.
      2. Pre-Compression Noise Gate (Fig. 12.10, pp. 294-295): when zero-relevance `[addr]`
         background noise alone exceeds 40% of `budget_tokens` (e.g. a 300-event monolith),
         gates lowest-priority zero-relevance noise BEFORE compression so compressor passes
         never crush wanted `[full]`/`[stub]` signal to keep irrelevant constants alive.
         Always keeps >= 2 entries per file and never gates pinned/fused/task/anti-alias spans.
    """
    if not comp.events or budget_tokens <= 0:
        return comp, [], {"deessed_events": 0, "gated_events": 0, "tokens_saved": 0}

    events = [ce.event for ce in comp.events]
    # Pure symbol/body relevance (no path-name bleed!) so a matching filename never shields 30 unrelated constants
    rel_sym = score_task_relevance(events, task, include_path_terms=False) if task.strip() else [0.0] * len(events)
    peak_rel = max(rel_sym, default=0.0)
    # Adaptive Noise Gate threshold T_gate (Ch. 6 & Ch. 12 Fig. 12.10): room hiss sits above 0.0!
    gate_thresh = min(0.18, 0.25 * peak_rel) if peak_rel > 0.0 else 0.0

    items = list(comp.events)
    deessed = 0
    tokens_saved = 0

    # Stage 1: Split-Band De-Esser — compress unreferenced sibilant bands (`full`/`stub` -> `addr`)
    sibilant_tok = sum(
        ce.tokens_used
        for i, ce in enumerate(items)
        if (ce.event.kind in _SIBILANT_KINDS or ce.event.band in _SIBILANT_BANDS)
        and rel_sym[i] <= gate_thresh
        and ce.reason not in _PINNED_REASONS
    )
    deess_active = comp.compressed_total_tokens > int(0.85 * budget_tokens) or sibilant_tok > int(0.25 * budget_tokens)
    if deess_active:
        for i, ce in enumerate(items):
            if ce.mode == "addr" or ce.reason in _PINNED_REASONS or ce.reason in ("synergy_fuse", "reverb_1hop"):
                continue
            is_sibilant = ce.event.kind in _SIBILANT_KINDS or ce.event.band in _SIBILANT_BANDS
            addr_t = event_mode_tokens(ce.event, "addr", amortize_paths=amortize_paths)
            if is_sibilant and rel_sym[i] <= gate_thresh and addr_t < ce.tokens_used:
                tokens_saved += ce.tokens_used - addr_t
                items[i] = CompressedEvent(ce.event, "addr", addr_t, "deess_notch")
                deessed += 1

    # Stage 2: Pre-Compression Noise Gate — guarantee addr floor never swamps >=55% of budget
    # (Ch. 12 Fig. 12.10 + p. 298 #2: gate lowest-signal tail BEFORE compression so wanted code stays [full]/[stub])
    gated_ids: list[str] = []
    hdr_floor = sum(header_tokens_by_band(items, amortize_paths=amortize_paths).values())
    addr_floor_tok = hdr_floor + sum(event_mode_tokens(ce.event, "addr", amortize_paths=amortize_paths) for ce in items)
    noise_ceiling = max(240, int(0.35 * budget_tokens))
    addr_floor_cap = max(int(addr_floor_cap_min), int(addr_floor_cap_ratio * budget_tokens))
    _signal_reasons = frozenset({"synergy_fuse", "reverb_1hop", "neighbor_guard", "task", "bus_hub", "parallel_upward"})

    # Tier-A candidates: below adaptive gate threshold T_gate (room hiss)
    # Tier-B fallback (only if addr floor STILL exceeds 45% of budget, e.g. 100+ weak-keyword matches in a monolith):
    # non-pinned lowest-relevance tail so direct signal retains >=55% of budget for [full]/[stub]!
    over_floor = addr_floor_tok > addr_floor_cap
    noise_candidates = [
        i
        for i, ce in enumerate(items)
        if ce.reason not in _PINNED_REASONS
        and ce.reason not in _signal_reasons
        and (
            (
                rel_sym[i] <= gate_thresh
                and (ce.mode == "addr" or ce.event.kind in _SIBILANT_KINDS or (over_floor and ce.mode == "stub"))
            )
            or over_floor
        )
    ]
    noise_tok = sum(items[i].tokens_used for i in noise_candidates if rel_sym[i] <= gate_thresh)

    if (over_floor or (comp.compressed_total_tokens > budget_tokens and noise_tok > noise_ceiling)) and noise_candidates:
        file_counts = Counter(ce.event.path for ce in items)
        # Gate lowest-value noise first: below-threshold room hiss before weak tail,
        # sibilants/constants/imports/blocks BEFORE callable defs (even in synergy_duck files!), lowest rel first
        _substantive_kinds = frozenset({"func", "async_func", "method", "class", "heading"})
        noise_candidates.sort(
            key=lambda i: (
                0 if rel_sym[i] <= gate_thresh else 1,
                0 if items[i].event.kind in _SIBILANT_KINDS else (1 if items[i].event.kind not in _substantive_kinds else 2),
                0 if items[i].reason in ("synergy_duck", "deess_notch", "unmask_notch") else 1,
                round(rel_sym[i], 3),
                0 if items[i].mode == "addr" else 1,
                items[i].event.novelty_crest,
                -items[i].tokens_used,
            )
        )
        n_it = len(items)
        prev_live = [k - 1 for k in range(n_it)]
        next_live = [k + 1 for k in range(n_it)]
        drop_mask = [False] * n_it
        target_addr_cut = max(0, addr_floor_tok - addr_floor_cap)
        target_tok_cut = max(0, noise_tok - noise_ceiling)
        freed_addr = 0
        freed_event_tok = 0
        for idx in noise_candidates:
            if freed_addr >= target_addr_cut and (rel_sym[idx] > gate_thresh or freed_event_tok >= target_tok_cut):
                break
            p = items[idx].event.path
            # Always keep at least 2 entries per file for orientation
            if file_counts[p] <= 2:
                continue
            drop_mask[idx] = True
            file_counts[p] -= 1
            lp = prev_live[idx]
            rp = next_live[idx]
            if lp >= 0:
                next_live[lp] = rp
            if rp < n_it:
                prev_live[rp] = lp
            hdr_freed = 0
            if amortize_paths:
                p_left = items[lp].event.path if lp >= 0 else None
                p_right = items[rp].event.path if rp < n_it else None
                before_h = (
                    (_file_header_tokens(p) if (p and p != p_left) else 0)
                    + (_file_header_tokens(p_right) if (p_right and p_right != p) else 0)
                )
                after_h = _file_header_tokens(p_right) if (p_right and p_right != p_left) else 0
                hdr_freed = max(0, before_h - after_h)
            freed_addr += event_mode_tokens(items[idx].event, "addr", amortize_paths=amortize_paths) + hdr_freed
            freed_event_tok += items[idx].tokens_used
            tokens_saved += items[idx].tokens_used + hdr_freed
            gated_ids.append(items[idx].event.event_id)

        if gated_ids:
            items = [ce for i, ce in enumerate(items) if not drop_mask[i]]

    rebuilt = _rebuild_comp(comp, items, amortize_paths=amortize_paths) if (deessed or gated_ids) else comp
    return rebuilt, gated_ids, {
        "deessed_events": deessed,
        "gated_events": len(gated_ids),
        "tokens_saved": tokens_saved,
    }


# ---------------------------------------------------------------------------
# Ch. 4 & Ch. 12 (pp. 302-303): Cross-Adaptive Dynamic Unmasking EQ H(w, L)
# ---------------------------------------------------------------------------


def apply_cross_adaptive_unmask(
    comp: CompressedSkeleton,
    *,
    anchor_path: str = "",
    task: str = "",
    collision_floor_tokens: int = 100,
    amortize_paths: bool = False,
) -> tuple[CompressedSkeleton, dict[str, Any]]:
    """Ch. 4 & Ch. 12 Dynamic Unmasking EQ H(w, L): level-dependent notch on colliding companion bands."""
    paths = {ce.event.path for ce in comp.events}
    if len(paths) < 2:
        return comp, {"notched_events": 0, "colliding_bands": [], "tokens_unmasked": 0}

    events = [ce.event for ce in comp.events]
    rel = score_task_relevance(events, task, include_path_terms=True) if task.strip() else [0.0] * len(events)

    # Accumulate active energy (full/stub tokens) and priority score per (band, path)
    band_file_tok: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    band_file_score: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for i, ce in enumerate(comp.events):
        if ce.mode == "addr" or ce.reason in ("synergy_duck", "deess_notch"):
            continue
        b, p = ce.event.band, ce.event.path
        band_file_tok[b][p] += ce.tokens_used
        pin_bonus = 3.0 if ce.reason in _PINNED_REASONS else (1.0 if p == anchor_path else 0.0)
        band_file_score[b][p] += rel[i] + pin_bonus + 0.001 * ce.tokens_used

    colliding_bands: list[str] = []
    dominant_for_band: dict[str, str] = {}
    for b, file_map in band_file_tok.items():
        heavy = [p for p, tok in file_map.items() if tok >= collision_floor_tokens]
        if len(heavy) >= 2:
            dom = max(heavy, key=lambda p: (band_file_score[b][p], p == anchor_path, file_map[p]))
            colliding_bands.append(b)
            dominant_for_band[b] = dom

    if not colliding_bands:
        return comp, {"notched_events": 0, "colliding_bands": [], "tokens_unmasked": 0}

    items = list(comp.events)
    notched = 0
    tokens_saved = 0
    dynamic_depths: dict[str, float] = {}

    # Ch. 12 pp. 302-303 Dynamic EQ H(w, L): notch attenuation depth grows monotonically with band level L_w
    for b in sorted(colliding_bands):
        dom = dominant_for_band[b]
        by_companion: dict[str, list[int]] = defaultdict(list)
        for i, ce in enumerate(items):
            if ce.event.band != b or ce.event.path == dom:
                continue
            if ce.reason in _PINNED_REASONS or ce.reason in ("synergy_fuse", "reverb_1hop", "synergy_duck", "deess_notch"):
                continue
            if rel[i] >= 0.45:
                continue
            if ce.mode in ("full", "stub"):
                by_companion[ce.event.path].append(i)

        for p, idxs in by_companion.items():
            band_tok = band_file_tok[b].get(p, 0)
            if band_tok < collision_floor_tokens:
                continue
            # Normalized level L_w >= 1.0 -> describing-function depth D(w, L) in [0.35, 0.95]
            level_ratio = band_tok / max(1.0, float(collision_floor_tokens))
            depth = min(0.95, max(0.35, 1.0 - 1.0 / (1.0 + max(0.0, level_ratio - 0.5))))
            dynamic_depths[b] = max(dynamic_depths.get(b, 0.0), round(depth, 2))
            target_cut = max(1, int(round(band_tok * depth)))
            cut_so_far = 0
            # Lowest relevance and largest bloated events notched first
            idxs.sort(key=lambda i: (round(rel[i], 4), -items[i].tokens_used))
            for i in idxs:
                if cut_so_far >= target_cut:
                    break
                ce = items[i]
                ev = ce.event
                stub_t = event_mode_tokens(ev, "stub", amortize_paths=amortize_paths)
                addr_t = event_mode_tokens(ev, "addr", amortize_paths=amortize_paths)
                if ce.mode == "full":
                    if stub_t < ce.tokens_used:
                        saved = ce.tokens_used - stub_t
                        items[i] = CompressedEvent(ev, "stub", stub_t, "unmask_notch")
                        tokens_saved += saved
                        cut_so_far += saved
                        notched += 1
                    elif rel[i] <= 0.0 and addr_t < ce.tokens_used:
                        saved = ce.tokens_used - addr_t
                        items[i] = CompressedEvent(ev, "addr", addr_t, "unmask_notch")
                        tokens_saved += saved
                        cut_so_far += saved
                        notched += 1
                elif ce.mode == "stub" and level_ratio >= 1.5 and rel[i] <= 0.0 and addr_t < ce.tokens_used:
                    saved = ce.tokens_used - addr_t
                    items[i] = CompressedEvent(ev, "addr", addr_t, "unmask_notch")
                    tokens_saved += saved
                    cut_so_far += saved
                    notched += 1

    rebuilt = _rebuild_comp(comp, items, amortize_paths=amortize_paths) if notched else comp
    out_meta: dict[str, Any] = {
        "notched_events": notched,
        "colliding_bands": sorted(colliding_bands),
        "tokens_unmasked": tokens_saved,
    }
    if dynamic_depths:
        out_meta["dynamic_depth"] = dynamic_depths
    return rebuilt, out_meta


# ---------------------------------------------------------------------------
# Ch. 6 (p. 141) & Ch. 12 (pp. 298-301): Lookahead Soft-Knee + Sidechain HPF + Parallel Upward
# ---------------------------------------------------------------------------


def _return_to_threshold_excess_db(x: float, threshold: float = 1.0) -> float:
    """Ch. 6 (p. 155, Eq. 6.18, Fig. 6.9b) Return-to-threshold log-domain detector excess (dB).

    `threshold` is linear amplitude T_lin > 0 (corresponding to 10^(T_dB/20) in Eq. 6.18).
    Biases the detector at T_lin (`x_L = max(0, |x| - T_lin)`) and adds T_lin back before
    log conversion (`20*log10(x_L + T_lin) - 20*log10(T_lin)`), giving 0 dB below threshold
    with zero attack charging lag and smooth release.
    """
    t_lin = float(threshold)
    if t_lin <= 0.0:
        raise ValueError("'threshold' must be > 0 (linear amplitude).")
    x_l = max(0.0, abs(float(x)) - t_lin)
    x_g = 20.0 * math.log10(x_l + t_lin)
    t_db = 20.0 * math.log10(t_lin)
    return round(max(0.0, x_g - t_db), 3)


def _soft_knee_gain(x: float, threshold: float = 1.0, ratio: float = 4.0, knee: float = 0.25) -> float:
    """Reiss & McPherson Ch. 6 (p. 146 Eq. 6.4) soft-knee transfer curve with Eq. 6.18 threshold bias."""
    if x <= 0.0:
        return 1.0
    half_w = knee / 2.0
    if x <= threshold - half_w:
        y = x
    elif x >= threshold + half_w:
        y = threshold + (x - threshold) / ratio
    else:
        diff = x - threshold + half_w
        y = x + ((1.0 / ratio) - 1.0) * (diff * diff) / (2.0 * max(1e-6, knee))
    return max(0.05, min(1.0, y / x))


def update_session_envelope(
    state: dict[str, Any],
    delta_tokens: int,
    *,
    turn_budget_tokens: int = 320,
    tau_attack_turns: float = 1.0,
    tau_release_fast: float = 3.0,
    tau_release_slow: float = 6.0,
    ratio: float = 4.0,
    knee: float = 0.25,
) -> dict[str, Any]:
    """Ch. 6 (pp. 146-155, Eq. 6.4, 6.7, 6.14, 6.16, 6.18) Branching Envelope Follower.

    Tracks per-turn session token pressure `x_L = delta_tokens / turn_budget_tokens`:
      - Step-invariant coefficients (Eq. 6.7): `alpha = exp(-1 / tau)` (click-free!).
      - Level-corrected branching peak detector (Eq. 6.14): fast attack when `x_L > y_prev`,
        smooth release when `x_L <= y_prev`.
      - SSL-style dual auto-release (p. 149): lengthens `tau_R` from `tau_release_fast` to
        `tau_release_slow` during sustained multi-turn bloat (`sustained_hot >= 2`), preventing
        oscillation/pumping.
      - Feedforward soft-knee gain reduction (Eq. 6.4 & 6.16) returns `recommended_budget_scale`
        in `[0.25, 1.0]` without ever mutating the frozen prefix.
    """
    x_l = max(0.0, float(delta_tokens) / max(1.0, float(turn_budget_tokens)))
    y_prev = float(state.get("level", 0.0))
    sustained_hot = int(state.get("sustained_hot", 0))

    if x_l > 1.0:
        sustained_hot += 1
    else:
        sustained_hot = max(0, sustained_hot - 1)

    alpha_a = math.exp(-1.0 / max(0.1, tau_attack_turns))
    tau_r = tau_release_slow if sustained_hot >= 2 else tau_release_fast
    alpha_r = math.exp(-1.0 / max(0.1, tau_r))

    if x_l > y_prev:
        y_l = alpha_a * y_prev + (1.0 - alpha_a) * x_l
        phase = "attack"
    elif x_l < y_prev:
        y_l = alpha_r * y_prev + (1.0 - alpha_r) * x_l
        phase = "release"
    else:
        y_l = y_prev
        phase = "steady"

    gain = _soft_knee_gain(y_l, threshold=1.0, ratio=ratio, knee=knee)
    excess_db = _return_to_threshold_excess_db(y_l, threshold=1.0)
    gr_db = round(max(0.0, -20.0 * math.log10(max(1e-3, gain))), 2)

    state["level"] = round(y_l, 4)
    state["sustained_hot"] = sustained_hot
    state["phase"] = phase
    state["tau_release_turns"] = tau_r
    state["excess_db"] = excess_db
    state["gain_reduction_db"] = gr_db
    state["recommended_budget_scale"] = round(max(0.25, min(1.0, gain)), 3)
    return dict(state)


def apply_lookahead_soft_knee(
    comp: CompressedSkeleton,
    budget_tokens: int,
    *,
    task: str = "",
    ratio: float = 4.0,
    knee_width: float = 0.25,
    full_promote_raw_cap: int = 220,
    hysteresis_margin: float = 0.0,
    amortize_paths: bool = False,
) -> tuple[CompressedSkeleton, dict[str, Any]]:
    """Ch. 6 Lookahead Soft-Knee + Ch. 12 Sidechain HPF (p. 301) & Parallel Upward Boost (pp. 298-299).

    `hysteresis_margin` (OpenMC-style dead-band, off at `0.0`): when the frame is over budget by at
    most `budget_tokens * hysteresis_margin` tokens, nothing is demoted, so a one-token edit near the
    budget line cannot flip tiers (and bust a KV cache) from one turn to the next.

    `full_promote_raw_cap` is a live knob (see `KNOB_PRESETS`): the parallel upward boost lifts a
    `stub` to `full` only when its source is at most that many tokens.
    """
    paths = list(dict.fromkeys(ce.event.path for ce in comp.events))
    if len(paths) < 2:
        return comp, {"active": False, "ratio": ratio, "knee": knee_width, "gain_reduction_db": 0.0, "demoted_events": 0, "parallel_boosted": 0}

    events = [ce.event for ce in comp.events]
    rel = score_task_relevance(events, task, include_path_terms=True) if task.strip() else [0.0] * len(events)

    # Lookahead Pass with Ch. 12 p. 301 Sidechain High-Pass (ignore sibilant/gated bass noise in weight)
    file_idxs: dict[str, list[int]] = defaultdict(list)
    file_tok: dict[str, int] = defaultdict(int)
    file_weight: dict[str, float] = {}
    file_floor: dict[str, int] = {}

    for i, ce in enumerate(comp.events):
        p = ce.event.path
        file_idxs[p].append(i)
        file_tok[p] += ce.tokens_used

    for p in paths:
        idxs = file_idxs[p]
        ducked_only = all(comp.events[i].reason in ("synergy_duck", "deess_notch") for i in idxs)
        # Sidechain HPF: compute RMS task relevance over substantive (non-sibilant) symbols
        hpf_idxs = [
            i for i in idxs
            if comp.events[i].event.kind not in _SIBILANT_KINDS
            and comp.events[i].reason not in ("synergy_duck", "deess_notch", "unmask_notch")
        ] or idxs
        rms_rel = math.sqrt(sum((rel[i] * rel[i]) for i in hpf_idxs) / max(1, len(hpf_idxs)))
        pin_boost = sum(
            1.2 if comp.events[i].reason in _PINNED_REASONS else (0.5 if comp.events[i].reason in ("synergy_fuse", "reverb_1hop") else 0.0)
            for i in hpf_idxs
        )
        base = 0.05 if ducked_only else 0.20
        file_weight[p] = base + 2.0 * rms_rel + min(3.0, pin_boost)
        shortest = min(event_mode_tokens(comp.events[i].event, "stub", amortize_paths=amortize_paths) for i in idxs)
        file_floor[p] = min(file_tok[p], max(24, shortest))

    hdr_total = sum(header_tokens_by_band(comp.events, amortize_paths=amortize_paths).values())
    eff_budget = max(1, budget_tokens - hdr_total)
    total_w = sum(file_weight.values()) or 1.0
    fair_shares = {p: max(float(file_floor[p]), eff_budget * (file_weight[p] / total_w)) for p in paths}

    items = list(comp.events)
    demoted = 0
    parallel_boosted = 0
    per_file_gr_db: dict[str, float] = {}

    # Downward Soft-Knee Pass (when total exceeds budget)
    # Ch. 12 p. 301 Water-Filling Anti-Punching: lean files already <= fair_share stay UNTOUCHED
    # (0.0 dB GR); only bloated over-share files absorb the remaining budget compression!
    overage = comp.compressed_total_tokens - budget_tokens
    in_dead_band = hysteresis_margin > 0 and 0 < overage <= budget_tokens * hysteresis_margin
    if overage > 0 and not in_dead_band:
        under_paths = [p for p in paths if file_tok[p] <= fair_shares[p]]
        over_paths = [p for p in paths if file_tok[p] > fair_shares[p]]
        locked_tok = sum(file_tok[p] for p in under_paths)
        over_budget = max(sum(file_floor[p] for p in over_paths), eff_budget - locked_tok)

        raw_targets: dict[str, float] = {}
        for p in over_paths:
            overshoot = file_tok[p] / max(1.0, fair_shares[p])
            gain = _soft_knee_gain(overshoot, threshold=1.0, ratio=ratio, knee=knee_width)
            raw_targets[p] = max(float(file_floor[p]), file_tok[p] * gain)

        sum_over = sum(raw_targets.values()) or 1.0
        over_scale = min(1.0, over_budget / sum_over) if over_paths else 1.0
        file_quota: dict[str, int] = {}
        for p in under_paths:
            file_quota[p] = file_tok[p]
        for p in over_paths:
            file_quota[p] = max(file_floor[p], int(round(raw_targets[p] * over_scale)))

        for p in paths:
            quota = file_quota[p]
            curr = sum(items[i].tokens_used for i in file_idxs[p])
            orig_p = curr
            if curr <= quota:
                per_file_gr_db[p] = 0.0
                continue

            def _ev_pri(i: int) -> tuple[int, int, float, int]:
                ce = items[i]
                pinned = 2 if ce.reason in _PINNED_REASONS else (1 if ce.reason in ("synergy_fuse", "reverb_1hop", "neighbor_guard") else 0)
                substantive = 0 if ce.event.kind in _SIBILANT_KINDS else 1
                return (pinned, substantive, round(rel[i], 4), -ce.tokens_used)

            # Pass A: full -> stub inside over-quota file (never inflate cost)
            for i in sorted([k for k in file_idxs[p] if items[k].mode == "full" and items[k].reason not in _PINNED_REASONS], key=_ev_pri):
                if curr <= quota:
                    break
                ev = items[i].event
                stub_t = event_mode_tokens(ev, "stub", amortize_paths=amortize_paths)
                if stub_t >= items[i].tokens_used:
                    continue
                curr -= items[i].tokens_used - stub_t
                items[i] = CompressedEvent(ev, "stub", stub_t, items[i].reason)
                demoted += 1

            # Pass B: stub (or full whose stub>=cost) -> addr inside over-quota file (keep >= 1 stub per non-ducked file)
            stubs = [
                k
                for k in file_idxs[p]
                if (
                    items[k].mode == "stub"
                    or (
                        items[k].mode == "full"
                        and event_mode_tokens(items[k].event, "stub", amortize_paths=amortize_paths) >= items[k].tokens_used
                    )
                )
                and items[k].reason not in _PINNED_REASONS
            ]
            if curr > quota and len(stubs) > 1:
                for i in sorted(stubs, key=_ev_pri)[:-1]:
                    if curr <= quota:
                        break
                    ev = items[i].event
                    addr_t = event_mode_tokens(ev, "addr", amortize_paths=amortize_paths)
                    if addr_t >= items[i].tokens_used:
                        continue
                    curr -= items[i].tokens_used - addr_t
                    items[i] = CompressedEvent(ev, "addr", addr_t, items[i].reason)
                    demoted += 1

            gr = -20.0 * math.log10(max(1e-3, curr / max(1, orig_p)))
            per_file_gr_db[p] = round(max(0.0, gr), 2)

    # Ch. 12 pp. 298-299 (Fig. 12.12) Parallel Upward Compression:
    # Lift quiet/under-threshold companion files (curr < fair_share) when budget headroom remains,
    # preserving quiet invariants without disturbing loud hot-path peaks!
    curr_total = hdr_total + sum(ce.tokens_used for ce in items)
    headroom = budget_tokens - curr_total
    if headroom >= 24:
        for p in paths:
            if headroom < 24:
                break
            p_idxs = file_idxs[p]
            if all(items[i].reason in ("synergy_duck", "deess_notch") for i in p_idxs):
                continue
            curr_p = sum(items[i].tokens_used for i in p_idxs)
            if curr_p >= fair_shares[p]:
                continue
            # Pick top substantive compressed symbol in this quiet file to upward-boost
            cands = [
                i for i in p_idxs
                if items[i].mode in ("addr", "stub")
                and items[i].event.kind in _CODE_KINDS
                and items[i].reason not in ("synergy_duck", "deess_notch")
                and (not task.strip() or rel[i] > 0.0)
            ]
            if not cands:
                continue
            cands.sort(key=lambda i: (-rel[i], -items[i].event.novelty_crest))
            for i in cands[:2]:
                ev = items[i].event
                target_mode = "full" if (items[i].mode == "stub" and ev.raw_tokens <= full_promote_raw_cap) else ("stub" if items[i].mode == "addr" else None)
                if target_mode is None:
                    continue
                target_tok = (
                    event_mode_tokens(ev, "full", amortize_paths=True)
                    if (target_mode == "full" and amortize_paths)
                    else (ev.raw_tokens if target_mode == "full" else event_mode_tokens(ev, "stub", amortize_paths=amortize_paths))
                )
                delta = target_tok - items[i].tokens_used
                if delta <= 0 or delta > headroom or (curr_p + delta) > fair_shares[p] * 1.15:
                    continue
                items[i] = CompressedEvent(ev, target_mode, target_tok, "parallel_upward")
                curr_p += delta
                headroom -= delta
                parallel_boosted += 1

    changed = demoted > 0 or parallel_boosted > 0
    rebuilt = _rebuild_comp(comp, items, amortize_paths=amortize_paths) if changed else comp
    total_gr_db = -20.0 * math.log10(max(1e-3, rebuilt.compressed_total_tokens / max(1, comp.compressed_total_tokens)))
    return rebuilt, {
        "active": changed,
        "ratio": ratio,
        "knee": knee_width,
        "detector_mode": "return_to_threshold_eq6_18",
        "gain_reduction_db": round(max(0.0, total_gr_db), 2),
        "demoted_events": demoted,
        "parallel_boosted": parallel_boosted,
        "per_file_gr_db": {k: v for k, v in per_file_gr_db.items() if v > 0.0},
    }


# ---------------------------------------------------------------------------
# Ch. 9 (p. 213): Mid/Side (M/S) Stereo Matrix for Correlated Files / Swarms
# ---------------------------------------------------------------------------


def _norm_body_hash(text: str, path: str = "") -> str | None:
    """Hash indentation- and semantics-preserving code lines; return None for empty/comment/license blocks."""
    from prism.skeleton_types import is_comment_line as _is_line_comment, split_source_lines

    cleaned = _strip_block_comments(text)
    raw_lines = split_source_lines(cleaned)
    if _LICENSE_BANNER_RX.search(text[:800]) and len(raw_lines) <= 45:
        stripped_non_cmt = [
            ln.strip()
            for ln in raw_lines
            if ln.strip() and not _is_line_comment(ln.strip(), path) and not ln.strip().startswith(("*", "#"))
        ]
        if len(stripped_non_cmt) <= 2:
            return None
    norm_lines: list[str] = []
    for ln in raw_lines:
        stripped = ln.strip()
        if not stripped or _is_line_comment(stripped, path):
            continue
        indent_len = len(ln) - len(ln.lstrip(" \t"))
        norm_lines.append(ln[:indent_len] + re.sub(r"\s+", " ", stripped))
    joined = "\n".join(norm_lines)
    # Require substantive non-comment code so empty/comment/preprocessor stubs never collide on sha256("")
    if not norm_lines or len(re.sub(r"[\s{}\[\]();,]", "", joined)) < 24:
        return None
    return hashlib.sha256(joined.encode("utf-8", errors="replace")).hexdigest()[:16]


_GENERIC_MID_LEAF_RX = re.compile(
    r"^(?:__doc__|__file__|__main__|imports|config_L\d+(?:#\d+)?|sec_L\d+(?:#\d+)?|"
    r"chunk_\d+(?:#\d+)?|[A-Za-z0-9_.-]+:L\d+(?:#\d+)?)$"
)


def _leaf_name(ev: SkeletonEvent) -> str:
    return ev.event_id.split("::", 1)[-1]


def _blind_path_aliases(paths: Sequence[str]) -> tuple[dict[str, str], dict[str, str]]:
    """Build deterministic `@F0`, `@F1`, ... aliases (path->alias, alias->path) for blind mode."""
    path_to_alias: dict[str, str] = {}
    alias_to_path: dict[str, str] = {}
    for p in paths:
        if p not in path_to_alias:
            al = f"@F{len(path_to_alias)}"
            path_to_alias[p] = al
            alias_to_path[al] = p
    return path_to_alias, alias_to_path


def _is_substantive_line(ln: str, *, blind: bool = False) -> bool:
    if not ln.strip():
        return False
    if blind and not ln.strip(" \t\r\n\"'(),;\\"):
        return False
    return True


def _is_sub_diff_line(ln: str, *, blind: bool = False) -> bool:
    if ln.startswith(("--- ", "+++ ", "@@ ")) or ln[:1] not in ("-", "+", " "):
        return False
    return _is_substantive_line(ln[1:], blind=blind)


def _exact_block_lines(text: str) -> list[str]:
    """Split lines like ``split_source_lines`` while preserving a trailing empty line after ``\\n``/``\\r``."""
    if not text:
        return [""]
    lns = split_source_lines(text)
    if text.endswith(("\n", "\r")):
        return [*lns, ""]
    return lns


def mid_side_encode(
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[SkeletonEvent]],
    *,
    task: str = "",
    budget_tokens: int = 2_000,
    fuzzy_mid_threshold: float = 0.50,
    blind: bool = False,
    _include_internal: bool = False,
) -> dict[str, Any]:
    """Ch. 10 Mid/Side (`M/S`) Matrix: emit shared core ONCE (Mid) and unique deltas per channel (Side).

    For non-code prose/markdown channels (e.g. daily check-in logs, backlog snapshots,
    multi-turn transcripts), ``fuzzy_mid_threshold`` (default ``0.50``; set ``<= 0`` to
    disable) clusters near-duplicate sections across distinct files via date-stripped
    Jaccard similarity so each repeated block emits ONCE in Mid and ONLY its compact
    unified diff lands in subsequent Side channels.

    When ``blind=True``, replaces all user file paths with ``@F0``, ``@F1``, ... and
    alpha-normalizes symbols/bodies via :mod:`prism.blind_prime` so structural primes
    collapse identically into Mid without leaking user paths or identifier names.
    """
    paths = list(sources_by_path.keys())
    raw_total = sum(estimate_tokens(t) for t in sources_by_path.values())
    if len(paths) < 2:
        raise ValueError("mode='mid_side' requires at least 2 paths to decompose Mid (shared) vs Side (delta).")

    path_to_alias, blind_file_map = _blind_path_aliases(paths) if blind else ({p: p for p in paths}, {})
    if blind:
        from prism.blind_prime import alpha_normalize_signature, alpha_normalize_source

    # 1. Shared Imports/Includes (Mid) vs Unique Imports (Side)
    imports_by_file: dict[str, list[str]] = {}
    import_counts: Counter[str] = Counter()
    for p in paths:
        seen_p: set[str] = set()
        imp_list: list[str] = []
        for ln in sources_by_path[p].splitlines():
            if _IMPORT_LINE_RX.match(ln):
                norm = " ".join(ln.strip().split())
                if norm not in seen_p:
                    seen_p.add(norm)
                    imp_list.append(norm)
                    import_counts[norm] += 1
        imports_by_file[p] = imp_list

    shared_imports = sorted(ln for ln, c in import_counts.items() if c >= 2)
    shared_import_set = set(shared_imports)

    # 2. Group code/doc events by normalized body hash (Identical Mid) and leaf symbol name (Shared Contract)
    by_hash: dict[str, list[tuple[str, SkeletonEvent, str]]] = defaultdict(list)
    by_leaf: dict[str, list[tuple[str, SkeletonEvent, str]]] = defaultdict(list)
    blind_body_by_ev: dict[str, str] = {}
    all_evs: list[SkeletonEvent] = []
    for p in paths:
        src = sources_by_path[p]
        for ev in events_by_path.get(p, ()):
            if ev.kind == "imports":
                continue
            body = _slice_event_body(ev, src)
            leaf_nm = _leaf_name(ev)
            if blind:
                b_src = alpha_normalize_source(body, path=p, defined_names=(leaf_nm,)).blind_source
                blind_body_by_ev[ev.event_id] = b_src
                h = _norm_body_hash(b_src, path=p)
                if h is not None:
                    by_hash[h].append((p, ev, b_src))
            else:
                h = _norm_body_hash(body, path=p)
                if h is not None:
                    by_hash[h].append((p, ev, body))
                if ev.kind not in ("doc", "block") and leaf_nm not in ("__doc__", "imports"):
                    by_leaf[leaf_nm].append((p, ev, body))
            all_evs.append(ev)

    rel_map: dict[str, float] = {}
    if task.strip() and all_evs:
        scores = score_task_relevance(all_evs, task, include_path_terms=not blind)
        rel_map = {ev.event_id: sc for ev, sc in zip(all_evs, scores)}

    mid_identical_ids: set[str] = set()
    mid_blocks: list[tuple[int, str, frozenset[int]]] = []  # (header_line_count, rendered_block, skip_rel_lines)
    shared_identical_count = 0

    if shared_imports:
        if blind:
            mid_blocks.append((1, f"## MID · Shared Imports ({len(shared_imports)} common across >=2 channels)", frozenset()))
        else:
            imp_preview = "\n".join(shared_imports[:18])
            more = f"\n# (+{len(shared_imports) - 18} more shared imports)" if len(shared_imports) > 18 else ""
            mid_blocks.append((1, f"## MID · Shared Imports ({len(shared_imports)} common across >=2 files)\n{imp_preview}{more}", frozenset()))

    # Identical blocks across >= 2 distinct files -> emit ONCE in Mid
    ident_groups: list[tuple[float, str, list[tuple[str, SkeletonEvent, str]]]] = []
    for h, grp in by_hash.items():
        distinct_files = {p for p, _, _ in grp}
        if len(distinct_files) >= 2:
            pri = max(rel_map.get(ev.event_id, 0.0) for _, ev, _ in grp)
            ident_groups.append((pri, h, grp))
    ident_groups.sort(key=lambda x: (-x[0], -len(x[2]), x[2][0][1].event_id))

    for _, _, grp in ident_groups:
        shared_identical_count += 1
        locs = ", ".join(f"{path_to_alias[p]}:L{ev.start_line}-L{ev.end_line}" for p, ev, _ in grp[:4])
        rep_p, rep_ev, rep_body = grp[0]
        for _, ev, _ in grp:
            mid_identical_ids.add(ev.event_id)
        # Keep compact stub if huge, full if concise
        if blind:
            rep_sig = alpha_normalize_signature(rep_ev.signature, path=rep_p, symbol_name=_leaf_name(rep_ev))
            content = rep_body if estimate_tokens(rep_body) <= 140 else rep_sig
            hdr_m = f"## MID · Identical [{locs}]"
            mid_blocks.append((len(_exact_block_lines(hdr_m)), f"{hdr_m}\n{content}", frozenset()))
        else:
            content = rep_body if estimate_tokens(rep_body) <= 140 else rep_ev.signature
            hdr_m = f"## MID · Identical `{_leaf_name(rep_ev)}` [{locs}]"
            mid_blocks.append((len(_exact_block_lines(hdr_m)), f"{hdr_m}\n{content}", frozenset()))

    # Shared symbol names with DIVERGENT implementations -> shared signature in Mid, unified diff in Side
    divergent_ids: set[str] = set()
    divergent_diffs: dict[str, list[tuple[int, str]]] = defaultdict(list)
    shared_divergent_count = 0

    for leaf, grp in sorted(by_leaf.items()):
        # Never merge generic/positional chunk/doc labels (e.g. `config_L1`, `__doc__`, `kcfg:L1`)
        if _GENERIC_MID_LEAF_RX.match(leaf):
            continue
        # Skip ones already captured identically across all occurrences
        rem = [(p, ev, b) for p, ev, b in grp if ev.event_id not in mid_identical_ids]
        distinct_files = list(dict.fromkeys(p for p, _, _ in rem))
        if len(distinct_files) < 2:
            continue
        shared_divergent_count += 1
        base_p, base_ev, base_body = rem[0]
        locs = ", ".join(f"{p}:L{ev.start_line}-L{ev.end_line}" for p, ev, _ in rem[:4])
        distinct_sigs = list(dict.fromkeys(ev.signature.strip() for _, ev, _ in rem))
        if len(distinct_sigs) > 1:
            hdr_m = f"## MID · Shared Contract `{leaf}` (values/bodies DIFFER — see Side diffs) [{locs}]"
            hdr_m_h = len(_exact_block_lines(hdr_m))
            sig_items = [f"  - {p}: {ev.signature}" for p, ev, _ in rem[:4]]
            sig_skip: set[int] = set()
            rel_off = hdr_m_h
            for (p_s, _, _), item_s in zip(rem[:4], sig_items):
                pref_h = len(_exact_block_lines(f"  - {p_s}"))
                for k_s in range(max(0, pref_h - 1)):
                    sig_skip.add(rel_off + k_s)
                rel_off += len(_exact_block_lines(item_s))
            sig_preview = "\n".join(sig_items)
            mid_blocks.append((hdr_m_h, f"{hdr_m}\n{sig_preview}", frozenset(sig_skip)))
        else:
            hdr_m = f"## MID · Shared Contract `{leaf}` (divergent bodies — see Side diffs) [{locs}]"
            mid_blocks.append((len(_exact_block_lines(hdr_m)), f"{hdr_m}\n{base_ev.signature}", frozenset()))
        for p, ev, body in rem:
            divergent_ids.add(ev.event_id)
        # Compute compact symmetric diff against base_p for each subsequent channel
        base_lines = base_body.splitlines()
        for p, ev, body in rem[1:]:
            diff_lines = list(
                difflib.unified_diff(
                    base_lines,
                    body.splitlines(),
                    fromfile=f"{base_p}:{leaf}",
                    tofile=f"{p}:{leaf}",
                    n=1,
                    lineterm="",
                )
            )
            if diff_lines:
                clipped = diff_lines[:24]
                d_hdr_h = sum(len(_exact_block_lines(clipped[k])) for k in range(min(2, len(clipped))))
                if len(diff_lines) > 24:
                    clipped.append(f"... (+{len(diff_lines) - 24} diff lines; hydrate {ev.event_id})")
                divergent_diffs[p].append((d_hdr_h, "\n".join(clipped)))

    # 2c. Fuzzy Prose/Doc Mid Clustering (daily check-ins, transcripts, near-duplicate markdown sections)
    fuzzy_mid_ids: set[str] = set()
    fuzzy_mid_clusters = 0
    if 0.0 < fuzzy_mid_threshold <= 1.0 and len(paths) >= 2:
        path_order = {p: idx for idx, p in enumerate(paths)}
        prose_pool: list[tuple[int, str, SkeletonEvent, str, set[str]]] = []
        for p in paths:
            src = sources_by_path[p]
            for ev in events_by_path.get(p, ()):
                if (
                    ev.kind == "imports"
                    or ev.kind in _CODE_KINDS
                    or ev.event_id in mid_identical_ids
                    or ev.event_id in divergent_ids
                ):
                    continue
                body = blind_body_by_ev[ev.event_id] if blind else _slice_event_body(ev, src)
                toks = _prose_token_set(body)
                if len(toks) >= 8:
                    prose_pool.append((path_order[p], p, ev, body, toks))

        # Score cross-file pairs above threshold and greedily build 1-per-file clusters
        cand_pairs: list[tuple[float, int, int]] = []
        for i in range(len(prose_pool)):
            pi, _, _, _, ti = prose_pool[i]
            for j in range(i + 1, len(prose_pool)):
                pj, _, _, _, tj = prose_pool[j]
                if pi == pj:
                    continue
                inter = len(ti & tj)
                if inter < 5:
                    continue
                jac = inter / len(ti | tj)
                if jac >= fuzzy_mid_threshold:
                    cand_pairs.append((jac, i, j))
        cand_pairs.sort(
            key=lambda x: (
                -x[0],
                min(prose_pool[x[1]][0], prose_pool[x[2]][0]),
                prose_pool[x[1]][2].event_id,
                prose_pool[x[2]][2].event_id,
            )
        )

        # Build greedy clusters anchored at the earliest-channel representative
        claimed: set[int] = set()
        clusters: list[tuple[float, list[tuple[int, str, SkeletonEvent, str]]]] = []
        adj: dict[int, list[tuple[float, int]]] = defaultdict(list)
        for jac, i, j in cand_pairs:
            adj[i].append((jac, j))
            adj[j].append((jac, i))

        for jac, i, j in cand_pairs:
            if i in claimed or j in claimed:
                continue
            # Anchor at whichever channel appears earlier in `paths`
            seed = i if prose_pool[i][0] <= prose_pool[j][0] else j
            partner = j if seed == i else i
            used_paths = {prose_pool[seed][1], prose_pool[partner][1]}
            members_idx = [seed, partner]
            j_scores = [jac]
            claimed.add(seed)
            claimed.add(partner)
            # Pull additional channels whose best match to the anchor meets threshold
            for nb_jac, nb in sorted(adj[seed], key=lambda x: (-x[0], prose_pool[x[1]][0])):
                if nb in claimed or prose_pool[nb][1] in used_paths:
                    continue
                used_paths.add(prose_pool[nb][1])
                members_idx.append(nb)
                j_scores.append(nb_jac)
                claimed.add(nb)
            members = sorted(
                (prose_pool[idx][:4] for idx in members_idx),
                key=lambda m: (m[0], m[2].start_line),
            )
            avg_jac = sum(j_scores) / len(j_scores)
            clusters.append((avg_jac, members))

        clusters.sort(key=lambda c: (-len(c[1]), -c[0], c[1][0][2].event_id))
        for avg_jac, members in clusters:
            fuzzy_mid_clusters += 1
            _, base_p, base_ev, base_body = members[0]
            locs = ", ".join(f"{path_to_alias[p]}:L{ev.start_line}-L{ev.end_line}" for _, p, ev, _ in members[:4])
            if blind:
                base_sig = alpha_normalize_signature(base_ev.signature, path=base_p, symbol_name=_leaf_name(base_ev))
                content = base_body if estimate_tokens(base_body) <= 140 else base_sig
                hdr_f = f"## MID · Fuzzy Baseline [{locs} | jaccard={avg_jac:.2f}]"
                mid_blocks.append((len(_exact_block_lines(hdr_f)), f"{hdr_f}\n{content}", frozenset()))
            else:
                content = base_body if estimate_tokens(base_body) <= 140 else base_ev.signature
                hdr_f = f"## MID · Fuzzy Baseline `{_leaf_name(base_ev)}` [{locs} | jaccard={avg_jac:.2f}]"
                mid_blocks.append((len(_exact_block_lines(hdr_f)), f"{hdr_f}\n{content}", frozenset()))
            for _, _, ev, _ in members:
                fuzzy_mid_ids.add(ev.event_id)
            base_lines = base_body.splitlines()
            for _, p, ev, body in members[1:]:
                diff_lines = list(
                    difflib.unified_diff(
                        base_lines,
                        body.splitlines(),
                        fromfile=(
                            f"{path_to_alias[base_p]}:L{base_ev.start_line}-L{base_ev.end_line}"
                            if blind
                            else f"{base_p}:{_leaf_name(base_ev)}"
                        ),
                        tofile=(
                            f"{path_to_alias[p]}:L{ev.start_line}-L{ev.end_line}"
                            if blind
                            else f"{p}:{_leaf_name(ev)}"
                        ),
                        n=1,
                        lineterm="",
                    )
                )
                if diff_lines:
                    clipped = diff_lines[:20]
                    d_hdr_h = sum(len(_exact_block_lines(clipped[k])) for k in range(min(2, len(clipped))))
                    if len(diff_lines) > 20:
                        hyd_ref = f"{path_to_alias[p]}:L{ev.start_line}-L{ev.end_line}" if blind else ev.event_id
                        clipped.append(f"... (+{len(diff_lines) - 20} diff lines; hydrate {hyd_ref})")
                    divergent_diffs[p].append((d_hdr_h, "\n".join(clipped)))

    # 3. Side Channels: unique symbols + divergent diffs per file (tagged with exact block kind & header height!)
    side_blocks_by_file: dict[str, list[tuple[float, str, int, str]]] = defaultdict(list)
    for p in paths:
        uniq_imp = [ln for ln in imports_by_file[p] if ln not in shared_import_set]
        if uniq_imp and not blind:
            side_blocks_by_file[p].append((0.1, "unique_imports", 0, f"# unique imports ({len(uniq_imp)}): " + "; ".join(uniq_imp[:6])))
        for d_hdr_h, diff_txt in divergent_diffs.get(p, ()):
            side_blocks_by_file[p].append((2.0, "diff", d_hdr_h, diff_txt))
        al = path_to_alias[p]
        for ev in events_by_path.get(p, ()):
            if (
                ev.kind == "imports"
                or ev.event_id in mid_identical_ids
                or ev.event_id in divergent_ids
                or ev.event_id in fuzzy_mid_ids
            ):
                continue
            src = sources_by_path[p]
            body = blind_body_by_ev[ev.event_id] if blind else _slice_event_body(ev, src)
            r_sc = rel_map.get(ev.event_id, 0.0)
            slew = measure_event_slew(ev, src)
            pri = 1.5 * r_sc + (0.45 if slew["nyquist_exceeded"] else 0.0) + 0.1 * ev.novelty_crest
            if (r_sc > 0.15 or slew["nyquist_exceeded"]) and estimate_tokens(body) <= 130:
                blk_kind = "full"
                hdr_s = (
                    f"# {al}:L{ev.start_line}-L{ev.end_line} [SIDE full]"
                    if blind
                    else f"# {ev.event_id} (L{ev.start_line}-L{ev.end_line}) [SIDE full]"
                )
                blk_hdr_h = len(_exact_block_lines(hdr_s))
                blk = f"{hdr_s}\n{body}"
            else:
                if blind:
                    bsig = alpha_normalize_signature(ev.signature, path=p, symbol_name=_leaf_name(ev))
                    if bsig:
                        blk_kind = "stub"
                        hdr_s = f"# {al}:L{ev.start_line}-L{ev.end_line} [SIDE stub]"
                        blk_hdr_h = len(_exact_block_lines(hdr_s))
                        blk = f"{hdr_s}\n{bsig}"
                    else:
                        blk_kind = "addr"
                        blk_hdr_h = 0
                        blk = f"# {al}:L{ev.start_line}-L{ev.end_line} [SIDE addr]"
                else:
                    blk_kind = "stub"
                    hdr_s = f"# {ev.event_id} (L{ev.start_line}-L{ev.end_line}) [SIDE stub]"
                    blk_hdr_h = len(_exact_block_lines(hdr_s))
                    blk = f"{hdr_s}\n{ev.signature}"
            side_blocks_by_file[p].append((pri, blk_kind, blk_hdr_h, blk))
        side_blocks_by_file[p].sort(key=lambda x: -x[0])

    # Cross-language 12-band spectral similarity & architectural motif contrast (for A x B cross-domain pairs)
    pole_vecs = {p: _compute_12pole_vector(sources_by_path[p]) for p in paths}
    pair_cosines: list[float] = []
    non_ent_cosines: list[float] = []
    for i in range(len(paths)):
        for j in range(i + 1, len(paths)):
            pair_cosines.append(_cosine_similarity(pole_vecs[paths[i]], pole_vecs[paths[j]]))
            non_ent_cosines.append(_cosine_similarity(pole_vecs[paths[i]], pole_vecs[paths[j]], _NON_ENT_POLES))
    spectral_cosine = round(sum(pair_cosines) / max(1, len(pair_cosines)), 4) if pair_cosines else 0.0
    spectral_distance = round(max(0.0, 1.0 - spectral_cosine), 4)
    non_ent_spectral_cosine = round(sum(non_ent_cosines) / max(1, len(non_ent_cosines)), 4) if non_ent_cosines else 0.0
    non_ent_spectral_distance = round(max(0.0, 1.0 - non_ent_spectral_cosine), 4)

    motifs_by_file = {p: _detect_arch_motifs(sources_by_path[p]) for p in paths}
    motif_doc_freq: Counter[str] = Counter()
    for m_map in motifs_by_file.values():
        for m_name in m_map:
            motif_doc_freq[m_name] += 1
    shared_motifs = sorted(m for m, c in motif_doc_freq.items() if c >= 2)
    asymmetric_motifs: dict[str, list[str]] = {
        p: sorted(m for m in motifs_by_file[p] if motif_doc_freq[m] == 1)
        for p in paths
    }

    # Emit compact cross-language structural Mid block when lexical code Mid has no shared symbols/blocks
    if shared_identical_count == 0 and shared_divergent_count == 0 and (shared_motifs or any(asymmetric_motifs.values())):
        asym_parts = [f"{path_to_alias[p]}: [{', '.join(ms)}]" for p, ms in asymmetric_motifs.items() if ms]
        motif_lines = [
            f"## MID · Cross-Language Spectral & Motif Contrast (spectral_cos={spectral_cosine:.3f}, dist={spectral_distance:.3f})",
            f"- shared_motifs: {', '.join(shared_motifs) if shared_motifs else '(none)'}",
        ]
        if asym_parts:
            motif_lines.append("- asymmetric_motifs (transfer candidates): " + " | ".join(asym_parts))
        mid_blocks.append((1, "\n".join(motif_lines), frozenset()))

    # 4. Pack Mid + Side cleanly under budget_tokens
    task_hdr = "" if blind else (f" | task: {task[:120]}" if task.strip() else "")
    ch_names = ", ".join(f"{path_to_alias[p]} ({Path(p).suffix.lower() or 'text'})" for p in paths) if blind else ", ".join(paths)
    blind_hdr = " | blind=on" if blind else ""
    header = f"# PRISM MID/SIDE (M/S) MATRIX | channels={len(paths)} ({ch_names}){task_hdr}{blind_hdr}\n"
    avail = max(80, budget_tokens - estimate_tokens(header) - 56)
    mid_cap = max(64, int(avail * 0.55))

    emitted_mid: list[tuple[int, str, frozenset[int]]] = []
    mid_tok_used = 0
    truncated = False
    for m_hdr_h, blk, m_skip in mid_blocks:
        t = estimate_tokens(blk) + 4
        if mid_tok_used + t > mid_cap and emitted_mid:
            truncated = True
            continue
        emitted_mid.append((m_hdr_h, blk, m_skip))
        mid_tok_used += t

    side_budget = max(48, avail - mid_tok_used)
    per_side_cap = max(32, side_budget // len(paths))
    emitted_side_sections: list[str] = []
    emitted_side_entries: list[tuple[int, list[tuple[str, int, str]]]] = []
    side_tok_used = 0
    for p in paths:
        sec_hdr = f"## SIDE · {path_to_alias[p]} (unique delta)"
        sec_hdr_h = len(_exact_block_lines(sec_hdr))
        sec_lines = [sec_hdr]
        sec_entries: list[tuple[str, int, str]] = []
        used_p = estimate_tokens(sec_hdr) + 4
        for _, blk_kind, blk_hdr_h, blk in side_blocks_by_file[p]:
            t = estimate_tokens(blk) + 2
            if used_p + t > per_side_cap and len(sec_lines) > 1:
                truncated = True
                break
            sec_lines.append(blk)
            sec_entries.append((blk_kind, blk_hdr_h, blk))
            used_p += t
        if len(sec_lines) == 1:
            sec_lines.append("(identical to Mid — zero unique Side delta)")
        sec_txt = "\n".join(sec_lines)
        side_tok_used += estimate_tokens(sec_txt)
        emitted_side_sections.append(sec_txt)
        emitted_side_entries.append((sec_hdr_h, sec_entries))

    mid_body = "\n\n".join(b for _, b, _ in emitted_mid) if emitted_mid else "(No shared Mid structure detected — channels are orthogonal.)"
    side_body = "\n\n".join(emitted_side_sections)
    mid_tokens = estimate_tokens(mid_body) if emitted_mid else 0
    side_tokens = max(0, side_tok_used)
    stereo_width = round(side_tokens / max(1, mid_tokens + side_tokens), 3)

    # Exact line-index provenance for substantive Mid/Side blocks directly from structured emitted entries
    def _side_blk_is_non_addr_sub(blk_kind: str, blk_hdr_h: int, blk: str) -> bool:
        b_lns = _exact_block_lines(blk)
        if blk_kind in ("full", "stub"):
            return any(_is_substantive_line(ln, blind=blind) for ln in b_lns[blk_hdr_h:])
        if blk_kind == "diff":
            return any(_is_sub_diff_line(ln, blind=blind) for ln in b_lns[blk_hdr_h:])
        if blk_kind == "addr":
            return False
        return any(_is_substantive_line(ln, blind=blind) for ln in b_lns)

    def _mid_blk_is_code_sub(m_hdr_h: int, blk: str, m_skip: frozenset[int]) -> bool:
        m_lns = _exact_block_lines(blk)
        if not m_lns:
            return False
        if len(m_lns) == m_hdr_h and m_lns[0].lstrip().startswith(("## ", "### ")):
            return False
        if m_lns[0].startswith("## MID · Cross-Language Spectral & Motif Contrast"):
            return False
        return any(_is_substantive_line(m_lns[j], blind=blind) for j in range(m_hdr_h, len(m_lns)) if j not in m_skip)

    has_non_addr_ms = bool(
        any(_mid_blk_is_code_sub(mh, mb, msk) for mh, mb, msk in mid_blocks)
        or any(_side_blk_is_non_addr_sub(bk, bh, blk) for blks in side_blocks_by_file.values() for _, bk, bh, blk in blks)
    )
    sub_blind_ms = blind and has_non_addr_ms
    hdr_ms_cnt = len(split_source_lines(header)) + 1  # f"{header}\n{body}" -> body starts at hdr_ms_cnt
    ms_spans: list[dict[str, Any]] = []
    ms_cur = hdr_ms_cnt
    if emitted_mid:
        for m_i, (m_hdr_h, m_blk, m_skip) in enumerate(emitted_mid):
            if m_i > 0:
                ms_cur += 1
            m_lns = _exact_block_lines(m_blk)
            c_idxs = [
                ms_cur + j
                for j in range(m_hdr_h, len(m_lns))
                if j not in m_skip and _is_substantive_line(m_lns[j], blind=sub_blind_ms)
            ]
            is_hdr_only = len(m_lns) == m_hdr_h and m_lns[0].lstrip().startswith(("## ", "### "))
            is_meta_only = is_hdr_only or (
                has_non_addr_ms
                and bool(m_lns)
                and m_lns[0].startswith("## MID · Cross-Language Spectral & Motif Contrast")
            )
            ms_spans.append(
                {
                    "channel": "mid",
                    "hdr_idx": ms_cur + min(len(m_lns), max(1, m_hdr_h)) - 1,
                    "content_idxs": [] if is_meta_only else (c_idxs if c_idxs else ([ms_cur + len(m_lns) - 1] if len(m_lns) == m_hdr_h else [])),
                    "is_single_line": len(m_lns) == m_hdr_h and not is_meta_only,
                    "start_idx": ms_cur,
                    "end_idx": ms_cur + len(m_lns),
                }
            )
            ms_cur += len(m_lns)
    else:
        ms_cur += len(_exact_block_lines(mid_body))
    ms_cur += 1  # blank line separating mid_body and side_body
    for s_i, (sec_txt, (sec_hdr_h, sec_entries)) in enumerate(zip(emitted_side_sections, emitted_side_entries)):
        if s_i > 0:
            ms_cur += 1
        blk_cur = ms_cur + sec_hdr_h  # skip all lines of `## SIDE · <path> (unique delta)` framing header
        for blk_kind, blk_hdr_h, blk in sec_entries:
            b_lns = _exact_block_lines(blk)
            if blk_kind in ("full", "stub"):
                c_idxs = [
                    blk_cur + j
                    for j in range(blk_hdr_h, len(b_lns))
                    if _is_substantive_line(b_lns[j], blind=sub_blind_ms)
                ]
                ms_spans.append(
                    {
                        "channel": "side",
                        "hdr_idx": blk_cur + min(len(b_lns), max(1, blk_hdr_h)) - 1,
                        "content_idxs": c_idxs,
                        "is_single_line": False,
                        "start_idx": blk_cur,
                        "end_idx": blk_cur + len(b_lns),
                    }
                )
            elif blk_kind == "diff":
                c_idxs = [
                    blk_cur + j
                    for j in range(blk_hdr_h, len(b_lns))
                    if _is_sub_diff_line(b_lns[j], blind=sub_blind_ms)
                ]
                ms_spans.append(
                    {
                        "channel": "side",
                        "hdr_idx": blk_cur + min(len(b_lns), max(1, blk_hdr_h)) - 1,
                        "content_idxs": c_idxs,
                        "is_single_line": False,
                        "start_idx": blk_cur,
                        "end_idx": blk_cur + len(b_lns),
                    }
                )
            elif blk_kind == "addr":
                last_i = blk_cur + len(b_lns) - 1
                ms_spans.append(
                    {
                        "channel": "side",
                        "hdr_idx": last_i,
                        "content_idxs": [] if has_non_addr_ms else [last_i],
                        "is_single_line": not has_non_addr_ms,
                        "start_idx": blk_cur,
                        "end_idx": blk_cur + len(b_lns),
                    }
                )
            else:
                last_i = blk_cur + len(b_lns) - 1
                ms_spans.append(
                    {
                        "channel": "side",
                        "hdr_idx": last_i,
                        "content_idxs": [last_i],
                        "is_single_line": True,
                        "start_idx": blk_cur,
                        "end_idx": blk_cur + len(b_lns),
                    }
                )
            blk_cur += len(b_lns)
        ms_cur += len(_exact_block_lines(sec_txt))

    def _clip_body_to_budget(hdr: str, b_txt: str, ftr_est_tok: int, budget_tok: int) -> tuple[str, bool, bool, int, bool]:
        """Hard-enforce budget_tokens ceiling on rendered packet body when framing alone fits."""
        avail_body_tok = budget_tok - estimate_tokens(hdr) - ftr_est_tok
        if avail_body_tok <= 0:
            return "(Budget too tight for body; increase budget_tokens.)", True, True, 0, False
        if estimate_tokens(b_txt) <= avail_body_tok:
            return b_txt, False, False, len(split_source_lines(b_txt)), False
        max_chars = max(32, avail_body_tok * 4 - 28)
        orig_ms_lns = split_source_lines(b_txt)
        lines_kept: list[str] = []
        used_c = 0
        for ln in orig_ms_lns:
            ln_c = len(ln) + (1 if lines_kept else 0)
            if used_c + ln_c > max_chars:
                break
            lines_kept.append(ln)
            used_c += ln_c
        if not lines_kept:
            part = b_txt[:max_chars].rstrip()
            mid_c = bool(orig_ms_lns and part != orig_ms_lns[0].rstrip())
            return part + "\n... [clipped to budget]", True, False, (1 if part else 0), mid_c
        if len(lines_kept) == len(orig_ms_lns):
            return b_txt, False, False, len(lines_kept), False
        return "\n".join(lines_kept) + "\n... [clipped to budget]", True, False, len(lines_kept), False

    body = f"{mid_body}\n\n{side_body}"
    fuzzy_note = f", fuzzy={fuzzy_mid_clusters}" if fuzzy_mid_clusters else ""

    def _settle_ms_packet(b_txt: str, m_t: int, s_t: int, w_v: float) -> tuple[str, int]:
        pt_m = estimate_tokens(header + "\n" + b_txt) + 40
        pkt_m = ""
        for _ in range(5):
            r_m = round(raw_total / max(1, pt_m), 2) if raw_total else 1.0
            sv_m = round(100.0 * (1.0 - pt_m / max(1, raw_total)), 1) if raw_total else 0.0
            ftr_m = (
                f"\n# PRISM M/S FOOTER | raw={raw_total:,} tok -> ms={pt_m:,} tok ({r_m:.2f}x, {sv_m:.1f}% saved) "
                f"| mid={m_t:,} tok, side={s_t:,} tok, width={w_v:.3f} "
                f"| shared_imports={len(shared_imports)}, identical={shared_identical_count}, divergent={shared_divergent_count}{fuzzy_note}"
            )
            pkt_m = f"{header}\n{b_txt}\n{ftr_m}\n"
            c_m = estimate_tokens(pkt_m)
            if c_m == pt_m:
                break
            pt_m = c_m
        return pkt_m, pt_m

    has_substantive_ms_cands = bool(
        has_non_addr_ms
        or any(mb.startswith("## MID · Cross-Language Spectral & Motif Contrast") for _, mb, _ in mid_blocks)
    )
    ms_placeholder_only = bool(
        has_substantive_ms_cands and not any(sp["is_single_line"] or sp["content_idxs"] for sp in ms_spans)
    )
    orig_ms_truncated = truncated
    orig_ms_spans = list(ms_spans)
    orig_ms_body = body
    packet, pkt_tok = _settle_ms_packet(body, mid_tokens, side_tokens, stereo_width)
    unclipped_ms_tok = pkt_tok
    min_req_ms = 0
    if _include_internal and (pkt_tok > budget_tokens or ms_placeholder_only):
        valid_ms_spans = [sp for sp in orig_ms_spans if sp["is_single_line"] or sp["content_idxs"]]
        if not valid_ms_spans:
            min_req_ms = unclipped_ms_tok
        else:
            sp0_m = valid_ms_spans[0]
            end_m_idx = sp0_m["hdr_idx"] if sp0_m["is_single_line"] else sp0_m["content_idxs"][0]
            need_m_lns = max(1, end_m_idx - hdr_ms_cnt + 1)
            orig_m_lns = split_source_lines(orig_ms_body)
            prefix_m = "\n".join(orig_m_lns[:need_m_lns])
            hdr_tok_m = estimate_tokens(header)
            t_clip_m = estimate_tokens(header + "\n" + prefix_m + "\n... [clipped to budget]\n")
            t_av_m = hdr_tok_m + 42 + max(1, math.ceil((len(prefix_m) + 28) / 4.0))
            t_int_m = min(hdr_tok_m + 42 + estimate_tokens(orig_ms_body), t_av_m)
            min_req_ms = max(t_clip_m, t_int_m) if orig_ms_truncated else min(unclipped_ms_tok, max(t_clip_m, t_int_m))
    if pkt_tok > budget_tokens:
        body, was_clipped_ms, ms_placeholder_only, ms_kept_cnt, ms_mid_clip = _clip_body_to_budget(header, body, 42, budget_tokens)
        if was_clipped_ms:
            truncated = True
            if not ms_placeholder_only and not ms_spans:
                ms_placeholder_only = True
            elif not ms_placeholder_only and ms_spans:
                kept_pkt_lns = hdr_ms_cnt + ms_kept_cnt
                surv_ms = [
                    sp
                    for sp in ms_spans
                    if sp["hdr_idx"] < kept_pkt_lns
                    and (
                        (sp["is_single_line"] and not (ms_mid_clip and sp["hdr_idx"] == kept_pkt_lns - 1))
                        or (
                            not sp["is_single_line"]
                            and any(
                                ci < kept_pkt_lns and not (ms_mid_clip and ci == kept_pkt_lns - 1)
                                for ci in sp["content_idxs"]
                            )
                        )
                    )
                ]
                if not surv_ms:
                    ms_placeholder_only = True
                    ms_spans = []
                else:
                    body_lns_k = split_source_lines(body)
                    mid_lns_k = [
                        body_lns_k[idx - hdr_ms_cnt]
                        for sp in surv_ms
                        if sp["channel"] == "mid"
                        for idx in range(sp["start_idx"], min(sp["end_idx"], kept_pkt_lns))
                        if 0 <= idx - hdr_ms_cnt < len(body_lns_k)
                    ]
                    side_lns_k = [
                        body_lns_k[idx - hdr_ms_cnt]
                        for sp in surv_ms
                        if sp["channel"] == "side"
                        for idx in range(sp["start_idx"], min(sp["end_idx"], kept_pkt_lns))
                        if 0 <= idx - hdr_ms_cnt < len(body_lns_k)
                    ]
                    mid_tokens = estimate_tokens("\n".join(mid_lns_k)) if mid_lns_k else 0
                    side_tokens = estimate_tokens("\n".join(side_lns_k)) if side_lns_k else 0
                    stereo_width = round(side_tokens / max(1, mid_tokens + side_tokens), 3)
                    ms_spans = [
                        {
                            **sp,
                            "content_idxs": [ci for ci in sp["content_idxs"] if ci < kept_pkt_lns],
                            "end_idx": min(sp["end_idx"], kept_pkt_lns),
                        }
                        for sp in surv_ms
                    ]
        if ms_placeholder_only:
            mid_tokens = 0
            side_tokens = 0
            stereo_width = 0.0
        packet, pkt_tok = _settle_ms_packet(body, mid_tokens, side_tokens, stereo_width)

    ratio = round(raw_total / max(1, pkt_tok), 2) if raw_total else 1.0
    saved = round(100.0 * (1.0 - pkt_tok / max(1, raw_total)), 1) if raw_total else 0.0
    res_ms: dict[str, Any] = {
        "raw_tokens": raw_total,
        "packet_tokens": pkt_tok,
        "compression_ratio": ratio,
        "savings_pct": saved,
        "mid_tokens": mid_tokens,
        "side_tokens": side_tokens,
        "stereo_width": stereo_width,
        "spectral_cosine": spectral_cosine,
        "spectral_distance": spectral_distance,
        "non_ent_spectral_cosine": non_ent_spectral_cosine,
        "non_ent_spectral_distance": non_ent_spectral_distance,
        "shared_motifs": shared_motifs,
        "asymmetric_motifs": asymmetric_motifs,
        "shared_imports": len(shared_imports),
        "shared_identical_blocks": shared_identical_count,
        "shared_divergent_symbols": shared_divergent_count,
        "fuzzy_mid_clusters": fuzzy_mid_clusters,
        "truncated": truncated,
        "packet": packet,
    }
    if blind:
        res_ms["blind"] = True
        res_ms["blind_file_map"] = blind_file_map
    if _include_internal:
        res_ms["_block_spans"] = ms_spans
        if ms_placeholder_only:
            res_ms["_placeholder_only"] = True
        if min_req_ms > 0:
            res_ms["_min_required_tokens"] = min_req_ms
    return res_ms


# ---------------------------------------------------------------------------
# Ch. 8-9 Channel Vocoder + Ch. 7 Ring-Mod Difference Sideband
# ---------------------------------------------------------------------------


def vocoder_cross_synth(
    modulator_label: str,
    modulator_text: str,
    modulator_events: Sequence[SkeletonEvent],
    carrier_sources: Mapping[str, str],
    carrier_events: Sequence[SkeletonEvent],
    *,
    task: str = "",
    budget_tokens: int = 2_000,
    carrier_mode: str = "auto",
    blind: bool = False,
    _include_internal: bool = False,
) -> dict[str, Any]:
    """Ch. 8-9 Channel Vocoder + Ch. 7 Ring-Mod Difference Sideband (f_carrier - f_modulator).

    Modulator's 12-band envelope + symbol resonances gate the Carrier events; high-slew
    carrier functions receiving zero excitation surface as ``ring_diff_untested``.

    ``carrier_mode`` (``'auto'`` | ``'code'`` | ``'prose'``):
      - ``'code'``: classic symbol/call-site vocoder over code carriers.
      - ``'prose'``: prose/prompt truth-auditor mode — resonates file paths, basenames,
        backticked/diff-defined symbols, content bigrams, and negative-bound invariants
        against a code/diff modulator, surfacing unmentioned diff anchors as
        ``prompt_blind_spots`` and unmodulated prompt tokens as ``unexcited_waste_tokens``.
      - ``'auto'``: selects ``'prose'`` when carrier events contain no code functions/classes
        and carrier files are prose/markdown, else ``'code'``.
    """
    effective_mode = "prose" if _is_prose_carrier(carrier_sources, carrier_events, carrier_mode) else "code"
    mod_plus_task = f"{modulator_text}\n{task}"
    raw_carrier_tok = sum(estimate_tokens(t) for t in carrier_sources.values())
    raw_mod_tok = estimate_tokens(modulator_text) if modulator_text else 0
    raw_total = raw_carrier_tok + (raw_mod_tok if modulator_label not in carrier_sources else 0)

    all_voc_paths: list[str] = []
    if modulator_label != "task_envelope":
        all_voc_paths.append(modulator_label)
    for cp in carrier_sources.keys():
        if cp not in all_voc_paths:
            all_voc_paths.append(cp)
    path_to_alias, blind_file_map = _blind_path_aliases(all_voc_paths) if blind else ({p: p for p in all_voc_paths}, {})
    if blind:
        from prism.blind_prime import alpha_normalize_signature, alpha_normalize_source

    # 1. Extract 12-band spectral envelope from Modulator
    band_raw: Counter[str] = Counter()
    for ev in modulator_events:
        band_raw[ev.band] += max(1, ev.raw_tokens)
    max_b = max(band_raw.values()) if band_raw else 1
    envelope: dict[str, float] = {b: round(band_raw.get(b, 0) / max_b, 3) for b in SE_BIN_KEYS}

    # 2. Extract Modulator excitation lexicon (called symbols, attrs, identifiers, stems)
    mod_calls = {m.group(1).lower() for m in _CALL_IDENT_RX.finditer(mod_plus_task)} - _MOD_STOP
    mod_attrs = {m.group(1).lower() for m in _ATTR_IDENT_RX.finditer(mod_plus_task)} - _MOD_STOP
    mod_idents = {m.group(1).lower() for m in _IDENT_RX.finditer(mod_plus_task)} - _MOD_STOP
    mod_terms = {t for t in _terms(mod_plus_task) if len(t) >= 3 and t not in _MOD_STOP}

    n_carr = max(1, len(carrier_events))
    scored: list[dict[str, Any]] = []
    ring_diff_strict: list[dict[str, Any]] = []
    non_direct_code_rows: list[dict[str, Any]] = []
    gated_boilerplate = 0
    prose_audit: dict[str, Any] | None = None

    if effective_mode == "prose":
        # Prose-carrier truth auditor: paths, basenames, diff-defined symbols, bigrams, and negative bounds
        diff_files_raw = [m.group(1) for m in _DIFF_FILE_RX.finditer(modulator_text) if m.group(1) != "/dev/null"]
        mod_paths = {p.lower() for p in diff_files_raw} | {p.lower() for p in files_named_in(mod_plus_task)}
        mod_basenames = {p.rsplit("/", 1)[-1] for p in mod_paths} | {
            m.group(1).lower() for m in _PROSE_FILE_RX.finditer(mod_plus_task)
        }
        mod_defs = {m.group(1).lower() for m in _DIFF_DEF_RX.finditer(modulator_text)} - _MOD_STOP
        mod_backticks = {m.group(1).lower() for m in _PROSE_BACKTICK_RX.finditer(mod_plus_task)} - _MOD_STOP
        mod_anchors = mod_defs | mod_calls | mod_backticks | {
            t for t in mod_idents if ("_" in t and len(t) >= 5 and t not in _PROSE_STOP)
        }
        mod_bigrams = _prose_bigrams(mod_plus_task)
        mod_prose_terms = _prose_token_set(mod_plus_task)

        # Adaptive DF ceiling so small 1..5 section prompts never drop every shared term
        ev_prose_terms: list[set[str]] = []
        df_p: Counter[str] = Counter()
        for ev in carrier_events:
            body = _slice_event_body(ev, carrier_sources.get(ev.path, ""))
            ts = _prose_token_set(body)
            ev_prose_terms.append(ts)
            for t in ts:
                if t in mod_prose_terms:
                    df_p[t] += 1
        df_ceil = 1.01 if n_carr < 3 else (0.75 if n_carr < 6 else 0.45)
        rare_prose_terms = {t for t in mod_prose_terms if (df_p.get(t, 0) / n_carr) <= df_ceil}

        total_neg_bounds = 0
        for ev, ev_terms in zip(carrier_events, ev_prose_terms):
            src = carrier_sources.get(ev.path, "")
            body = _slice_event_body(ev, src)
            band_gain = 0.75 + 0.35 * envelope.get(ev.band, 0.0)

            ev_paths = {p.lower() for p in files_named_in(body)}
            ev_files = {p.rsplit("/", 1)[-1] for p in ev_paths} | {
                m.group(1).lower() for m in _PROSE_FILE_RX.finditer(body)
            }
            ev_backticks = {m.group(1).lower() for m in _PROSE_BACKTICK_RX.finditer(body)}
            ev_idents = {m.group(1).lower() for m in _IDENT_RX.finditer(body)}
            ev_bigrams = _prose_bigrams(body)
            neg_hits = len(_PROSE_NEG_BOUND_RX.findall(body))
            total_neg_bounds += neg_hits

            sym_res = 0.0
            hit_reasons: list[str] = []
            path_hits = (ev_paths & mod_paths) | (ev_files & mod_basenames)
            if path_hits:
                sym_res += min(3.2, 2.2 + 0.35 * (len(path_hits) - 1))
                hit_reasons.append(f"path:{sorted(path_hits)[0]}")

            anchor_hits = (ev_backticks | ev_idents) & mod_anchors
            if anchor_hits:
                sym_res += min(2.6, 1.8 + 0.25 * (len(anchor_hits) - 1))
                hit_reasons.append(f"anchor:{sorted(anchor_hits)[0]}")

            bg_hits = ev_bigrams & mod_bigrams
            if bg_hits:
                sym_res += min(1.8, 0.55 * len(bg_hits))
                hit_reasons.append(f"bigrams:{len(bg_hits)}")

            term_hits = ev_terms & rare_prose_terms
            if term_hits:
                idf_sum = sum(math.log((n_carr + 1.5) / (df_p.get(t, 0) + 0.5)) for t in term_hits)
                sym_res += min(1.8, 0.40 * idf_sum / math.sqrt(max(1, len(ev_terms))))

            # High-slew prose guard: explicit negative bounds boost already-resonant sections
            if neg_hits > 0 and sym_res >= 0.25:
                sym_res += min(0.55, 0.25 + 0.10 * neg_hits)
                hit_reasons.append(f"neg_bounds:{neg_hits}")

            excitation = round(band_gain * sym_res, 3)
            slew = measure_event_slew(ev, src)
            slew_energy = round(slew["slew_rate"] * math.log1p(slew["transients"]) * math.log1p(max(1, ev.raw_tokens)), 3)
            scored.append(
                {
                    "event": ev,
                    "excitation": excitation,
                    "band_gain": round(band_gain, 3),
                    "slew": slew,
                    "slew_energy": slew_energy,
                    "reasons": hit_reasons,
                }
            )

        # Compute Truth Deficit (f_modulator - f_carrier): diff-touched files/defs absent from prompt
        carrier_blob_lower = "\n".join(carrier_sources.values()).lower()
        blind_spots: list[str] = []
        seen_bs: set[str] = set()
        bs_file_idx = 0
        for fp in diff_files_raw:
            fpl = fp.lower()
            bn = fpl.rsplit("/", 1)[-1]
            if fpl not in carrier_blob_lower and bn not in carrier_blob_lower and fpl not in seen_bs:
                seen_bs.add(fpl)
                if blind:
                    blind_spots.append(f"file:@M{bs_file_idx}")
                    bs_file_idx += 1
                else:
                    blind_spots.append(f"file:{fp}")
        bs_sym_idx = 0
        for sym in sorted(mod_defs):
            if sym not in carrier_blob_lower and sym not in seen_bs:
                seen_bs.add(sym)
                if blind:
                    blind_spots.append(f"sym:@S{bs_sym_idx}")
                    bs_sym_idx += 1
                else:
                    blind_spots.append(f"sym:{sym}")

        unexcited_ev = [r["event"] for r in scored if r["excitation"] < 0.30]
        excited_ev_n = len(scored) - len(unexcited_ev)
        prose_audit = {
            "prompt_excitation_pct": round(100.0 * excited_ev_n / max(1, len(scored)), 1),
            "unexcited_waste_events": len(unexcited_ev),
            "unexcited_waste_tokens": sum(ev.raw_tokens for ev in unexcited_ev),
            "negative_bounds_count": total_neg_bounds,
            "prompt_blind_spots": blind_spots[:16],
            "prompt_blind_spot_count": len(blind_spots),
        }
    else:
        # Classic Code-carrier vocoder: compute IDF across carrier events and high-pass filter common nouns
        df: Counter[str] = Counter()
        for ev in carrier_events:
            for t in ev.body_terms:
                if t in mod_terms:
                    df[t] += 1
        df_cap = 0.30 if n_carr >= 8 else 0.35
        rare_mod_terms = {t for t in mod_terms if (df.get(t, 0) / n_carr) <= df_cap}

        # 3. Multiply Modulator envelope onto every Carrier event + isolate Ring-Mod difference sideband
        for ev in carrier_events:
            # Gate license/doc banners, imports, bare 1-line namespace stubs, and trivial #define macros out of vocoder resonance
            leaf_raw = _leaf_name(ev)
            sig_stripped = (ev.signature or "").lstrip()
            is_bare_ns = ev.kind == "namespace" or (ev.end_line <= ev.start_line + 1 and sig_stripped.startswith("namespace "))
            is_trivial_macro = (sig_stripped.startswith("#define ") and ev.raw_tokens < 40) or (
                ev.kind in ("const", "macro") and ev.raw_tokens < 24
            )
            short_orig_leaf = leaf_raw.split(".")[-1].split("::")[-1].split("@", 1)[0]
            is_inline_test = bool(_INLINE_TEST_LEAF_RX.match(short_orig_leaf))
            if ev.kind in ("doc", "imports") or leaf_raw in ("__doc__", "imports") or is_bare_ns or is_trivial_macro or is_inline_test:
                gated_boilerplate += 1
                continue
            src = carrier_sources.get(ev.path, "")
            leaf = leaf_raw.split(".")[-1].lower()
            # Cross-band harmonic coupling: direct symbol resonance isn't crushed when
            # modulator is TEST/DOCS and carrier is BUSINESS/API/DB; matching band boosts it further.
            band_gain = 0.65 + 0.55 * envelope.get(ev.band, 0.0)

            sym_res = 0.0
            direct_hit = False
            hit_reasons = []
            if leaf in mod_calls:
                sym_res += 3.0
                direct_hit = True
                hit_reasons.append(f"call:{leaf}")
            elif leaf in mod_attrs or leaf in mod_idents:
                sym_res += 2.2
                direct_hit = True
                hit_reasons.append(f"sym:{leaf}")

            term_overlap = ev.body_terms & rare_mod_terms
            if term_overlap:
                idf_sum = sum(math.log((n_carr + 1.5) / (df.get(t, 0) + 0.5)) for t in term_overlap)
                raw_lex = 0.35 * idf_sum / math.sqrt(max(1, len(ev.body_terms)))
                # Smooth non-saturating curve (prevents flat 2.40 ceiling on large cross-domain modulators)
                sym_res += 2.2 * (1.0 - math.exp(-raw_lex / 1.8))

            excitation = round(band_gain * sym_res, 3)
            slew = measure_event_slew(ev, src)
            # Slew energy weights branchiness by real function complexity so 3-line leaf helpers,
            # 4-line RAII destructors, throw-NotImplemented stubs, and print/dump helpers don't drown state machines.
            span_lines = max(1, ev.end_line - ev.start_line + 1)
            size_factor = 0.35 if (ev.raw_tokens < 30 or span_lines < 8) else 1.0
            ev_body_preview = _slice_event_body(ev, src) if ev.raw_tokens <= 90 else ""
            stub_factor = 0.15 if (ev_body_preview and _NOT_IMPL_STUB_RX.search(ev_body_preview)) else 1.0
            print_factor = 0.35 if _PRINT_DUMP_LEAF_RX.search(leaf) else 1.0
            slew_energy = round(
                slew["slew_rate"]
                * math.log1p(slew["transients"])
                * math.log1p(max(1, ev.raw_tokens))
                * size_factor
                * stub_factor
                * print_factor,
                3,
            )
            # Ch. 7 Ring-Mod Difference Sideband (f_carrier - f_modulator): high-slew carrier code unreferenced by modulator
            if ev.kind in _CODE_KINDS and not direct_hit:
                cand = {
                    "event_id": ev.event_id,
                    "band": ev.band,
                    "slew_rate": slew["slew_rate"],
                    "slew_energy": slew_energy,
                    "transients": slew["transients"],
                    "raw_tokens": ev.raw_tokens,
                    "excitation": excitation,
                    "sideband_kind": "strict_zero" if excitation == 0.0 else "low_excitation",
                }
                non_direct_code_rows.append(cand)
                if excitation < 0.45 and (slew["nyquist_exceeded"] or slew["transients"] >= 3):
                    ring_diff_strict.append(cand)
            scored.append(
                {
                    "event": ev,
                    "excitation": excitation,
                    "band_gain": round(band_gain, 3),
                    "slew": slew,
                    "slew_energy": slew_energy,
                    "reasons": hit_reasons,
                }
            )

    ring_diff_untested = list(ring_diff_strict)
    if len(ring_diff_untested) < 4 and len(non_direct_code_rows) >= 6:
        seen_rd = {r["event_id"] for r in ring_diff_untested}
        # Top up with cross-domain relative orthogonal sideband: high-energy carrier state machines
        # in the bottom 40% excitation so large modulators never leave the sideband starved
        excs = sorted(r["excitation"] for r in non_direct_code_rows)
        cutoff = excs[max(0, int(len(excs) * 0.40) - 1)]
        for r in non_direct_code_rows:
            if (
                r["event_id"] not in seen_rd
                and r["excitation"] <= cutoff
                and r["raw_tokens"] >= 35
                and (r["transients"] >= 4 or r["slew_rate"] >= 0.25)
            ):
                ring_diff_untested.append({**r, "sideband_kind": "relative_orthogonal"})
                seen_rd.add(r["event_id"])

    ring_diff_untested.sort(key=lambda r: (-r["slew_energy"], -r["transients"], -r["raw_tokens"]))
    scored.sort(key=lambda r: (-r["excitation"], -r["slew_energy"], r["event"].path, r["event"].start_line))

    # 4. Pack excited Carrier spans under strict budget_tokens
    active_bands = sorted([(b, v) for b, v in envelope.items() if v > 0.0], key=lambda x: -x[1])[:5]
    env_str = ", ".join(f"{b}={v:.2f}" for b, v in active_bands) if active_bands else "flat"
    mod_disp = (
        "task_envelope"
        if modulator_label == "task_envelope"
        else (f"{path_to_alias[modulator_label]} ({Path(modulator_label).suffix.lower() or 'text'})" if blind else modulator_label)
    )
    blind_hdr = " | blind=on" if blind else ""
    header = (
        f"# PRISM CHANNEL VOCODER | modulator={mod_disp} | carriers={len(carrier_sources)} "
        f"| envelope=[{env_str}]{blind_hdr}\n"
    )
    avail = max(80, budget_tokens - estimate_tokens(header) - 80)
    # Reserve headroom for excited stubs so one giant 300-line [full] function cannot starve the rest
    max_single_full_tok = max(320, int(avail * 0.48))
    full_budget_cap = max(320, int(avail * 0.78))

    blocks: list[str] = []
    block_meta: list[tuple[str, int, bool, int]] = []  # (tier, top_resonances_idx, is_non_sub_addr, hdr_lines)
    top_resonances: list[dict[str, Any]] = []
    full_leaf_counts: Counter[str] = Counter()
    used = 0
    included_full = 0
    included_stub = 0
    gated_count = gated_boilerplate
    truncated = False

    ev_alias_map: dict[str, str] = {}
    for ev in carrier_events:
        if ev.path in path_to_alias:
            ev_alias_map[ev.event_id] = f"{path_to_alias[ev.path]}:L{ev.start_line}-L{ev.end_line}"

    has_substantive_voc_cand = False
    for row in scored:
        ev = row["event"]
        exc = row["excitation"]
        src = carrier_sources.get(ev.path, "")
        leaf_nm = _leaf_name(ev)
        short_leaf = leaf_nm.split(".")[-1].split("::")[-1].lower()
        b_addr = ev_alias_map.get(ev.event_id, f"@F?:L{ev.start_line}-L{ev.end_line}")
        # Never let 1-line structs/macros/getters or >2 near-identical virtual overrides
        # monopolize [full] slots and crowd out distinct stateful functions.
        span_lines = max(1, ev.end_line - ev.start_line + 1)
        is_substantive = (
            ev.kind in _CODE_KINDS
            and ev.raw_tokens >= 24
            and span_lines >= 5
            and (row["slew"]["transients"] >= 1 or ev.raw_tokens >= 45)
        )
        under_override_cap = full_leaf_counts[short_leaf] < 2
        if effective_mode == "prose":
            promote_full = exc >= 1.25
        else:
            promote_full = is_substantive and under_override_cap and (exc >= 1.25 or (included_full < 2 and exc >= 0.75))
        if promote_full:
            raw_body = _slice_event_body(ev, src)
            body = alpha_normalize_source(raw_body, path=ev.path, defined_names=(leaf_nm,)).blind_source if blind else raw_body
            if any(_is_substantive_line(ln, blind=blind) for ln in _exact_block_lines(body)):
                has_substantive_voc_cand = True
            body_tok = estimate_tokens(body)
            if body_tok <= max_single_full_tok and (used + body_tok + 16 <= full_budget_cap or not blocks):
                hdr_v = (
                    f"## VOCODER [full · exc={exc:.2f}] {b_addr}"
                    if blind
                    else f"## VOCODER [full · exc={exc:.2f}] {ev.event_id} (L{ev.start_line}-L{ev.end_line})"
                )
                blk = f"{hdr_v}\n{body}"
                t = estimate_tokens(blk) + 2
                if used + t <= full_budget_cap or not blocks:
                    blocks.append(blk)
                    used += t
                    included_full += 1
                    full_leaf_counts[short_leaf] += 1
                    res_idx = -1
                    if len(top_resonances) < 12:
                        rec_r: dict[str, Any] = {
                            "event_id": ev.event_id,
                            "excitation": exc,
                            "tier": "full",
                            "lines": f"L{ev.start_line}-L{ev.end_line}",
                            "slew_energy": row["slew_energy"],
                        }
                        if blind:
                            rec_r["blind_addr"] = b_addr
                        res_idx = len(top_resonances)
                        top_resonances.append(rec_r)
                    block_meta.append(("full", res_idx, False, len(_exact_block_lines(hdr_v))))
                    continue
        if exc >= 0.30:
            if blind:
                bsig = alpha_normalize_signature(ev.signature, path=ev.path, symbol_name=leaf_nm)
                sig_is_sub = _is_substantive_line(bsig, blind=True)
                if sig_is_sub:
                    has_substantive_voc_cand = True
                blk = f"# VOCODER [stub · exc={exc:.2f}] {b_addr} :: {bsig}" if bsig else f"# VOCODER [addr · exc={exc:.2f}] {b_addr}"
                is_non_sub_stub = not sig_is_sub
            else:
                sig_is_sub = _is_substantive_line(ev.signature, blind=False)
                if sig_is_sub:
                    has_substantive_voc_cand = True
                blk = f"# VOCODER [stub · exc={exc:.2f}] {ev.event_id} (L{ev.start_line}-L{ev.end_line}) :: {ev.signature}"
                is_non_sub_stub = False
            t = estimate_tokens(blk) + 2
            if used + t <= avail or not blocks:
                blocks.append(blk)
                used += t
                included_stub += 1
                res_idx = -1
                if len(top_resonances) < 12:
                    rec_s: dict[str, Any] = {
                        "event_id": ev.event_id,
                        "excitation": exc,
                        "tier": "stub",
                        "lines": f"L{ev.start_line}-L{ev.end_line}",
                        "slew_energy": row["slew_energy"],
                    }
                    if blind:
                        rec_s["blind_addr"] = b_addr
                    res_idx = len(top_resonances)
                    top_resonances.append(rec_s)
                block_meta.append(("stub", res_idx, is_non_sub_stub, 0))
                continue
            truncated = True
        else:
            gated_count += 1

    # Append compact Ring-Mod difference sideband (untested high-slew paths or prose blind spots)
    ring_note = ""
    if ring_diff_untested:
        if blind:
            for r in ring_diff_untested:
                r["blind_addr"] = ev_alias_map.get(r["event_id"], r["event_id"])
        shown_n = min(6, len(ring_diff_untested))
        top_u = ", ".join(
            f"{(r['blind_addr'] if blind else r['event_id'])}(slew={r['slew_rate']:.2f})"
            for r in ring_diff_untested[:shown_n]
        )
        ring_note = f"\n# @ring_diff_untested (f_carrier - f_modulator, top {shown_n}/{len(ring_diff_untested)} high-slew): {top_u}"
    elif prose_audit and prose_audit["prompt_blind_spots"]:
        if blind:
            ring_note = (
                f"\n# @prompt_blind_spots (f_modulator - f_carrier, "
                f"{prose_audit['prompt_blind_spot_count']} unmentioned anchors)"
            )
        else:
            top_b = ", ".join(prose_audit["prompt_blind_spots"][:6])
            ring_note = (
                f"\n# @prompt_blind_spots (f_modulator - f_carrier, "
                f"{prose_audit['prompt_blind_spot_count']} unmentioned anchors): {top_b}"
            )

    # Compute exact line-index provenance for each emitted vocoder block inside final packet
    hdr_ln_cnt = len(split_source_lines(header)) + 1  # f"{header}\n{body_txt}" -> body starts at hdr_ln_cnt
    voc_spans: list[dict[str, Any]] = []
    b_cur = hdr_ln_cnt
    sub_blind_voc = blind and has_substantive_voc_cand
    for b_i, (blk_s, (tier_s, r_idx, is_non_sub_addr, v_hdr_h)) in enumerate(zip(blocks, block_meta)):
        if b_i > 0:
            b_cur += 1
        blk_lns = _exact_block_lines(blk_s)
        if tier_s == "stub":
            hdr_i = b_cur + len(blk_lns) - 1
            body_is: list[int] = []
        else:
            eff_h = min(len(blk_lns), max(1, v_hdr_h))
            hdr_i = b_cur + eff_h - 1
            body_is = [b_cur + j for j in range(eff_h, len(blk_lns)) if _is_substantive_line(blk_lns[j], blind=sub_blind_voc)]
        b_cur += len(blk_lns)
        voc_spans.append({
            "tier": tier_s,
            "res_idx": r_idx,
            "hdr_idx": hdr_i,
            "body_idxs": body_is,
            "is_addr_only": is_non_sub_addr and has_substantive_voc_cand,
        })

    body_txt = ("\n\n".join(blocks) if blocks else "(No carrier symbols excited by modulator.)") + ring_note
    valid_voc_initial = [
        sp
        for sp in voc_spans
        if (sp["tier"] == "full" and sp["body_idxs"])
        or (sp["tier"] == "stub" and (not sp.get("is_addr_only") or not has_substantive_voc_cand))
    ]
    voc_placeholder_only = bool(blocks and has_substantive_voc_cand and not valid_voc_initial)
    mode_note = f" | carrier={effective_mode}" if effective_mode == "prose" else ""

    def _settle_voc_packet(b_txt: str, n_full: int, n_stub: int) -> tuple[str, int]:
        pt_v = estimate_tokens(header + "\n" + b_txt) + 42
        pkt_v = ""
        for _ in range(5):
            r_v = round(raw_total / max(1, pt_v), 2) if raw_total else 1.0
            s_v = round(100.0 * (1.0 - pt_v / max(1, raw_total)), 1) if raw_total else 0.0
            ftr_v = (
                f"\n# PRISM VOCODER FOOTER | raw={raw_total:,} tok -> vocoded={pt_v:,} tok "
                f"({r_v:.2f}x, {s_v:.1f}% saved) | full={n_full}, stub={n_stub}, "
                f"gated={gated_count}, ring_diff_untested={len(ring_diff_untested)}{mode_note}"
            )
            pkt_v = f"{header}\n{b_txt}\n{ftr_v}\n"
            c_v = estimate_tokens(pkt_v)
            if c_v == pt_v:
                break
            pt_v = c_v
        return pkt_v, pt_v

    # Check whether the complete unclipped packet already fits budget_tokens before pre-clipping
    orig_voc_truncated = truncated
    orig_voc_spans = list(voc_spans)
    orig_voc_body = body_txt
    packet, pkt_tok = _settle_voc_packet(body_txt, included_full, included_stub)
    unclipped_voc_tok = pkt_tok
    min_req_voc = 0
    if _include_internal and (pkt_tok > budget_tokens or voc_placeholder_only):
        valid_voc_spans = [
            sp
            for sp in orig_voc_spans
            if (sp["tier"] == "full" and sp["body_idxs"])
            or (sp["tier"] == "stub" and (not sp.get("is_addr_only") or not has_substantive_voc_cand))
        ]
        if not valid_voc_spans:
            min_req_voc = unclipped_voc_tok
        else:
            sp0_v = valid_voc_spans[0]
            end_v_idx = sp0_v["hdr_idx"] if sp0_v["tier"] == "stub" else sp0_v["body_idxs"][0]
            need_v_lns = max(1, end_v_idx - hdr_ln_cnt + 1)
            orig_v_lns = split_source_lines(orig_voc_body)
            prefix_v = "\n".join(orig_v_lns[:need_v_lns])
            hdr_tok_v = estimate_tokens(header)
            t_clip_v = estimate_tokens(header + "\n" + prefix_v + "\n... [clipped to budget]\n")
            t_av_v = hdr_tok_v + 44 + max(1, math.ceil((len(prefix_v) + 28) / 4.0))
            t_int_v = min(hdr_tok_v + 44 + estimate_tokens(orig_voc_body), t_av_v)
            min_req_voc = max(t_clip_v, t_int_v) if orig_voc_truncated else min(unclipped_voc_tok, max(t_clip_v, t_int_v))
    if pkt_tok > budget_tokens:
        # Hard budget ceiling enforcement on final vocoder body (prevents first-block overrun on tight budgets)
        avail_voc_body = budget_tokens - estimate_tokens(header) - 44
        if avail_voc_body > 0 and estimate_tokens(body_txt) > avail_voc_body:
            max_c = max(32, avail_voc_body * 4 - 28)
            orig_lns_v = split_source_lines(body_txt)
            kept_lns: list[str] = []
            used_c = 0
            for ln in orig_lns_v:
                need = len(ln) + (1 if kept_lns else 0)
                if used_c + need > max_c:
                    break
                kept_lns.append(ln)
                used_c += need
            if kept_lns:
                kept_cnt = len(kept_lns)
                voc_mid_clipped = False
                if len(kept_lns) < len(orig_lns_v):
                    body_txt = "\n".join(kept_lns) + "\n... [clipped to budget]"
                    truncated = True
            else:
                part_v = body_txt[:max_c].rstrip()
                kept_cnt = 1 if part_v else 0
                voc_mid_clipped = bool(orig_lns_v and part_v != orig_lns_v[0].rstrip())
                body_txt = part_v + "\n... [clipped to budget]"
                truncated = True
            if blocks and (len(kept_lns) < len(orig_lns_v)):
                kept_pkt_lns = hdr_ln_cnt + kept_cnt
                surv_spans = [
                    sp
                    for sp in voc_spans
                    if sp["hdr_idx"] < kept_pkt_lns
                    and (
                        (
                            sp["tier"] == "stub"
                            and not sp.get("is_addr_only")
                            and not (voc_mid_clipped and sp["hdr_idx"] == kept_pkt_lns - 1)
                        )
                        or (
                            sp["tier"] == "full"
                            and any(
                                bi < kept_pkt_lns and not (voc_mid_clipped and bi == kept_pkt_lns - 1)
                                for bi in sp["body_idxs"]
                            )
                        )
                    )
                ]
                included_full = sum(1 for sp in surv_spans if sp["tier"] == "full")
                included_stub = sum(1 for sp in surv_spans if sp["tier"] == "stub")
                surv_res_idxs = {sp["res_idx"] for sp in surv_spans if sp["res_idx"] >= 0}
                top_resonances = [r for i, r in enumerate(top_resonances) if i in surv_res_idxs]
                voc_spans = [
                    {
                        **sp,
                        "res_idx": next((ni for ni, oi in enumerate(sorted(surv_res_idxs)) if oi == sp["res_idx"]), -1),
                        "body_idxs": [bi for bi in sp["body_idxs"] if bi < kept_pkt_lns],
                    }
                    for sp in surv_spans
                ]
                if not surv_spans:
                    voc_placeholder_only = True
            elif not blocks and (len(kept_lns) < len(orig_lns_v) or voc_mid_clipped):
                notice_intact = bool(
                    kept_lns and kept_lns[0] == "(No carrier symbols excited by modulator.)" and not voc_mid_clipped
                )
                if not notice_intact:
                    voc_placeholder_only = True
        elif avail_voc_body <= 0:
            body_txt = "(Budget too tight for body; increase budget_tokens.)"
            included_full = 0
            included_stub = 0
            top_resonances = []
            voc_spans = []
            voc_placeholder_only = True
            truncated = True
        packet, pkt_tok = _settle_voc_packet(body_txt, included_full, included_stub)

    ratio = round(raw_total / max(1, pkt_tok), 2) if raw_total else 1.0
    saved = round(100.0 * (1.0 - pkt_tok / max(1, raw_total)), 1) if raw_total else 0.0
    result: dict[str, Any] = {
        "modulator": modulator_label,
        "carriers": sorted(carrier_sources.keys()),
        "carrier_mode": effective_mode,
        "envelope": {b: v for b, v in active_bands},
        "raw_tokens": raw_total,
        "packet_tokens": pkt_tok,
        "compression_ratio": ratio,
        "savings_pct": saved,
        "excited_full": included_full,
        "excited_stub": included_stub,
        "gated_events": gated_count,
        "top_resonances": top_resonances,
        "ring_diff_total": len(ring_diff_untested),
        "ring_diff_untested": ring_diff_untested[:12],
        "truncated": truncated,
        "packet": packet,
    }
    if prose_audit is not None:
        result["prose_audit"] = prose_audit
    if blind:
        result["blind"] = True
        result["blind_file_map"] = blind_file_map
    if _include_internal:
        result["_voc_spans"] = voc_spans
        if voc_placeholder_only:
            result["_placeholder_only"] = True
        if min_req_voc > 0:
            result["_min_required_tokens"] = min_req_voc
    return result


# ---------------------------------------------------------------------------
# Ch. 11: Convolution Repo Impulse Response (IR) + Ch. 2-3 IIR Comb Notch
# ---------------------------------------------------------------------------


def build_repo_ir(
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[SkeletonEvent]],
    *,
    additive_duality: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Ch. 11 Convolution Repo Impulse Response: <=160-token architectural room fingerprint."""
    band_tok: Counter[str] = Counter()
    walls: list[dict[str, Any]] = []
    leaf_files: dict[str, set[str]] = defaultdict(set)
    has_tests = False
    has_impl = False

    for p, txt in sources_by_path.items():
        low_p = p.lower()
        if "test" in Path(low_p).name:
            has_tests = True
        else:
            has_impl = True
        evs = events_by_path.get(p, ())
        max_slew = 0.0
        hot_count = 0
        for ev in evs:
            band_tok[ev.band] += max(1, ev.raw_tokens)
            if ev.kind in _CODE_KINDS:
                leaf_files[_leaf_name(ev)].add(p)
                m = measure_event_slew(ev, txt)
                if m["slew_rate"] > max_slew:
                    max_slew = m["slew_rate"]
                if m["nyquist_exceeded"]:
                    hot_count += 1
        walls.append(
            {
                "path": p,
                "est_tokens": estimate_tokens(txt),
                "max_slew_rate": round(max_slew, 3),
                "nyquist_hotspots": hot_count,
            }
        )

    tot_b = sum(band_tok.values()) or 1
    room_modes = [
        {"band": b, "share_pct": round(100.0 * c / tot_b, 1)}
        for b, c in band_tok.most_common(3)
    ]
    walls.sort(key=lambda w: (-w["nyquist_hotspots"], -w["max_slew_rate"], -w["est_tokens"]))
    top_walls = walls[:3]

    cavities: list[str] = []
    if additive_duality and isinstance(additive_duality.get("open_gaps"), list):
        cavities = [str(g.get("band")) for g in additive_duality["open_gaps"][:4] if g.get("band")]
    else:
        for b in ("TESTS", "CONTRACT", "TYPES", "BUILD"):
            if band_tok.get(b, 0) == 0:
                cavities.append(b)

    shared_sym_ratio = (
        sum(1 for fs in leaf_files.values() if len(fs) >= 2) / max(1, len(leaf_files))
        if len(sources_by_path) >= 2
        else 0.0
    )
    # Ch. 11 pp. 254-255 (Eq. 11.1-11.2) Norris-Eyring acoustic absorption alpha & RT60 (hops to -60 dB):
    # Higher coupling (shared_sym_ratio + hotspots) => lower absorption alpha => longer RT60 reverberation!
    total_hot = sum(w["nyquist_hotspots"] for w in walls)
    total_ev_count = sum(len(events_by_path.get(p, ())) for p in sources_by_path) or 1
    coupling = min(0.85, 0.55 * shared_sym_ratio + 0.35 * min(1.0, total_hot / max(4.0, total_ev_count * 0.25)))
    absorption_alpha = round(max(0.15, min(0.95, 1.0 - coupling)), 3)
    # Norris-Eyring: (1 - alpha)^n = 10^-6 => n_60 = -6 / log10(1 - alpha) (in abstract reflection hops, capped at 12.0)
    rt60_hops = round(min(12.0, -6.0 / math.log10(max(1e-4, 1.0 - absorption_alpha))), 2)

    if len(sources_by_path) >= 8:
        rec_fx = "granular"
    elif has_tests and has_impl and len(sources_by_path) >= 2:
        rec_fx = "vocoder"
    elif len(sources_by_path) >= 4 and shared_sym_ratio >= 0.12:
        rec_fx = "ambisonic"
    elif shared_sym_ratio >= 0.20:
        rec_fx = "mid_side"
    else:
        rec_fx = "skeleton+anti_alias"

    modes_s = ", ".join(f"{m['band']}({m['share_pct']:.0f}%)" for m in room_modes) or "none"
    walls_s = ", ".join(
        f"{Path(w['path']).name}[{w['est_tokens']}t,slew={w['max_slew_rate']:.2f},hot={w['nyquist_hotspots']}]"
        for w in top_walls
    ) or "none"
    cav_s = ", ".join(cavities) if cavities else "none"
    ir_prompt = (
        f"@repo_ir[files={len(sources_by_path)}, alpha={absorption_alpha:.2f}, rt60={rt60_hops:.1f}h, fx={rec_fx}]\n"
        f"  modes: {modes_s}\n"
        f"  walls(anti_alias): {walls_s}\n"
        f"  cavities: {cav_s}"
    )
    return {
        "files": len(sources_by_path),
        "room_modes": room_modes,
        "hard_walls": top_walls,
        "cavities": cavities,
        "shared_symbol_ratio": round(shared_sym_ratio, 3),
        "absorption_alpha": absorption_alpha,
        "rt60_hops": rt60_hops,
        "recommended_fx": rec_fx,
        "ir_tokens": estimate_tokens(ir_prompt),
        "ir_prompt": ir_prompt,
    }


def comb_notch_note(
    note: str,
    prior_seen_lines: set[str],
    *,
    min_line_chars: int = 24,
) -> tuple[str, int]:
    """Ch. 2-3 IIR Comb Filter (`1 - z^-D`): cancel repeated boilerplate lines across session turns."""
    if not note or not note.strip():
        return note, 0
    out_lines: list[str] = []
    cancelled = 0
    for ln in note.splitlines():
        norm = " ".join(ln.strip().split())
        if len(norm) >= min_line_chars and norm in prior_seen_lines:
            cancelled += 1
            continue
        if len(norm) >= min_line_chars:
            prior_seen_lines.add(norm)
        out_lines.append(ln)
    if cancelled:
        out_lines.append(f"@comb_notch[cancelled={cancelled} repeated line(s) from prior turns]")
    return "\n".join(out_lines), cancelled


# ---------------------------------------------------------------------------
# Ch. 9 (pp. 220-221, Eq. 9.13-9.16, Fig. 9.5): First-Order Ambisonics B-Format (W, X, Y, Z)
# ---------------------------------------------------------------------------

_ELEVATION_UP_RX = re.compile(
    r"\b(?:contract|schema|type|types|invariant|guard|test|tests|spec|rule|rules|assert|verify|oracle|interface|protocol|api)\b",
    re.IGNORECASE,
)
_ELEVATION_DOWN_RX = re.compile(
    r"\b(?:ffi|ctypes|cdll|native|wasm|cpp|c\+\+|abi|sql|db|storage|loader|memory|malloc|unsafe|slew|binary|asm|register)\b",
    re.IGNORECASE,
)
_LATERAL_DIFF_RX = re.compile(
    r"\b(?:diff|compare|comparison|drift|diverge|divergence|parity|vs|versus|across|migrate|migration|port|normalize|sibling|siblings)\b",
    re.IGNORECASE,
)
_BAND_ELEVATION: dict[str, float] = {
    "CONTRACT": 1.0,
    "TYPES": 0.95,
    "PROCESS": 0.90,
    "TESTS": 0.65,
    "LEDGER": 0.60,
    "BUSINESS": 0.0,
    "MODEL": 0.05,
    "MODELS": 0.05,
    "ROUTING": 0.10,
    "UI": 0.15,
    "CORE": 0.0,
    "DATA": -0.55,
    "STORAGE": -0.65,
    "DOCS": -0.45,
    "BUILD": -0.75,
    "FFI": -1.0,
    "NATIVE": -1.0,
    "BOILERPLATE": -0.85,
    "IMPORTS": -0.90,
}


def _event_elevation_z(ev: SkeletonEvent, body: str) -> float:
    """Map an event to vertical abstraction elevation z = sin(theta) in [-1.0, +1.0]."""
    if ev.kind in ("imports",):
        return -0.90
    if ev.kind == "doc":
        return -0.45
    base_z = _BAND_ELEVATION.get(ev.band, 0.0)
    low_p = ev.path.replace("\\", "/").lower()
    base_name = Path(low_p).name
    is_test_file = (
        base_name.startswith("test_")
        or base_name.endswith(("_test.py", "_test.ts", "_test.js", ".test.ts", ".test.js", "_test.cpp"))
        or "/tests/" in f"/{low_p}"
    )
    if is_test_file:
        return max(base_z, 0.65)
    if base_name.startswith("_native") or low_p.endswith((".c", ".cc", ".cpp", ".h", ".hpp")):
        return min(base_z, -0.85)
    if _MUTATION_RX.search(body):
        return min(base_z, -0.75)
    return base_z


def _infer_bformat_steering(task: str) -> tuple[float, float, str]:
    """Derive Ambisonic virtual-microphone steering (azimuth_deg psi, elevation_deg theta, label)."""
    up_hits = len(_ELEVATION_UP_RX.findall(task))
    down_hits = len(_ELEVATION_DOWN_RX.findall(task))
    lat_hits = len(_LATERAL_DIFF_RX.findall(task))

    if up_hits > down_hits and up_hits > 0:
        elev_deg = 45.0
        z_tag = "+Z(contracts/tests)"
    elif down_hits > up_hits and down_hits > 0:
        elev_deg = -45.0
        z_tag = "-Z(ffi/native)"
    else:
        elev_deg = 0.0
        z_tag = "0Z(domain)"

    if lat_hits > 0:
        azim_deg = 60.0
        xy_tag = "Y(lateral-diff)"
    else:
        azim_deg = 0.0
        xy_tag = "+X(front-focus)"

    return azim_deg, elev_deg, f"{xy_tag}+{z_tag}"


def _solve_3x3(
    c0: tuple[float, float, float],
    c1: tuple[float, float, float],
    c2: tuple[float, float, float],
    p: tuple[float, float, float],
) -> tuple[float, float, float] | None:
    """Exact pure-stdlib 3x3 linear solve L * g = p via Cramer's rule (Ch. 9 Eq. 9.11)."""
    def _det(a: tuple[float, float, float], b: tuple[float, float, float], c: tuple[float, float, float]) -> float:
        return (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            - b[0] * (a[1] * c[2] - a[2] * c[1])
            + c[0] * (a[1] * b[2] - a[2] * b[1])
        )

    d = _det(c0, c1, c2)
    if abs(d) < 1e-6:
        return None
    return (_det(p, c1, c2) / d, _det(c0, p, c2) / d, _det(c0, c1, p) / d)


def solve_vbap_3d(
    speaker_vectors: Mapping[str, tuple[float, float, float]],
    target_vec: tuple[float, float, float],
) -> list[dict[str, Any]]:
    """Ch. 9 (pp. 216-219, Eq. 9.8-9.12) Vector Base Amplitude Panning (3D VBAP).

    Solves `g = L^-1 * p` (Eq. 9.11) over unit file vectors `l_n, l_m, l_k` and normalizes
    to constant power `sqrt(g_n^2 + g_m^2 + g_k^2) = 1` (Eq. 9.12, eliminating the linear
    cross-fade 'hole in the middle'). Falls back cleanly to Eq. 9.8 2D constant-power
    panning for 2 files or degenerate collinear layouts.
    """
    names = list(speaker_vectors.keys())
    if not names:
        return []
    if len(names) == 1:
        return [{"file": names[0], "gain": 1.0, "power_pct": 100.0, "fallback": False}]

    px, py, pz = target_vec
    if not (math.isfinite(px) and math.isfinite(py) and math.isfinite(pz)):
        px, py, pz = 1.0, 0.0, 0.0
    p_norm = math.sqrt(px * px + py * py + pz * pz)
    degenerate_target = p_norm < 1e-9
    p = (1.0, 0.0, 0.0) if degenerate_target else (px / p_norm, py / p_norm, pz / p_norm)

    # Normalize each speaker vector to unit length on the sphere
    unit_vecs: dict[str, tuple[float, float, float]] = {}
    for idx, nm in enumerate(names):
        vx, vy, vz = speaker_vectors[nm]
        if not (math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz)):
            vn = 0.0
        else:
            vn = math.sqrt(vx * vx + vy * vy + vz * vz)
        if vn < 1e-6:
            ang = 2.0 * math.pi * idx / len(names)
            unit_vecs[nm] = (math.cos(ang), math.sin(ang), 0.0)
        else:
            unit_vecs[nm] = (vx / vn, vy / vn, vz / vn)

    if len(names) >= 3 and not degenerate_target:
        # Rank top 8 speakers closest to p so triplet search stays strictly bounded O(1)
        ranked = sorted(
            names,
            key=lambda nm: -(unit_vecs[nm][0] * p[0] + unit_vecs[nm][1] * p[1] + unit_vecs[nm][2] * p[2]),
        )[:8]
        best_triplet: tuple[float, tuple[str, str, str], tuple[float, float, float]] | None = None
        for i in range(len(ranked)):
            for j in range(i + 1, len(ranked)):
                for k in range(j + 1, len(ranked)):
                    n0, n1, n2 = ranked[i], ranked[j], ranked[k]
                    sol = _solve_3x3(unit_vecs[n0], unit_vecs[n1], unit_vecs[n2], p)
                    if sol is None:
                        continue
                    g0, g1, g2 = sol
                    if g0 >= -1e-4 and g1 >= -1e-4 and g2 >= -1e-4:
                        g0, g1, g2 = max(0.0, g0), max(0.0, g1), max(0.0, g2)
                        gn = math.sqrt(g0 * g0 + g1 * g1 + g2 * g2)
                        if gn < 1e-6:
                            continue
                        ng = (g0 / gn, g1 / gn, g2 / gn)
                        # Prefer tightest enclosing cone (highest weighted cosine similarity to p)
                        align = sum(
                            ng[m] * (unit_vecs[nm][0] * p[0] + unit_vecs[nm][1] * p[1] + unit_vecs[nm][2] * p[2])
                            for m, nm in enumerate((n0, n1, n2))
                        )
                        if best_triplet is None or align > best_triplet[0]:
                            best_triplet = (align, (n0, n1, n2), ng)
        if best_triplet is not None:
            _, trip_names, trip_g = best_triplet
            rows = [
                {"file": nm, "gain": round(g, 4), "power_pct": round(100.0 * g * g, 1), "fallback": False}
                for nm, g in zip(trip_names, trip_g)
            ]
            rows.sort(key=lambda r: (-r["gain"], r["file"]))
            return rows

    # Constant-power cosine-similarity fallback (sum g^2 == 1, explicitly flagged fallback=True)
    scored = sorted(
        names,
        key=lambda nm: -(unit_vecs[nm][0] * p[0] + unit_vecs[nm][1] * p[1] + unit_vecs[nm][2] * p[2]),
    )[: min(3, len(names))]
    raw_g = [
        max(0.05, 0.5 + 0.5 * (unit_vecs[nm][0] * p[0] + unit_vecs[nm][1] * p[1] + unit_vecs[nm][2] * p[2]))
        for nm in scored
    ]
    gn = math.sqrt(sum(g * g for g in raw_g)) or 1.0
    rows = [
        {"file": nm, "gain": round(g / gn, 4), "power_pct": round(100.0 * (g / gn) ** 2, 1), "fallback": True}
        for nm, g in zip(scored, raw_g)
    ]
    rows.sort(key=lambda r: (-r["gain"], r["file"]))
    return rows


def ambisonic_bformat_encode(
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[SkeletonEvent]],
    *,
    task: str = "",
    budget_tokens: int = 2_000,
    steer_azimuth_deg: float | None = None,
    steer_elevation_deg: float | None = None,
    blind: bool = False,
    _include_internal: bool = False,
) -> dict[str, Any]:
    """Ch. 9 (pp. 220-221, Eq. 9.13-9.16) First-Order 3D Ambisonics B-Format (W, X, Y, Z).

    Generalizes 2-channel Mid/Side to arbitrary N-file swarms by encoding the codebase into
    a rotation-invariant omnidirectional core (W) + 3 directional dipoles (X front focus,
    Y lateral cross-file divergence, Z vertical abstraction layer) and decoding through a
    steered virtual cardioid microphone M(psi, theta) under `budget_tokens`.
    """
    paths = list(sources_by_path.keys())
    if not paths:
        raise ValueError("mode='ambisonic' requires at least 1 path.")
    raw_total = sum(estimate_tokens(t) for t in sources_by_path.values())

    path_to_alias, blind_file_map = _blind_path_aliases(paths) if blind else ({p: p for p in paths}, {})
    if blind:
        from prism.blind_prime import alpha_normalize_signature, alpha_normalize_source

    auto_az, auto_el, steer_label = _infer_bformat_steering(task)
    az_deg = auto_az if steer_azimuth_deg is None else max(-180.0, min(180.0, float(steer_azimuth_deg)))
    el_deg = auto_el if steer_elevation_deg is None else max(-90.0, min(90.0, float(steer_elevation_deg)))
    psi = math.radians(az_deg)
    theta = math.radians(el_deg)

    # Unit steering vector u = (cos(theta)cos(psi), cos(theta)sin(psi), sin(theta))
    ux = math.cos(theta) * math.cos(psi)
    uy = math.cos(theta) * math.sin(psi)
    uz = math.sin(theta)

    # 1. Shared Imports & Event Grouping for W (Omnidirectional) vs Y (Lateral Divergence)
    import_counts: Counter[str] = Counter()
    for p in paths:
        seen_p: set[str] = set()
        for ln in sources_by_path[p].splitlines():
            if _IMPORT_LINE_RX.match(ln):
                norm = " ".join(ln.strip().split())
                if norm not in seen_p:
                    seen_p.add(norm)
                    import_counts[norm] += 1
    shared_imports = sorted(ln for ln, c in import_counts.items() if c >= 2)

    by_hash: dict[str, list[tuple[str, SkeletonEvent, str]]] = defaultdict(list)
    by_leaf: dict[str, list[tuple[str, SkeletonEvent, str]]] = defaultdict(list)
    all_recs: list[tuple[int, str, SkeletonEvent, str, str]] = []
    for f_idx, p in enumerate(paths):
        src = sources_by_path[p]
        for ev in events_by_path.get(p, ()):
            if ev.kind == "imports":
                continue
            raw_b = _slice_event_body(ev, src)
            body = alpha_normalize_source(raw_b, path=p, defined_names=(_leaf_name(ev),)).blind_source if blind else raw_b
            h = _norm_body_hash(body, path=p)
            if h is not None:
                by_hash[h].append((p, ev, body))
            if not blind:
                by_leaf[_leaf_name(ev)].append((p, ev, body))
            all_recs.append((f_idx, p, ev, body, h or ""))

    all_evs = [r[2] for r in all_recs]
    rel_list = score_task_relevance(all_evs, task, include_path_terms=not blind) if (task.strip() and all_evs) else [0.0] * len(all_evs)
    peak_rel = max(rel_list, default=1.0) or 1.0

    # Identify identical multi-file hashes (pure W) and divergent shared code contracts (W signature + Y diffs)
    identical_hashes = {h for h, grp in by_hash.items() if len({p for p, _, _ in grp}) >= 2}
    divergent_leaves = {
        leaf
        for leaf, grp in by_leaf.items()
        if leaf != "__doc__"
        and any(ev.kind in _CODE_KINDS for _, ev, _ in grp)
        and len({p for p, _, _ in grp}) >= 2
        and len({_norm_body_hash(b, path=p_i) for p_i, _, b in grp}) >= 2
    }

    # 2. Project every event onto the 3D B-Format Sphere (Eq. 9.14-9.16) & accumulate (W, X, Y, Z)
    inv_sqrt2 = 1.0 / math.sqrt(2.0)
    w_sum = 0.0
    x_sum = 0.0
    y_sum = 0.0
    z_sum = 0.0
    n_files = max(1, len(paths))
    scored_events: list[dict[str, Any]] = []
    per_file_ring: list[dict[str, Any]] = []
    file_energy: dict[str, list[float]] = {p: [0.0, 0.0, 0.0, 0.0] for p in paths}

    for idx, (f_idx, p, ev, body, h) in enumerate(all_recs):
        mass = math.log2(2.0 + max(1, ev.raw_tokens))
        norm_rel = rel_list[idx] / peak_rel if peak_rel > 0.0 else 0.0
        slew = measure_event_slew(ev, sources_by_path[p]) if ev.kind in _CODE_KINDS else {"slew_rate": 0.0, "nyquist_exceeded": False}
        slew_boost = 0.35 if slew["nyquist_exceeded"] else 0.0

        z_val = _event_elevation_z(ev, body)
        horiz = math.sqrt(max(0.0, 1.0 - z_val * z_val))
        is_identical = h in identical_hashes
        is_divergent = _leaf_name(ev) in divergent_leaves

        # Speaker-ring angle phi_n = 2*pi*n/N (Ch. 9 Eq. 9.15-9.16) modulated by task focus & divergence
        ring_sign = 1.0 if (f_idx % 2 == 0) else -1.0
        x_raw = min(1.0, norm_rel + slew_boost) if not is_identical else 0.15 * norm_rel
        y_raw = (0.95 if is_divergent else (0.0 if is_identical else 0.45)) * ring_sign
        xy_norm = math.hypot(x_raw, y_raw) or 1.0
        x_val = horiz * (x_raw / xy_norm)
        y_val = horiz * (y_raw / xy_norm)

        w_sum += inv_sqrt2 * mass
        x_sum += mass * x_val
        y_sum += mass * y_val
        z_sum += mass * z_val

        fe = file_energy[p]
        fe[0] += inv_sqrt2 * mass
        fe[1] += mass * x_val
        fe[2] += mass * abs(y_val)
        fe[3] += mass * z_val

        # Virtual cardioid decode gain: M(psi, theta) = 0.35 * W + 0.65 * (u . v)
        # Note: Y uses |y_val| * sin(psi) so lateral steering elevates both left & right divergent siblings!
        cardioid = 0.35 * inv_sqrt2 + 0.65 * (x_val * ux + abs(y_val) * abs(uy) + z_val * uz)
        # Ch. 8 p. 211 Transient Phase Lock: high-slew hotspots retain cardioid priority
        decode_gain = cardioid + (0.28 if slew["nyquist_exceeded"] else 0.0) + 0.40 * norm_rel

        scored_events.append(
            {
                "path": p,
                "ev": ev,
                "body": body,
                "hash": h,
                "rel": norm_rel,
                "slew": slew,
                "x": x_val,
                "y": y_val,
                "z": z_val,
                "is_identical": is_identical,
                "is_divergent": is_divergent,
                "decode_gain": round(decode_gain, 4),
            }
        )

    for f_idx, p in enumerate(paths):
        fe = file_energy[p]
        phi_deg = round((360.0 * f_idx) / n_files, 1)
        per_file_ring.append(
            {
                "file": p,
                "ring_azimuth_deg": phi_deg,
                "W": round(fe[0], 2),
                "X": round(fe[1], 2),
                "Y": round(fe[2], 2),
                "Z": round(fe[3], 2),
            }
        )

    # Ch. 9 Eq. 9.9-9.12 3D VBAP: solve constant-power active triplet g = L^-1 * p (sum g^2 = 1)
    # Give each file a distinct speaker azimuth perturbation so parallel files span a clean 3D cone
    vbap_speakers: dict[str, tuple[float, float, float]] = {}
    for f_idx, p in enumerate(paths):
        fe = file_energy[p]
        ang = 2.0 * math.pi * f_idx / n_files
        vbap_speakers[p] = (
            fe[1] + 0.15 * math.cos(ang),
            fe[2] * (1.0 if f_idx % 2 == 0 else -1.0) + 0.15 * math.sin(ang),
            fe[3],
        )
    vbap_triplet = solve_vbap_3d(vbap_speakers, (ux, uy, uz))
    vbap_gain_by_file = {r["file"]: float(r["gain"]) for r in vbap_triplet}
    if vbap_gain_by_file:
        for rec in scored_events:
            rec["decode_gain"] = round(rec["decode_gain"] + 0.25 * vbap_gain_by_file.get(rec["path"], 0.0), 4)

    intensity = math.sqrt(x_sum * x_sum + y_sum * y_sum + z_sum * z_sum)
    diffuseness = round(max(0.0, min(1.0, 1.0 - intensity / (math.sqrt(2.0) * w_sum + 1e-6))), 3)

    # 3. Decode the 4 B-Format Channels (W, X, Y, Z) under strict budget_tokens
    ir_meta = build_repo_ir(sources_by_path, events_by_path)
    vbap_s = ", ".join(
        f"{(path_to_alias[r['file']] if blind else Path(r['file']).name)}:{r['power_pct']:.0f}%"
        for r in vbap_triplet
    )
    blind_hdr = " | blind=on" if blind else ""
    header = (
        f"# PRISM AMBISONIC B-FORMAT + 3D VBAP (Ch. 9 Eq. 9.9-9.16) | files={len(paths)} "
        f"| steer=({az_deg:+.0f}deg,{el_deg:+.0f}deg:{steer_label}) | diffuseness={diffuseness:.2f}{blind_hdr}\n"
        f"# B-FIELD: W={w_sum:.1f} X={x_sum:+.1f} Y={y_sum:+.1f} Z={z_sum:+.1f} "
        f"| VBAP=[{vbap_s}] | alpha={ir_meta['absorption_alpha']:.2f} rt60={ir_meta['rt60_hops']:.1f}h\n"
    )
    avail = max(120, budget_tokens - estimate_tokens(header) - 56)

    # Allocate channel shares dynamically from steering vector (psi, theta)
    w_share = 0.25 if len(paths) >= 2 else 0.10
    if abs(az_deg) >= 35.0:
        x_share, y_share, z_share = 0.22, 0.38, 0.15
    elif abs(el_deg) >= 25.0:
        x_share, y_share, z_share = 0.25, 0.18, 0.32
    else:
        x_share, y_share, z_share = 0.40, 0.20, 0.15

    w_cap = max(48, int(avail * w_share))
    x_cap = max(64, int(avail * x_share))
    y_cap = max(48, int(avail * y_share))
    z_cap = max(48, int(avail * z_share))

    emitted_ids: set[str] = set()
    truncated = False

    # --- Channel W: Omnidirectional Shared Core (Imports, Identical Blocks, Shared Contract Formants) ---
    w_blocks: list[tuple[int, str, frozenset[int]]] = []  # (hdr_line_count, rendered_block, skip_rel_lines)
    w_used = 0
    if shared_imports:
        if blind:
            imp_blk = f"## W · Shared Imports ({len(shared_imports)})"
        else:
            imp_blk = "## W · Shared Imports (" + str(len(shared_imports)) + ")\n" + "\n".join(shared_imports[:12])
            if len(shared_imports) > 12:
                imp_blk += f"\n# (+{len(shared_imports) - 12} more)"
        t = estimate_tokens(imp_blk)
        if w_used + t <= w_cap or not w_blocks:
            w_blocks.append((1, imp_blk, frozenset()))
            w_used += t

    ident_count = 0
    for h in sorted(identical_hashes, key=lambda hh: -len(by_hash[hh])):
        grp = by_hash[h]
        p0, ev0, body0 = grp[0]
        hosts = ", ".join(sorted({path_to_alias[p] for p, _, _ in grp}))
        if blind:
            sig0 = alpha_normalize_signature(ev0.signature, path=p0, symbol_name=_leaf_name(ev0))
            hdr_w = f"### W · Identical (shared by: {hosts})"
            blk = f"{hdr_w}\n{sig0}"
            if estimate_tokens(body0) <= 80 and w_used + estimate_tokens(body0) + 12 <= w_cap:
                blk = f"{hdr_w}\n{body0}"
        else:
            hdr_w = f"### W · Identical `{_leaf_name(ev0)}` (shared by: {hosts})"
            blk = f"{hdr_w}\n{ev0.signature}"
            if ev0.raw_tokens <= 80 and w_used + estimate_tokens(body0) + 12 <= w_cap:
                blk = f"{hdr_w}\n{body0}"
        t = estimate_tokens(blk)
        if w_used + t > w_cap and w_blocks:
            truncated = True
            break
        w_blocks.append((len(_exact_block_lines(hdr_w)), blk, frozenset()))
        w_used += t
        ident_count += 1
        for _, ev_m, _ in grp:
            emitted_ids.add(ev_m.event_id)

    div_formant_lines: list[str] = []
    for leaf in sorted(divergent_leaves):
        grp = by_leaf[leaf]
        p0, ev0, _ = grp[0]
        hosts = ", ".join(sorted({Path(p).name for p, _, _ in grp}))
        sig_first = (ev0.signature.splitlines() or [""])[0][:100]
        div_formant_lines.append(f"- `{leaf}` ({hosts}): {sig_first}")
    if div_formant_lines:
        f_items = div_formant_lines[:10]
        f_skip: set[int] = set()
        f_rel = 1
        for f_ent in f_items:
            f_ent_lns = _exact_block_lines(f_ent)
            for k_f in range(max(0, len(f_ent_lns) - 1)):
                f_skip.add(f_rel + k_f)
            f_rel += len(f_ent_lns)
        f_blk = "## W · Shared Contract Formants (" + str(len(div_formant_lines)) + ")\n" + "\n".join(f_items)
        t = estimate_tokens(f_blk)
        if w_used + t <= w_cap + 40 or not w_blocks:
            w_blocks.append((1, f_blk, frozenset(f_skip)))
            w_used += t

    # --- Channel X: Front Focus Lobe (Steered Direct Signal + Transient Phase-Locked Hotspots) ---
    x_blocks: list[tuple[int, str, frozenset[int]]] = []
    x_used = 0
    amb_rejected_cands: list[tuple[int, int, float, str]] = []  # (ch_order, min_t, ch_share, sample_section)
    x_cands = [
        r for r in scored_events
        if r["ev"].event_id not in emitted_ids and r["ev"].kind in _CODE_KINDS
    ]
    x_cands.sort(key=lambda r: (-r["decode_gain"], -r["rel"], -r["slew"]["slew_rate"], r["ev"].event_id))
    for r in x_cands:
        ev = r["ev"]
        slew_tag = f" slew={r['slew']['slew_rate']:.2f}!" if r["slew"]["nyquist_exceeded"] else ""
        # Full body when compact and fits X lobe; else crisp signature stub
        if blind:
            al = path_to_alias[r["path"]]
            bsig = alpha_normalize_signature(ev.signature, path=r["path"], symbol_name=_leaf_name(ev))
            hdr_xf = f"### X · {al}:L{ev.start_line}-L{ev.end_line} (g={r['decode_gain']:.2f}{slew_tag})"
            hdr_xs = f"### X · {al}:L{ev.start_line}-L{ev.end_line} (g={r['decode_gain']:.2f}{slew_tag}) [stub]"
            full_blk = f"{hdr_xf}\n{r['body']}"
            stub_blk = f"{hdr_xs}\n{bsig}"
        else:
            hdr_xf = f"### X · {ev.event_id} (L{ev.start_line}-L{ev.end_line}, g={r['decode_gain']:.2f}{slew_tag})"
            hdr_xs = f"### X · {ev.event_id} (L{ev.start_line}-L{ev.end_line}, g={r['decode_gain']:.2f}{slew_tag}) [stub]"
            full_blk = f"{hdr_xf}\n{r['body']}"
            stub_blk = f"{hdr_xs}\n{ev.signature}"
        t_full = estimate_tokens(full_blk)
        t_stub = estimate_tokens(stub_blk)
        if estimate_tokens(r["body"]) <= 280 and x_used + t_full <= x_cap:
            x_blocks.append((len(_exact_block_lines(hdr_xf)), full_blk, frozenset()))
            x_used += t_full
            emitted_ids.add(ev.event_id)
        elif x_used + t_stub <= x_cap:
            x_blocks.append((len(_exact_block_lines(hdr_xs)), stub_blk, frozenset()))
            x_used += t_stub
            emitted_ids.add(ev.event_id)
        elif x_blocks:
            truncated = True
            break
        else:
            amb_rejected_cands.append((1, t_stub, x_share, "## X · Front Focus Lobe (Direct Steered Signal)\n" + stub_blk))

    # --- Channel Y: Lateral Divergence Lobe (Cross-File Diffs & Siblings) ---
    y_blocks: list[tuple[int, str, frozenset[int]]] = []
    y_used = 0
    div_diffs_emitted = 0
    for leaf in sorted(divergent_leaves, key=lambda lf: -max(r["decode_gain"] for r in scored_events if _leaf_name(r["ev"]) == lf)):
        grp = by_leaf[leaf]
        p0, ev0, body0 = grp[0]
        diff_parts: list[str] = []
        y_skip: set[int] = set()
        y_rel = 1  # line 0 is `### Y · Divergent ...`
        for p_k, ev_k, body_k in grp[1:]:
            ud = list(
                difflib.unified_diff(
                    body0.splitlines(),
                    body_k.splitlines(),
                    fromfile=Path(p0).name,
                    tofile=Path(p_k).name,
                    n=1,
                    lineterm="",
                )
            )
            if ud:
                ud_c = ud[:24]
                dh_y = sum(len(_exact_block_lines(ud_c[k_y])) for k_y in range(min(2, len(ud_c))))
                for k_y in range(dh_y):
                    y_skip.add(y_rel + k_y)
                dp_s = "\n".join(ud_c)
                y_rel += len(_exact_block_lines(dp_s))
                diff_parts.append(dp_s)
        if not diff_parts:
            continue
        blk = f"### Y · Divergent `{leaf}`\n" + "\n".join(diff_parts)
        rem_y = max(32, y_cap - y_used)
        if estimate_tokens(blk) > rem_y:
            if y_blocks:
                truncated = True
                break
            max_chars = max(96, rem_y * 4 - 24)
            blk = blk[:max_chars].rstrip() + "\n... [diff clipped to Y budget]"
            truncated = True
        t = estimate_tokens(blk)
        y_blocks.append((1, blk, frozenset(y_skip)))
        y_used += t
        div_diffs_emitted += 1

    # Add top unique per-file sibling signatures to Y if headroom remains
    y_cands = [
        r for r in scored_events
        if r["ev"].event_id not in emitted_ids and r["ev"].kind in _CODE_KINDS and not r["is_identical"]
    ]
    y_cands.sort(key=lambda r: (-abs(r["y"]), -r["decode_gain"], r["ev"].event_id))
    non_sub_amb_singles: set[tuple[str, int]] = set()
    for r in y_cands:
        ev = r["ev"]
        is_non_sub_y = False
        if blind:
            al = path_to_alias[r["path"]]
            bsig = alpha_normalize_signature(ev.signature, path=r["path"], symbol_name=_leaf_name(ev))
            is_non_sub_y = not _is_substantive_line(bsig, blind=True)
            blk = f"- `Y` {al}:L{ev.start_line}-L{ev.end_line} (y={r['y']:+.2f}): {bsig[:110]}"
        else:
            blk = f"- `Y` {ev.event_id} (L{ev.start_line}-L{ev.end_line}, y={r['y']:+.2f}): {(ev.signature.splitlines() or [''])[0][:110]}"
        t = estimate_tokens(blk)
        if y_used + t > y_cap:
            if not y_blocks:
                amb_rejected_cands.append((2, t, y_share, "## Y · Lateral Divergence Lobe (Cross-File Diffs & Siblings)\n" + blk))
            truncated = True
            break
        if is_non_sub_y:
            non_sub_amb_singles.add(("Y", len(y_blocks)))
        y_blocks.append((0, blk, frozenset()))
        y_used += t
        emitted_ids.add(ev.event_id)

    # --- Channel Z: Vertical Abstraction Lobe (+Z Contracts/Tests or -Z FFI/Native Boundaries) ---
    z_blocks: list[tuple[int, str, frozenset[int]]] = []
    z_used = 0
    z_dir = 1.0 if el_deg >= 0.0 else -1.0
    z_cands = [
        r for r in scored_events
        if r["ev"].event_id not in emitted_ids and abs(r["z"]) >= 0.45 and r["ev"].kind in _CODE_KINDS
    ]
    # Prefer elevation-aligned boundaries (or highest |z| extremes when horizontal)
    z_cands.sort(
        key=lambda r: (
            -(r["z"] * z_dir) if abs(el_deg) >= 15.0 else -abs(r["z"]),
            -r["decode_gain"],
            r["ev"].event_id,
        )
    )
    for r in z_cands:
        ev = r["ev"]
        layer = "+Z" if r["z"] > 0 else "-Z"
        body_tok = estimate_tokens(r["body"])
        is_non_sub_z = False
        if abs(el_deg) >= 25.0 and (r["z"] * z_dir) > 0.4 and body_tok <= 180 and z_used + body_tok + 16 <= z_cap:
            if blind:
                al = path_to_alias[r["path"]]
                hdr_z = f"### {layer} · {al}:L{ev.start_line}-L{ev.end_line} (z={r['z']:+.2f})"
            else:
                hdr_z = f"### {layer} · {ev.event_id} (L{ev.start_line}-L{ev.end_line}, z={r['z']:+.2f})"
            z_hdr_h = len(_exact_block_lines(hdr_z))
            blk = f"{hdr_z}\n{r['body']}"
        else:
            z_hdr_h = 0
            if blind:
                al = path_to_alias[r["path"]]
                bsig = alpha_normalize_signature(ev.signature, path=r["path"], symbol_name=_leaf_name(ev))
                is_non_sub_z = not _is_substantive_line(bsig, blind=True)
                blk = f"- `{layer}` [{ev.band}] {al}:L{ev.start_line}-L{ev.end_line} (z={r['z']:+.2f}): {bsig[:100]}"
            else:
                blk = f"- `{layer}` [{ev.band}] {ev.event_id} (L{ev.start_line}-L{ev.end_line}, z={r['z']:+.2f}): {(ev.signature.splitlines() or [''])[0][:100]}"
        t = estimate_tokens(blk)
        if z_used + t > z_cap:
            if not z_blocks:
                amb_rejected_cands.append((3, t, z_share, "## Z · Vertical Abstraction Lobe (Contracts / Tests / FFI Seams)\n" + blk))
            truncated = True
            break
        if is_non_sub_z:
            non_sub_amb_singles.add(("Z", len(z_blocks)))
        z_blocks.append((z_hdr_h, blk, frozenset()))
        z_used += t
        emitted_ids.add(ev.event_id)

    has_sub_amb = bool(
        (shared_imports and not blind)
        or div_formant_lines
        or divergent_leaves
        or any(
            _is_substantive_line(ln, blind=blind)
            for r in (*x_cands, *y_cands, *z_cands)
            for ln in _exact_block_lines(r["body"])
        )
        or any(
            _is_substantive_line(ln, blind=blind)
            for h in identical_hashes
            for ln in _exact_block_lines(by_hash[h][0][2])
        )
    )
    sub_blind_amb = blind and has_sub_amb
    sections: list[str] = []
    hdr_amb_cnt = len(split_source_lines(header)) + 1
    amb_spans: list[dict[str, Any]] = []
    amb_cur = hdr_amb_cnt

    def _add_amb_section(ch: str, banner: str | None, blks: list[tuple[int, str, frozenset[int]]], sep: str) -> None:
        nonlocal amb_cur
        if not blks:
            return
        if sections:
            amb_cur += 1  # blank line from "\n\n".join(sections)
        raw_blks = [b for _, b, _ in blks]
        if banner is not None:
            sections.append(banner + "\n" + sep.join(raw_blks))
            amb_cur += len(_exact_block_lines(banner))  # section banner lines are framing only
        else:
            sections.append(sep.join(raw_blks))
        sep_blanks = 1 if sep == "\n\n" else 0
        for b_idx, (a_hdr_h, blk_s, a_skip) in enumerate(blks):
            if b_idx > 0:
                amb_cur += sep_blanks
            b_lns = _exact_block_lines(blk_s)
            if a_hdr_h == 0:
                last_i = amb_cur + len(b_lns) - 1
                is_hdr_only = sub_blind_amb and (ch, b_idx) in non_sub_amb_singles
                amb_spans.append(
                    {
                        "channel": ch,
                        "hdr_idx": last_i,
                        "content_idxs": [] if is_hdr_only else [last_i],
                        "is_single_line": not is_hdr_only,
                        "start_idx": amb_cur,
                        "end_idx": amb_cur + len(b_lns),
                    }
                )
            else:
                eff_h = min(len(b_lns), a_hdr_h)
                is_div_diff = bool(b_lns) and b_lns[0].startswith("### Y · Divergent ")
                c_idxs = [
                    amb_cur + j
                    for j in range(eff_h, len(b_lns))
                    if j not in a_skip
                    and (
                        _is_sub_diff_line(b_lns[j], blind=sub_blind_amb)
                        if is_div_diff
                        else _is_substantive_line(b_lns[j], blind=sub_blind_amb)
                    )
                ]
                is_hdr_only = len(b_lns) == eff_h and b_lns[0].lstrip().startswith(("## ", "### "))
                amb_spans.append(
                    {
                        "channel": ch,
                        "hdr_idx": amb_cur + eff_h - 1,
                        "content_idxs": c_idxs if c_idxs else ([] if is_hdr_only else ([amb_cur + len(b_lns) - 1] if len(b_lns) == eff_h else [])),
                        "is_single_line": len(b_lns) == eff_h and not is_hdr_only,
                        "start_idx": amb_cur,
                        "end_idx": amb_cur + len(b_lns),
                    }
                )
            amb_cur += len(b_lns)

    _add_amb_section("W", None, w_blocks, "\n\n")
    _add_amb_section("X", "## X · Front Focus Lobe (Direct Steered Signal)", x_blocks, "\n\n")
    _add_amb_section("Y", "## Y · Lateral Divergence Lobe (Cross-File Diffs & Siblings)", y_blocks, "\n")
    _add_amb_section("Z", "## Z · Vertical Abstraction Lobe (Contracts / Tests / FFI Seams)", z_blocks, "\n")

    body_txt = "\n\n".join(sections) if sections else "(No Ambisonic B-format symbols extracted.)"
    has_eligible_amb = bool(
        (shared_imports and not blind)
        or identical_hashes
        or div_formant_lines
        or x_cands
        or divergent_leaves
        or y_cands
        or z_cands
    )
    amb_placeholder_only = bool(
        has_eligible_amb and not any(sp["is_single_line"] or sp["content_idxs"] for sp in amb_spans)
    )

    def _settle_amb_packet(b_txt: str, wu: int, xu: int, yu: int, zu: int) -> tuple[str, int]:
        pt_a = estimate_tokens(header + "\n" + b_txt) + 40
        pkt_a = ""
        for _ in range(5):
            r_a = round(raw_total / max(1, pt_a), 2) if raw_total else 1.0
            s_a = round(100.0 * (1.0 - pt_a / max(1, raw_total)), 1) if raw_total else 0.0
            ftr_a = (
                f"\n# PRISM AMBISONIC FOOTER | raw={raw_total:,} tok -> packet={pt_a:,} tok "
                f"({r_a:.2f}x, {s_a:.1f}% saved) | W={wu}t X={xu}t Y={yu}t Z={zu}t "
                f"| steer=({az_deg:+.0f}deg,{el_deg:+.0f}deg) | diff={diffuseness:.2f} | hydrate via prism_hydrate"
            )
            pkt_a = f"{header}\n{b_txt}\n{ftr_a}\n"
            c_a = estimate_tokens(pkt_a)
            if c_a == pt_a:
                break
            pt_a = c_a
        return pkt_a, pt_a

    orig_amb_truncated = truncated
    orig_amb_spans = list(amb_spans)
    orig_amb_body = body_txt
    packet, pkt_tok = _settle_amb_packet(body_txt, w_used, x_used, y_used, z_used)
    unclipped_amb_tok = pkt_tok
    min_req_amb = 0
    if _include_internal and (pkt_tok > budget_tokens or amb_placeholder_only):
        valid_amb_spans = [sp for sp in orig_amb_spans if sp["is_single_line"] or sp["content_idxs"]]
        if valid_amb_spans:
            sp0_a = valid_amb_spans[0]
            end_a_idx = sp0_a["hdr_idx"] if sp0_a["is_single_line"] else sp0_a["content_idxs"][0]
            need_a_lns = max(1, end_a_idx - hdr_amb_cnt + 1)
            orig_a_lns = split_source_lines(orig_amb_body)
            prefix_a = "\n".join(orig_a_lns[:need_a_lns])
            hdr_tok_a = estimate_tokens(header)
            t_clip_a = estimate_tokens(header + "\n" + prefix_a + "\n... [clipped to budget]\n")
            t_av_a = hdr_tok_a + 39 + max(1, math.ceil((len(prefix_a.encode("utf-8")) + 22) / 4.0))
            t_int_a = min(hdr_tok_a + 39 + estimate_tokens(orig_amb_body), t_av_a)
            min_req_amb = max(t_clip_a, t_int_a) if orig_amb_truncated else min(unclipped_amb_tok, max(t_clip_a, t_int_a))
        elif has_eligible_amb and amb_rejected_cands:
            best_amb: tuple[int, int, int] | None = None  # (t_cap_need, ch_order, total_need)
            hdr_tok_a = estimate_tokens(header)
            for ch_ord, min_t_c, ch_sh, sample_sec in amb_rejected_cands:
                need_av = math.ceil(min_t_c / max(0.05, ch_sh))
                while int(need_av * ch_sh) < min_t_c:
                    need_av += 1
                t_cap_need = hdr_tok_a + 56 + need_av
                t_fit_need = estimate_tokens(header + "\n" + sample_sec + "\n... [clipped to budget]\n")
                t_av_need = hdr_tok_a + 39 + max(1, math.ceil((len(sample_sec.encode("utf-8")) + 22) / 4.0))
                t_int_need = min(hdr_tok_a + 39 + estimate_tokens(sample_sec), t_av_need)
                cand_key = (t_cap_need, ch_ord, max(t_cap_need, t_fit_need, t_int_need))
                if best_amb is None or cand_key[:2] < best_amb[:2]:
                    best_amb = cand_key
            if best_amb is not None:
                min_req_amb = best_amb[2]
        else:
            min_req_amb = unclipped_amb_tok
    if pkt_tok > budget_tokens:
        avail_amb_body = budget_tokens - estimate_tokens(header) - 39
        if avail_amb_body > 0 and estimate_tokens(body_txt) > avail_amb_body:
            max_c = max(32, avail_amb_body * 4 - 22)
            orig_amb_lns = split_source_lines(body_txt)
            kept_lns = []
            used_c = 0
            for ln in orig_amb_lns:
                ln_b = len(ln.encode("utf-8")) + (1 if kept_lns else 0)
                if used_c + ln_b > max_c:
                    break
                kept_lns.append(ln)
                used_c += ln_b
            if kept_lns and len(kept_lns) == len(orig_amb_lns):
                amb_did_clip = False
                amb_mid_clipped = False
                kept_cnt_a = len(kept_lns)
            else:
                amb_did_clip = True
                amb_mid_clipped = not kept_lns
                if kept_lns:
                    kept_cnt_a = len(kept_lns)
                    body_txt = "\n".join(kept_lns) + "\n... [clipped to budget]"
                else:
                    part_a = body_txt[:max_c].rstrip()
                    kept_cnt_a = 1 if part_a else 0
                    amb_mid_clipped = bool(orig_amb_lns and part_a != orig_amb_lns[0].rstrip())
                    body_txt = part_a + "\n... [clipped to budget]"
                truncated = True
            if amb_did_clip and not amb_spans:
                amb_placeholder_only = True
            elif amb_did_clip and amb_spans:
                kept_pkt_lns = hdr_amb_cnt + kept_cnt_a
                surv_amb = [
                    sp
                    for sp in amb_spans
                    if sp["hdr_idx"] < kept_pkt_lns
                    and (
                        (sp["is_single_line"] and not (amb_mid_clipped and sp["hdr_idx"] == kept_pkt_lns - 1))
                        or (
                            not sp["is_single_line"]
                            and any(
                                ci < kept_pkt_lns and not (amb_mid_clipped and ci == kept_pkt_lns - 1)
                                for ci in sp["content_idxs"]
                            )
                        )
                    )
                ]
                if not surv_amb:
                    w_used = x_used = y_used = z_used = 0
                    amb_spans = []
                    amb_placeholder_only = True
                else:
                    body_lns_a = split_source_lines(body_txt)
                    ch_toks_a: dict[str, int] = {"W": 0, "X": 0, "Y": 0, "Z": 0}
                    for ch_k in ("W", "X", "Y", "Z"):
                        ch_lns = [
                            body_lns_a[idx - hdr_amb_cnt]
                            for sp in surv_amb
                            if sp["channel"] == ch_k
                            for idx in range(sp["start_idx"], min(sp["end_idx"], kept_pkt_lns))
                            if 0 <= idx - hdr_amb_cnt < len(body_lns_a)
                        ]
                        ch_toks_a[ch_k] = estimate_tokens("\n".join(ch_lns)) if ch_lns else 0
                    w_used, x_used, y_used, z_used = ch_toks_a["W"], ch_toks_a["X"], ch_toks_a["Y"], ch_toks_a["Z"]
                    amb_spans = [
                        {
                            **sp,
                            "content_idxs": [ci for ci in sp["content_idxs"] if ci < kept_pkt_lns],
                            "end_idx": min(sp["end_idx"], kept_pkt_lns),
                        }
                        for sp in surv_amb
                    ]
        elif avail_amb_body <= 0:
            body_txt = "(Budget too tight for body; increase budget_tokens.)"
            w_used = x_used = y_used = z_used = 0
            amb_spans = []
            amb_placeholder_only = True
            truncated = True
        packet, pkt_tok = _settle_amb_packet(body_txt, w_used, x_used, y_used, z_used)

    ratio = round(raw_total / max(1, pkt_tok), 2) if raw_total else 1.0
    saved = round(100.0 * (1.0 - pkt_tok / max(1, raw_total)), 1) if raw_total else 0.0
    res_amb: dict[str, Any] = {
        "raw_tokens": raw_total,
        "packet_tokens": pkt_tok,
        "compression_ratio": ratio,
        "savings_pct": saved,
        "truncated": truncated,
        "bformat": {
            "W": round(w_sum, 2),
            "X": round(x_sum, 2),
            "Y": round(y_sum, 2),
            "Z": round(z_sum, 2),
            "diffuseness": diffuseness,
            "steer_azimuth_deg": az_deg,
            "steer_elevation_deg": el_deg,
            "steer_mode": steer_label,
            "shared_imports": len(shared_imports),
            "shared_identical_blocks": ident_count,
            "divergent_diffs": div_diffs_emitted,
            "vbap_triplet": vbap_triplet,
            "speaker_ring": per_file_ring,
        },
        "channel_tokens": {"W": w_used, "X": x_used, "Y": y_used, "Z": z_used},
        "packet": packet,
    }
    if blind:
        res_amb["blind"] = True
        res_amb["blind_file_map"] = blind_file_map
    if _include_internal:
        res_amb["_block_spans"] = amb_spans
        if amb_placeholder_only:
            res_amb["_placeholder_only"] = True
        if min_req_amb > 0:
            res_amb["_min_required_tokens"] = min_req_amb
    return res_amb


# ---------------------------------------------------------------------------
# Ch. 10 (pp. 242-247, Eq. 10.12-10.25, Fig. 10.3): General Vector Doppler & Multi-Agent Delay Lines
# ---------------------------------------------------------------------------


def doppler_trajectory_shift(
    turn_index: int,
    active_ids: Sequence[str],
    event_last_turn: dict[str, int],
    *,
    c_turns: float = 4.0,
    event_bands: Mapping[str, str] | None = None,
    last_band_ref: list[str] | None = None,
    source_velocities: Mapping[str, float] | None = None,
    stale_paths: Sequence[str] = (),
) -> dict[str, Any]:
    """Ch. 10 General Vector Doppler (Eq. 10.12, 10.16, 10.25) + Ch. 8 (p. 211) Chirp Tracker.

    Reiss & McPherson Ch. 10:
      - Moving listener (`v_ls`, agent focus velocity) + moving source (`v_sl`, file/repo churn):
        `w_l / w_s = (c + v_ls) / (c - v_sl)` (Eq. 10.16)
        `dD(t)/dt = -(v_ls + v_sl) / (c - v_sl)` (Eq. 10.25)
      - **Blue-shift (`factor > 1.0`, `dD/dt < 0`)**: approaching symbol -> oversample.
      - **Red-shift (`factor < 1.0`, `dD/dt > 0`)**: receding untouched symbol -> decay horizon.
      - **Sonic-Boom Collision (`v_sl -> c` while `v_ls > 0`)**: active symbol's source file
        mutated on disk while agent approaches -> immediate re-hydrate / conflict guard!
    """
    if c_turns <= 0.0:
        raise ValueError("'c_turns' must be > 0.")

    active_set = set(active_ids)
    stale_norm = {sp.replace("\\", "/").lstrip("./") for sp in stale_paths}
    blue_shifted: list[dict[str, Any]] = []
    red_shifted: list[dict[str, Any]] = []
    collisions: list[dict[str, Any]] = []

    for eid in active_ids:
        prev_t = event_last_turn.get(eid)
        if prev_t is None:
            v_ls = 0.50 * c_turns * 0.65
        else:
            dt = max(1, turn_index - prev_t)
            v_ls = min(0.60 * c_turns, c_turns / (dt + 1.0))

        # Source velocity v_sl from explicit churn map or normalized full-path stale match
        ev_path = eid.split("::", 1)[0].replace("\\", "/").lstrip("./")
        v_sl = 0.0
        if source_velocities and eid in source_velocities:
            v_sl = float(source_velocities[eid])
        elif source_velocities and ev_path in source_velocities:
            v_sl = float(source_velocities[ev_path])
        elif stale_norm and ev_path in stale_norm:
            v_sl = 0.75 * c_turns

        v_sl_clamped = max(-0.85 * c_turns, min(0.85 * c_turns, v_sl))
        denom = max(0.15 * c_turns, c_turns - v_sl_clamped)
        # Eq. 10.16: w_l / w_s = (c + v_ls) / (c - v_sl)
        factor = round((c_turns + v_ls) / denom, 3)
        # Eq. 10.25: dD/dt = -(v_ls + v_sl) / (c - v_sl)
        dd_dt = round(-(v_ls + v_sl_clamped) / denom, 3)
        row: dict[str, Any] = {
            "event_id": eid,
            "shift_factor": factor,
            "delay_growth_rate": dd_dt,
            "action": "rehydrate_conflict" if v_sl_clamped >= 0.5 * c_turns else ("oversample" if factor >= 1.0 else "decay_horizon"),
        }
        blue_shifted.append(row)
        if v_sl_clamped >= 0.5 * c_turns:
            collisions.append(
                {
                    "event_id": eid,
                    "source_velocity": round(v_sl_clamped, 3),
                    "shift_factor": factor,
                    "delay_growth_rate": dd_dt,
                }
            )
        event_last_turn[eid] = turn_index

    # Evict very old untouched symbols (> 8 * c_turns) to keep history O(bounded)
    prune_age = max(16, int(round(8.0 * c_turns)))
    for eid, last_t in list(event_last_turn.items()):
        if eid in active_set:
            continue
        age = turn_index - last_t
        if age > prune_age:
            del event_last_turn[eid]
            continue
        if age >= 2:
            # Receding listener (v_ls < 0 => dD/dt > 0, factor < 1.0)
            factor = round(1.0 / (1.0 + age / c_turns), 3)
            dd_dt = round(1.0 - factor, 3)
            red_shifted.append(
                {
                    "event_id": eid,
                    "age_turns": age,
                    "shift_factor": factor,
                    "delay_growth_rate": dd_dt,
                    "action": "decay_horizon",
                }
            )

    blue_shifted.sort(key=lambda r: (-r["shift_factor"], r["event_id"]))
    red_shifted.sort(key=lambda r: (r["shift_factor"], r["event_id"]))

    chirp_crossing: dict[str, Any] | None = None
    if event_bands and active_ids and last_band_ref is not None:
        cur_bands = [event_bands[eid] for eid in active_ids if eid in event_bands]
        if cur_bands:
            dom_band = Counter(cur_bands).most_common(1)[0][0]
            prev_band = last_band_ref[0] if last_band_ref else ""
            if prev_band and dom_band != prev_band:
                chirp_crossing = {
                    "from_band": prev_band,
                    "to_band": dom_band,
                    "phase_reset_guard": True,
                }
            if last_band_ref:
                last_band_ref[0] = dom_band
            else:
                last_band_ref.append(dom_band)

    out: dict[str, Any] = {
        "turn_index": turn_index,
        "c_turns": c_turns,
        "blue_shifted": blue_shifted[:8],
        "red_shifted": red_shifted[:8],
    }
    if collisions:
        out["sonic_boom_collisions"] = collisions[:6]
    if chirp_crossing is not None:
        out["chirp_crossing"] = chirp_crossing
    return out


# ---------------------------------------------------------------------------
# Live knob presets (S / M / L by raw input size) + Audacity-style FrameStats
# ---------------------------------------------------------------------------

KNOB_PRESETS: dict[str, dict[str, float | int]] = {
    # "S": < 10k raw tokens -- small slices can afford a generous addr floor and big full promotions
    "S": {
        "addr_floor_cap_ratio": 0.55,
        "addr_floor_cap_min": 240,
        "aa_min_headroom": 0,
        "collision_floor_tokens": 60,
        "full_promote_raw_cap": 320,
        "reverb_reserve_ratio": 0.05,
    },
    # "M": 10k-50k raw tokens -- the historical hard-coded defaults
    "M": {
        "addr_floor_cap_ratio": 0.45,
        "addr_floor_cap_min": 240,
        "aa_min_headroom": 120,
        "collision_floor_tokens": 100,
        "full_promote_raw_cap": 220,
        "reverb_reserve_ratio": 0.08,
    },
    # "L": > 50k raw tokens -- monoliths: tight addr floor, small promotions, larger reserves
    "L": {
        "addr_floor_cap_ratio": 0.30,
        "addr_floor_cap_min": 160,
        "aa_min_headroom": 180,
        "collision_floor_tokens": 160,
        "full_promote_raw_cap": 140,
        "reverb_reserve_ratio": 0.10,
    },
}
_KNOB_S_MAX_RAW = 10_000
_KNOB_M_MAX_RAW = 50_000


def select_knob_preset(raw_tokens: int) -> tuple[str, dict[str, float | int]]:
    """The preset for an input of `raw_tokens`: `"S"` under 10k, `"M"` for 10k-50k, `"L"` above 50k.

    Returns `(name, knobs)`; `knobs` is a copy, so callers may override single values.
    """
    raw = max(0, int(raw_tokens))
    name = "S" if raw < _KNOB_S_MAX_RAW else ("M" if raw <= _KNOB_M_MAX_RAW else "L")
    return name, dict(KNOB_PRESETS[name])


def compute_frame_stats(
    comp: CompressedSkeleton,
    sources_by_path: Mapping[str, str],
    *,
    gated_count: int = 0,
    unparsed_raw_tokens: int | None = None,
    parsed_paths: Sequence[str] | None = None,
    anchor_ids: Sequence[str] = (),
    amortize_paths: bool = False,
    extra_header_tokens: int = 0,
) -> dict[str, Any]:
    """Audacity-style `FrameStats` of one compressed frame: what was kept, dropped, and how honestly.

    - `full_kept` / `stub_kept` / `addr_kept`: entries per mode; `gated_count`: entries gated out.
    - `parsed_raw_tokens`: tokens of the files that produced at least one entry (their whole source
      when it is in `sources_by_path`, else the entries' own source tokens).
    - `unparsed_raw_tokens`: tokens of files that produced no entry at all. Pass an explicit int
      (including `0` when all files parsed cleanly even if some were later gated/demoted), or leave
      `None` to auto-count `sources_by_path` files absent from `comp`.
    - `effective_compression_ratio`: `parsed_raw_tokens / compressed tokens`. Unparsed tokens are
      NEVER in it: a file the parser dropped silently saved nothing and must not inflate the ratio.
    - `peak_slew`: highest `measure_event_slew` rate among the kept code entries.
    - `anchors_preserved`: every id of `anchor_ids` (or a member of it, for a class id) is still in
      the frame. True when there are no anchors.
    """
    modes = Counter(ce.mode for ce in comp.events)
    by_path_raw: dict[str, int] = defaultdict(int)
    for ce in comp.events:
        by_path_raw[ce.event.path] += ce.event.raw_tokens

    known_parsed = set(parsed_paths) if parsed_paths is not None else set(by_path_raw.keys())
    parsed_raw = 0
    for path in known_parsed:
        src = sources_by_path.get(path)
        parsed_raw += estimate_tokens(src) if src else by_path_raw.get(path, 0)
    auto_unparsed = sum(
        estimate_tokens(src) for path, src in sources_by_path.items() if path not in known_parsed and src and src.strip()
    )
    unparsed = auto_unparsed if unparsed_raw_tokens is None else max(0, int(unparsed_raw_tokens))

    hdr_tokens = sum(header_tokens_by_band(comp.events, amortize_paths=amortize_paths).values()) + max(0, int(extra_header_tokens))
    compressed_tokens = hdr_tokens + sum(ce.tokens_used for ce in comp.events)
    ratio = round(parsed_raw / compressed_tokens, 2) if compressed_tokens > 0 and parsed_raw > 0 else 0.0

    peak_slew = 0.0
    for ce in comp.events:
        src = sources_by_path.get(ce.event.path)
        if src and ce.event.kind in _CODE_KINDS:
            peak_slew = max(peak_slew, float(measure_event_slew(ce.event, src)["slew_rate"]))

    kept_ids = {ce.event.event_id for ce in comp.events}
    anchors = [a for a in anchor_ids if a]
    anchors_preserved = all(
        a in kept_ids or any(k.startswith(a + ".") or k.startswith(a + "@") for k in kept_ids) for a in anchors
    )

    return {
        "full_kept": modes.get("full", 0),
        "stub_kept": modes.get("stub", 0),
        "addr_kept": modes.get("addr", 0),
        "gated_count": max(0, int(gated_count)),
        "unparsed_raw_tokens": unparsed,
        "parsed_raw_tokens": parsed_raw,
        "compressed_tokens": compressed_tokens,
        "effective_compression_ratio": ratio,
        "peak_slew": round(peak_slew, 3),
        "anchors_preserved": anchors_preserved,
    }


# ---------------------------------------------------------------------------
# PostgreSQL-style cost-based passthrough + SQL-Ledger zero-sum token ledger
# ---------------------------------------------------------------------------


def should_passthrough_cost_based(
    raw_tokens: int,
    skel_tokens: int,
    *,
    expected_hydrate_fraction: float = 0.35,
    roundtrip_overhead_tokens: int = 180,
) -> tuple[bool, dict[str, Any]]:
    """Whether to send a file raw, like a planner choosing a sequential scan over an index scan.

    - `seq_cost`: the raw file, read once (`raw_tokens`).
    - `index_cost`: the skeleton, plus the share of the file expected to be hydrated afterwards
      (`raw_tokens * expected_hydrate_fraction`), plus the fixed cost of that extra round trip.

    Returns `(seq_cost <= index_cost, costs)`; `savings_if_indexed` is `seq_cost - index_cost`
    (negative when the skeleton route costs more).
    """
    seq_cost = max(0, int(raw_tokens))
    index_cost = max(0, int(skel_tokens)) + int(round(seq_cost * expected_hydrate_fraction)) + int(roundtrip_overhead_tokens)
    return seq_cost <= index_cost, {
        "seq_cost": seq_cost,
        "index_cost": index_cost,
        "savings_if_indexed": seq_cost - index_cost,
    }


def compute_token_ledger(
    raw_tokens: int,
    *,
    full_tokens: int,
    stub_tokens: int,
    addr_tokens: int,
    unparsed_tokens: int = 0,
    header_tokens: int = 0,
) -> dict[str, Any]:
    """Double-entry token ledger of one frame: every raw token is accounted for, so the rows sum to 0.

    Rows are signed: `+raw` (what came in), then `-full`, `-stub`, `-addr`, `-unparsed` (plus
    `-headers` when amortized file headers are charged) and `-elided` (the rest: tokens left out).
    When the outputs exceed `raw` (headers and stub lines cost tokens the source did not have),
    `elided` is 0 and a positive `overflow` row books the excess, so
    `sum(entry["signed_tokens"]) == 0` always holds (`balanced`).
    """
    raw = max(0, int(raw_tokens))
    spent: dict[str, int] = {
        "full": max(0, int(full_tokens)),
        "stub": max(0, int(stub_tokens)),
        "addr": max(0, int(addr_tokens)),
        "unparsed": max(0, int(unparsed_tokens)),
    }
    hdr = max(0, int(header_tokens))
    if hdr > 0:
        spent["headers"] = hdr
    accounted = sum(spent.values())
    elided = max(0, raw - accounted)
    overflow = max(0, accounted - raw)
    entries: list[dict[str, Any]] = [{"account": "raw", "signed_tokens": raw}]
    entries.extend({"account": name, "signed_tokens": -tok} for name, tok in spent.items())
    entries.append({"account": "elided", "signed_tokens": -elided})
    if overflow:
        entries.append({"account": "overflow", "signed_tokens": overflow})
    total = sum(e["signed_tokens"] for e in entries)
    return {
        "entries": entries,
        "raw_tokens": raw,
        "accounted_tokens": accounted,
        "elided_tokens": elided,
        "overflow_tokens": overflow,
        "sum_signed_tokens": total,
        "balanced": total == 0,
    }
