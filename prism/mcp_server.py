"""Zero-dependency Blue-Team-hardened MCP stdio server (JSON-RPC 2.0) for Prism.

Exposes 7 ultra-lean, strictly read-only tools (< 1,000 tokens total schema):
  1. ``prism_skeleton``  — Compress files into addressed token skeletons (Python, C/C++, TS/JS, Rust, SQL, Markdown).
  2. ``prism_hydrate``   — Lossless byte-exact hydration by event_ids, line ranges, or top-level constants.
  3. ``prism_session``   — Stateful KV-cache ``FrozenPrefixSession`` (start | delta | status | close, LRU-bounded).
  4. ``prism_spectrum``  — Measure tokens, BND%, Shannon entropy H, rework risk R, and skeleton compression ratio.
  5. ``prism_packet``    — Build a bounded multi-file context packet for a task under a token budget.
  6. ``prism_log``       — Compress verbose pytest/compiler/diff/bash logs 10x-40x keeping all errors & summaries.
  7. ``prism_binary``    — Binary Prism X-Ray (.wasm/.dylib/.so/.o): lane entropy & register-masked composites.

Run over stdio::

    python3 -m prism.mcp_server --root /path/to/repo
    # or via PRISM_ALLOWED_ROOTS=/path/a:/path/b (POSIX) or C:\a;D:\b (Windows, os.pathsep) prism-mcp

All JSON-RPC 2.0 frames are emitted as newline-delimited UTF-8 JSON to ``stdout``.
No diagnostics or logs are ever written to ``stdout`` (debug logs go strictly to ``stderr``).
Zero third-party dependencies (100% Python standard library + ``prism`` core).
"""
from __future__ import annotations

import argparse
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
import errno
import functools
import hashlib
import importlib
import json
import math
import ntpath
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import threading
import time
import traceback
from typing import Any, Callable, Mapping, Sequence, TextIO

from prism._safe_io import _utf8_output, _utf8_stdio, decoded, ends_quietly, walk_folders
from prism.audit_ledger import PrismAuditLedger
from prism.bands import (
    DEFAULT_MULTIBAND_RACK,
    SE_BIN_KEYS,
    BandCompressorSpec,
)
from prism.binary_xray import analyze_binary
from prism.demand_cache import (
    SummaryBlockCache,
    backward_demand_pass,
    compute_node_ids,
    diff_node_states,
    evaluate_gut_feeling,
)
from prism.dsp_fx import (
    KNOB_PRESETS,
    ambisonic_bformat_encode,
    apply_anti_alias_oversample,
    apply_cross_adaptive_unmask,
    apply_lookahead_soft_knee,
    apply_split_band_deesser,
    build_repo_ir,
    comb_notch_note,
    compute_frame_stats,
    compute_token_ledger,
    doppler_trajectory_shift,
    measure_event_slew,
    measure_imd_crosstalk,
    mid_side_encode,
    select_knob_preset,
    should_passthrough_cost_based,
    update_session_envelope,
    vocoder_cross_synth,
)
from prism.v3_cache import SingleFlightCoalescer, TypoCorrector
from prism.v4_primitives import BoundedSlackPacketCache, NegativeLookupCache
from prism.keys import (
    LEDGER_SUFFIXES,
    extract_ledger_skeleton,
    extract_process_skeleton,
    is_process_or_contract_doc,
)
from prism.security_gate import (
    SecurityError,
    _ALLOW_ENV_EXCEPTIONS,
    _DENY_EXACT_NAMES,
    _DENY_KEY_PREFIXES,
    _DENY_PATH_PAIRS,
    _DENY_SUFFIXES,
    _matches_deny_list,
    _split_components_lower,
)
from prism.autocomplete import scan_non_atomic_writes, scan_policy_scars
from prism.eidophone import compute_graph_spectrum
from prism.lambdaphone import build_git_cochange, focus_lambdaphones
from prism.llm_anatomy import (
    measure_compression_density,
    scan_dataset_pipeline_scars,
    scan_eval_grader_scars,
)
from prism.id_codec import pack_files, pack_ids, unpack_files
from prism.log_filter import compress_log
from prism.recursive import analyze_additive_duality, analyze_batch_synergy, recursive_prism
from prism.synth import (
    apply_reverb_halo,
    build_delay_tap_digest,
    extract_fm_modulator,
    format_delay_tap,
    granular_cloud,
    phaser_order_events,
)
from prism.harmonics import measure_group_delay
from prism.isomers import detect_structural_isomers
from prism.kinetics import analyze_catalysis_and_bottlenecks, compute_impulse_response
from prism.thermo import measure_landauer_erasure
from prism.radiation import measure_event_radiation
from prism.skeleton import (
    SUPPORTED_SKELETON_FILENAMES,
    SUPPORTED_SKELETON_SUFFIXES,
    CompressedEvent,
    CompressedSkeleton,
    FrozenPrefixSession,
    SkeletonEvent,
    _build_short_path_labels,
    _compact_event_id,
    _file_header_tokens,
    _format_branch_guard_suffix,
    _format_call_edge_suffix,
    _gap_marker,
    _render_entry,
    _select_call_edge_targets,
    amortized_event_tokens,
    collapse_elided_gap_runs,
    compress_skeleton,
    estimate_tokens,
    event_mode_tokens,
    extract_ast_seam_edges,
    extract_branch_guards,
    extract_call_edges,
    extract_cpp_skeleton,
    extract_skeleton,
    header_tokens_by_band,
    hydrate_spans,
    infer_se_band,
    render_skeleton,
    score_task_relevance,
)
from prism.skeleton_types import _render_head, _terms, split_source_lines

__all__ = [
    "SERVER_NAME",
    "SERVER_VERSION",
    "DEFAULT_PROTOCOL_VERSION",
    "SUPPORTED_PROTOCOL_VERSIONS",
    "MAX_FILE_BYTES",
    "MAX_MD_FILE_BYTES",
    "MAX_BINARY_BYTES",
    "MAX_TOTAL_BYTES",
    "MAX_FILES_PER_CALL",
    "MAX_SESSIONS",
    "DEFAULT_SKELETON_MAX_TOKENS",
    "DEFAULT_PASSTHROUGH_BELOW_TOKENS",
    "LARGE_MD_TOC_TOKENS",
    "LARGE_CONTAINER_TOKENS",
    "MAX_AC_INLINE_CHARS",
    "TOOL_DEFINITIONS",
    "AC_TOOL_DEFINITION",
    "SecurityError",
    "PrismMCPServer",
    "serve_stdio",
    "main",
]

SERVER_NAME = "prism-mcp"
SERVER_VERSION = "0.26.1"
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
    "Prism MCP server (read-only). Map files with prism_skeleton/prism_packet "
    "(<=400 tok raw passthrough; multi-file batches engage shared-bus ducking), "
    "fetch exact spans/lines/constants with prism_hydrate before editing, hold "
    "KV-cache prefixes with prism_session, compress test/build output with prism_log, "
    "and inspect compiled .wasm/.dylib/.so/.o files with prism_binary. "
    "For reversible identifiers use prism_skeleton(pack='dense'), then prism_hydrate "
    "with path and packed_ids to list names or add event_ids for exact spans. "
    "Opt-in pack='lossless' includes source for small, unnamed or ambiguous files. "
    "Use path and packed_ids on fallback_files to recover the exact text or request lines."
)

# ---------------------------------------------------------------------------
# Blue-Team Security Limits & Unconditional Deny-List
# ---------------------------------------------------------------------------

MAX_FILE_BYTES = 1_000_000          # 1 MB per-file hard ceiling for source code
MAX_MD_FILE_BYTES = 2_500_000       # 2.5 MB ceiling for large Markdown TOCs (e.g. BACKLOG.md)
MAX_BINARY_BYTES = 20_000_000       # 20 MB ceiling for compiled binary X-Ray
MAX_LOG_TEXT_CHARS = 2_000_000      # 2M chars ceiling for inline prism_log text
MAX_AC_INLINE_CHARS = 262_144       # 256 KiB ceiling for inline/file .ac contract text
MAX_TOTAL_BYTES = 4_000_000         # 4 MB aggregate per-call ceiling
MAX_FILES_PER_CALL = 64             # max files per tool invocation
MAX_SESSIONS = 16                   # LRU-bounded in-memory FrozenPrefixSession cap
MAX_SESSION_TURNS = 128             # cap per-session delta appends
MAX_NOTE_CHARS = 16_384             # cap note length on session delta
MAX_BUDGET_TOKENS = 128_000         # upper bound for packet/skeleton token caps
MIN_BUDGET_TOKENS = 128             # lower bound for prism_packet budget_tokens
MIN_MAX_TOKENS = 64                 # lower bound for prism_skeleton max_tokens
DEFAULT_PACKET_BUDGET = 4_000
DEFAULT_FOCUS_TOP_K = 8                 # N-Lambdaphone auto-focus ceiling when prism_packet receives a directory
MAX_FOCUS_SCAN_FILES = 600              # bounded directory scan ceiling before N-Lambdaphone top-K selection
MAX_COUNTED_LEFT_OUT = 2_000            # how far to count the files of a folder that are over a limit
MAX_FOCUS_SCAN_BYTES = 16_000_000       # 16 MB cumulative text read cap during N-Lambdaphone focusing
DEFAULT_SKELETON_MAX_TOKENS = 4_000     # safe inline default (< Claude Code tool-result spill cap)
DEFAULT_PASSTHROUGH_BELOW_TOKENS = 400  # Raw passthrough floor (p90 <1.0x = 414 tok)
LARGE_MD_TOC_TOKENS = 10_000            # large Markdown (>10k tok, no task) -> headings-only TOC
LARGE_CONTAINER_TOKENS = 3_000          # guard container hydration dumping whole files

_SESSION_ID_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_LINE_RANGE_RX = re.compile(r"^\s*[Ll]?(\d+)(?:\s*-\s*[Ll]?(\d+))?\s*$")
_BINARY_XRAY_SUFFIXES: frozenset[str] = frozenset({".wasm", ".dylib", ".so", ".o"})

_EXTRA_CPP_SUFFIXES: frozenset[str] = frozenset({".c", ".cxx", ".hh", ".hxx"})
_JSX_SUFFIXES: frozenset[str] = frozenset({".tsx", ".jsx"})
_MD_SUFFIXES: frozenset[str] = frozenset({".md", ".markdown", ".config"})
_DIR_EXPAND_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        ".mypy_cache",
        ".pytest_cache",
        ".tox",
        ".cache",
    }
)
_DIR_EXPAND_BUILD_OUT_DIRS: frozenset[str] = frozenset({"build", "dist", "target"})
_DIR_EXPAND_SOURCE_ANCESTORS: frozenset[str] = frozenset(
    {"src", "lib", "pkg", "java", "kotlin", "scala", "python", "packages", "crates"}
)
_DIR_EXPAND_SUFFIXES: frozenset[str] = SUPPORTED_SKELETON_SUFFIXES


def _is_within_root(real_path: str, real_root: str) -> bool:
    try:
        return os.path.commonpath([real_path, real_root]) == real_root
    except ValueError:
        return False


def _drive_path(path: str, *, windows: bool | None = None) -> str:
    r"""``path`` with its drive written ``C:``. Git Bash prints ``/c/repo``, and some programs ``\\?\C:\repo``."""
    use_windows = (os.name == "nt") if windows is None else windows
    if use_windows:
        if match := re.match(r"\\\\[?.]\\([a-z]:[\\/].*)", path, re.IGNORECASE):
            return match[1]
        if match := re.match(r"/([a-z])(?=/|$)(.*)", path, re.IGNORECASE):
            return f"{match[1]}:{match[2] or '/'}"
    return path


def _on_another_host(path: str, roots: Sequence[str], *, windows: bool | None = None) -> bool:
    r"""Whether ``path`` is a Windows network path on a share that holds none of ``roots``.

    Checked on the text alone: Windows contacts ``\\host\share`` as soon as a path on it is looked up.
    """
    use_windows = (os.name == "nt") if windows is None else windows
    text = path.replace("/", "\\").lower()
    if not use_windows or not text.startswith(("\\\\", "\\??\\")) or re.match(r"\\[\\?][.?]\\[a-z]:\\", text):
        return False  # not a network path, or one that spells out a drive of this PC, such as \\?\C:\
    share = ntpath.splitdrive(ntpath.normpath(text))[0]
    if not share:
        return True
    return share not in {ntpath.splitdrive(root)[0].lower() for root in roots}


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
        expanded = os.path.expanduser(_drive_path(entry))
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
# Pure-Stdlib 12-Pole Spectrum & Entropy Engine (canonical home: prism.bands)
# ---------------------------------------------------------------------------

from prism.bands import (  # noqa: E402
    _FRONTEND_SUFFIXES,
    _POLES_12,
    _SEMANTIC_TOK_RX,
    _STDLIB_ANOMALY_WORDS,
    _STDLIB_POLE_LEXICONS,
    _TOK_RX,
    _compute_text_spectrum,
    _shannon_entropy,
    _stdlib_assess_spectrum,
    _stdlib_classify_pole,
)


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
    """Extract skeleton events across Code, Process/Contract, and Ledger/Ops keys."""
    suf = Path(label).suffix.lower()
    if suf in LEDGER_SUFFIXES:
        ledger_evs = extract_ledger_skeleton(source, label)
        if ledger_evs:
            return ledger_evs
    if suf in _MD_SUFFIXES and is_process_or_contract_doc(source, label):
        proc_evs = extract_process_skeleton(source, label)
        if proc_evs:
            return proc_evs
    events = extract_skeleton(source, label)
    if events:
        return events
    if suf in _EXTRA_CPP_SUFFIXES:
        return extract_cpp_skeleton(source, label)
    return ()


def _format_raw_passthrough(label: str, text: str, raw_tokens: int, floor: int, *, reason: str = "") -> str:
    """Format a file at unity gain (1-line header + raw source, zero per-line prefix bloat)."""
    n_lines = len(split_source_lines(text))
    span = f"L1-L{n_lines}" if n_lines else "L0"
    why = reason or f"<= {floor:,} floor"
    body = text.rstrip("\n")
    hdr = f"# PRISM RAW PASSTHROUGH: {label} ({span}, {raw_tokens:,} tok, {why})"
    return f"{hdr}\n{body}" if body else hdr


def _has_truncated_tsx_span(events: Sequence[SkeletonEvent], text: str) -> bool:
    """Defensive guard: detect any single-line TSX/JSX function event ending with an unclosed `{`."""
    if not events:
        return False
    lines = split_source_lines(text)
    for ev in events:
        if ev.kind in ("func", "async_func") and ev.start_line == ev.end_line and 1 <= ev.start_line <= len(lines):
            ln = lines[ev.start_line - 1].rstrip()
            if ln.endswith("{") and "}" not in ln[ln.rfind("{") :]:
                return True
    return False


def _jsx_or_low_ratio_note(
    skeletonized_files: Sequence[str],
    ratio: float,
    *,
    blind_aliases: Mapping[str, str] | None = None,
) -> str | None:
    """Return a concise safeguard note when skeletonizing `.tsx`/`.jsx` or low-compression files."""
    jsx_files = [p for p in skeletonized_files if Path(p).suffix.lower() in _JSX_SUFFIXES]
    low_ratio = bool(skeletonized_files) and ratio < 1.2
    jsx_disp = [blind_aliases.get(p, "@F?") for p in jsx_files[:3]] if blind_aliases is not None else jsx_files[:3]
    if jsx_files and low_ratio:
        return (
            f"JSX/low-compression skeleton ({ratio:.2f}x on {', '.join(jsx_disp)}): "
            "call prism_hydrate or read directly before editing UI JSX."
        )
    if jsx_files:
        return (
            f"UI JSX skeleton ({', '.join(jsx_disp)}): "
            "call prism_hydrate or read directly before editing UI JSX."
        )
    if low_ratio:
        return (
            f"Low compression ratio ({ratio:.2f}x): "
            "call prism_hydrate or read directly before editing."
        )
    return None


def _rebuild_compressed(
    comp: CompressedSkeleton,
    curr: Sequence[CompressedEvent],
    *,
    amortize_paths: bool = False,
) -> CompressedSkeleton:
    per_comp = header_tokens_by_band(curr, amortize_paths=amortize_paths)
    for ce in curr:
        band = ce.event.band
        per_comp[band] = per_comp.get(band, 0) + ce.tokens_used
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


def _clip_utf8_bytes(text: str, max_bytes: int) -> str:
    """Truncate ``text`` to at most ``max_bytes`` UTF-8 bytes on a clean codepoint boundary."""
    if max_bytes <= 0:
        return ""
    raw = text.encode("utf-8", "replace")
    if len(raw) <= max_bytes:
        return text
    n = max_bytes
    if n < len(raw) and (raw[n] & 0xC0) == 0x80:
        while n > 0 and (raw[n - 1] & 0xC0) == 0x80:
            n -= 1
        if n > 0:
            n -= 1
    return raw[:n].decode("utf-8")


def _clip_lines_to_token_budget(
    orig_lines: Sequence[str],
    max_tokens: int,
    marker: str = "\n... [clipped to budget]\n",
) -> tuple[str, int, bool]:
    """Line-wise then UTF-8-byte-safe clip returning ``(text, kept_line_count, last_mid_clipped)``."""
    full_text = "\n".join(orig_lines)
    if estimate_tokens(full_text) <= max_tokens:
        return full_text, len(orig_lines), False
    max_total_bytes = max(0, max_tokens * 4 + (2 if (max_tokens % 2 == 0) else 1))
    marker_bytes = len(marker.encode("utf-8"))
    if max_total_bytes <= marker_bytes:
        out = _clip_utf8_bytes(full_text, max_total_bytes)
        while out and estimate_tokens(out) > max_tokens:
            out = _clip_utf8_bytes(out, len(out.encode("utf-8")) - 1)
        out_lns = split_source_lines(out) if out else ()
        return out, len(out_lns), bool(out_lns)
    body_cap = max_total_bytes - marker_bytes
    while True:
        clipped_lines: list[str] = []
        used_b = 0
        mid_clipped = False
        for ln in orig_lines:
            ln_b = len(ln.encode("utf-8"))
            sep_b = 1 if clipped_lines else 0
            if used_b + sep_b + ln_b > body_cap:
                if not clipped_lines:
                    part = _clip_utf8_bytes(ln, body_cap).rstrip()
                    if part:
                        clipped_lines.append(part)
                        mid_clipped = True
                break
            clipped_lines.append(ln)
            used_b += sep_b + ln_b
        out = "\n".join(clipped_lines) + marker
        if estimate_tokens(out) <= max_tokens or body_cap <= 0:
            return out, len(clipped_lines), mid_clipped
        body_cap = max(0, body_cap - 4)


def _clip_text_to_token_budget(
    text: str,
    max_tokens: int,
    marker: str = "\n... [clipped to budget]\n",
) -> str:
    """Line-wise then UTF-8-byte-safe clip guaranteeing ``estimate_tokens(out) <= max_tokens``."""
    if estimate_tokens(text) <= max_tokens:
        return text
    clipped, _, _ = _clip_lines_to_token_budget(split_source_lines(text), max_tokens, marker=marker)
    return clipped


def _settle_packet_footer(
    head_body: str,
    *,
    raw_total: int,
    budget_tokens: int,
    is_trunc: bool,
    omitted_count: int,
    all_unparsed: bool,
) -> tuple[str, int, float, float]:
    """Settle exact packet footer token count without 2-cycle oscillation (`footer == estimate_tokens`)."""
    pt = estimate_tokens(head_body) + 40
    seen: set[int] = set()
    pkt_s = ""
    ratio = 1.0
    savings_pct = 0.0
    for _ in range(8):
        seen.add(pt)
        ratio = 0.0 if all_unparsed else (round(raw_total / max(1, pt), 2) if raw_total else 1.0)
        savings_pct = 0.0 if all_unparsed else (round(100.0 * (1.0 - pt / max(1, raw_total)), 1) if raw_total else 0.0)
        ftr = (
            f"\n# PRISM PACKET FOOTER | raw={raw_total:,} tok -> packet={pt:,} tok "
            f"({ratio:.2f}x, {savings_pct:.1f}% saved) | budget={budget_tokens:,} tok "
            f"| truncated={'yes' if is_trunc else 'no'} (omitted={omitted_count}) "
            f"| hydrate exact spans via prism_hydrate"
        )
        pkt_s = f"{head_body}\n{ftr}\n"
        counted = estimate_tokens(pkt_s)
        if counted == pt:
            return pkt_s, pt, ratio, savings_pct
        if counted in seen:
            # Resolve 2-cycle (e.g. 10.00x -> 9.88x changing footer width by 1 byte) cleanly at max(pt, counted)
            pt_fix = max(pt, counted)
            ratio = 0.0 if all_unparsed else (round(raw_total / max(1, pt_fix), 2) if raw_total else 1.0)
            savings_pct = 0.0 if all_unparsed else (round(100.0 * (1.0 - pt_fix / max(1, raw_total)), 1) if raw_total else 0.0)
            base_ftr = (
                f"\n# PRISM PACKET FOOTER | raw={raw_total:,} tok -> packet={pt_fix:,} tok "
                f"({ratio:.2f}x, {savings_pct:.1f}% saved) | budget={budget_tokens:,} tok "
                f"| truncated={'yes' if is_trunc else 'no'} (omitted={omitted_count}) "
                f"| hydrate exact spans via prism_hydrate"
            )
            for pad in range(0, 8):
                cand_s = f"{head_body}\n{base_ftr}{' ' * pad}\n"
                if estimate_tokens(cand_s) == pt_fix:
                    return cand_s, pt_fix, ratio, savings_pct
            return pkt_s, counted, ratio, savings_pct
        pt = counted
    final_tok = estimate_tokens(pkt_s)
    return pkt_s, final_tok, ratio, savings_pct


def _enforce_packet_mode_budget(
    out: dict[str, Any],
    budget_tokens: int,
    *,
    blind: bool = False,
    retry_ok_fn: Callable[[int], bool] | None = None,
    is_probe: bool = False,
) -> dict[str, Any]:
    """Enforce hard UTF-8 token ceiling ``estimate_tokens(out['packet']) <= budget_tokens`` on alternate modes."""
    grain_spans = out.pop("_grain_spans", None)
    voc_spans = out.pop("_voc_spans", None)
    block_spans = out.pop("_block_spans", None)
    placeholder_only = bool(out.pop("_placeholder_only", False))
    min_req = int(out.pop("_min_required_tokens", 0) or 0)
    pkt = out.get("packet")
    if not isinstance(pkt, str):
        return out
    raw_files = out.get("files", [])
    safe_files = [f"@F{i}" for i in range(len(raw_files))] if blind else raw_files

    def _framing_err(min_needed: int) -> dict[str, Any]:
        if is_probe:
            return {"ok": False}
        raw_req = max(budget_tokens + 1, min_req if min_req > 0 else min_needed)
        req_tok: int | None
        if retry_ok_fn is not None:
            req_tok = None
            if budget_tokens < MAX_BUDGET_TOKENS:
                hint = min(MAX_BUDGET_TOKENS, raw_req)
                if retry_ok_fn(hint):
                    if hint == budget_tokens + 1 or not retry_ok_fn(hint - 1):
                        req_tok = hint
                    else:
                        lo_f, hi_f = budget_tokens, hint - 1
                        while lo_f + 1 < hi_f:
                            mid_f = (lo_f + hi_f) // 2
                            if retry_ok_fn(mid_f):
                                hi_f = mid_f
                            else:
                                lo_f = mid_f
                        req_tok = hi_f
                elif hint < MAX_BUDGET_TOKENS:
                    lo_f = hint
                    hi_f = min(MAX_BUDGET_TOKENS, hint * 2)
                    hi_ok = retry_ok_fn(hi_f)
                    while not hi_ok and hi_f < MAX_BUDGET_TOKENS:
                        lo_f = hi_f
                        hi_f = min(MAX_BUDGET_TOKENS, hi_f * 2)
                        hi_ok = retry_ok_fn(hi_f)
                    if hi_ok:
                        while lo_f + 1 < hi_f:
                            mid_f = (lo_f + hi_f) // 2
                            if retry_ok_fn(mid_f):
                                hi_f = mid_f
                            else:
                                lo_f = mid_f
                        req_tok = hi_f
        else:
            req_tok = None if raw_req > MAX_BUDGET_TOKENS else raw_req
        infeasible = req_tok is None
        err_m: dict[str, Any] = {
            "ok": False,
            "error": (
                f"budget_tokens ({budget_tokens:,}) is too small to fit {out.get('mode', 'packet')} framing "
                + (
                    f"(exceeds MAX_BUDGET_TOKENS={MAX_BUDGET_TOKENS:,}). Shorten task/paths or split oversized lines."
                    if infeasible
                    else f"(need >= {req_tok:,} tokens). Increase budget_tokens or shorten task/paths."
                )
            ),
            "files": safe_files,
            "budget_tokens": budget_tokens,
        }
        if req_tok is not None:
            err_m["min_budget_tokens"] = req_tok
        return err_m

    cur_tok = estimate_tokens(pkt)
    mode_name = str(out.get("mode", ""))
    orig_lines = split_source_lines(pkt)
    if min_req <= 0 and mode_name == "granular" and grain_spans and grain_spans[0].get("body_idxs"):
        g_end = grain_spans[0]["body_idxs"][0] + 1
        if g_end <= len(orig_lines):
            min_req = min(cur_tok, estimate_tokens("\n".join(orig_lines[:g_end]) + "\n... [clipped to budget]\n"))
    if placeholder_only:
        return _framing_err(max(budget_tokens + 1, cur_tok))
    if mode_name == "granular" and grain_spans is not None and int(out.get("grains_included") or 0) > 0:
        if not any(sp["body_idxs"] for sp in grain_spans):
            return _framing_err(max(budget_tokens + 1, cur_tok))
    if cur_tok <= budget_tokens:
        out["packet_tokens"] = cur_tok
        return out
    if orig_lines and estimate_tokens(orig_lines[0] + "\n... [clipped to budget]\n") > budget_tokens:
        return _framing_err(max(budget_tokens + 1, cur_tok))
    clipped, kept_cnt, last_mid = _clip_lines_to_token_budget(orig_lines, budget_tokens)
    new_tok = estimate_tokens(clipped)
    if new_tok > budget_tokens or not clipped.strip():
        return _framing_err(max(budget_tokens + 1, cur_tok))
    clipped_lines = split_source_lines(clipped)[:kept_cnt]
    used_structured_span_check = False
    if mode_name == "granular" and grain_spans is not None:
        used_structured_span_check = True
        if int(out.get("grains_included") or 0) == 0:
            notice_idx = next(
                (i for i, ln in enumerate(orig_lines) if ln == "(No matching granular micro-spans found.)"),
                -1,
            )
            if notice_idx < 0 or notice_idx >= kept_cnt or (last_mid and notice_idx == kept_cnt - 1):
                return _framing_err(max(budget_tokens + 1, cur_tok))
        surv_grains = [
            sp
            for sp in grain_spans
            if sp["hdr_idx"] < kept_cnt
            and any(
                bi < kept_cnt and (not last_mid or bi < kept_cnt - 1 or (bi < len(clipped_lines) and bool(clipped_lines[bi].strip())))
                for bi in sp["body_idxs"]
            )
        ]
        if int(out.get("grains_included") or 0) > 0 and not surv_grains:
            return _framing_err(max(budget_tokens + 1, cur_tok))
        out["grains_included"] = len(surv_grains)
        out["files_hit"] = sorted({sp["path"] for sp in surv_grains})
    elif mode_name == "vocoder" and voc_spans is not None:
        used_structured_span_check = True
        orig_excited = int(out.get("excited_full") or 0) + int(out.get("excited_stub") or 0)
        if orig_excited == 0:
            notice_idx = next(
                (i for i, ln in enumerate(orig_lines) if ln == "(No carrier symbols excited by modulator.)"),
                -1,
            )
            if notice_idx < 0 or notice_idx >= kept_cnt or (last_mid and notice_idx == kept_cnt - 1):
                return _framing_err(max(budget_tokens + 1, cur_tok))
        surv_voc = [
            sp
            for sp in voc_spans
            if sp["hdr_idx"] < kept_cnt
            and (
                (sp["tier"] == "stub" and not sp.get("is_addr_only") and (not last_mid or sp["hdr_idx"] < kept_cnt - 1))
                or (
                    sp["tier"] == "full"
                    and any(
                        bi < kept_cnt and (not last_mid or bi < kept_cnt - 1 or (bi < len(clipped_lines) and bool(clipped_lines[bi].strip())))
                        for bi in sp["body_idxs"]
                    )
                )
            )
        ]
        if orig_excited > 0 and not surv_voc:
            return _framing_err(max(budget_tokens + 1, cur_tok))
        out["excited_full"] = sum(1 for sp in surv_voc if sp["tier"] == "full")
        out["excited_stub"] = sum(1 for sp in surv_voc if sp["tier"] == "stub")
        if isinstance(out.get("top_resonances"), list):
            surv_r = {sp["res_idx"] for sp in surv_voc if sp["res_idx"] >= 0}
            out["top_resonances"] = [r for i, r in enumerate(out["top_resonances"]) if i in surv_r]
    elif mode_name in ("mid_side", "ambisonic") and block_spans is not None:
        used_structured_span_check = True
        if not block_spans:
            return _framing_err(max(budget_tokens + 1, cur_tok))
        surv_blks = [
            sp
            for sp in block_spans
            if sp["hdr_idx"] < kept_cnt
            and (
                (sp["is_single_line"] and (not last_mid or sp["hdr_idx"] < kept_cnt - 1))
                or (
                    not sp["is_single_line"]
                    and any(
                        ci < kept_cnt and (not last_mid or ci < kept_cnt - 1 or (ci < len(clipped_lines) and bool(clipped_lines[ci].strip())))
                        for ci in sp["content_idxs"]
                    )
                )
            )
        ]
        if not surv_blks:
            return _framing_err(max(budget_tokens + 1, cur_tok))
        if mode_name == "mid_side":
            mid_lns = [
                clipped_lines[i]
                for sp in surv_blks
                if sp["channel"] == "mid"
                for i in range(sp["start_idx"], min(sp["end_idx"], len(clipped_lines)))
            ]
            side_lns = [
                clipped_lines[i]
                for sp in surv_blks
                if sp["channel"] == "side"
                for i in range(sp["start_idx"], min(sp["end_idx"], len(clipped_lines)))
            ]
            m_t = estimate_tokens("\n".join(mid_lns)) if mid_lns else 0
            s_t = estimate_tokens("\n".join(side_lns)) if side_lns else 0
            out["mid_tokens"] = m_t
            out["side_tokens"] = s_t
            out["stereo_width"] = round(s_t / max(1, m_t + s_t), 3)
        elif mode_name == "ambisonic":
            ch_toks: dict[str, int] = {"W": 0, "X": 0, "Y": 0, "Z": 0}
            for ch_k in ("W", "X", "Y", "Z"):
                ch_lns = [
                    clipped_lines[i]
                    for sp in surv_blks
                    if sp["channel"] == ch_k
                    for i in range(sp["start_idx"], min(sp["end_idx"], len(clipped_lines)))
                ]
                ch_toks[ch_k] = estimate_tokens("\n".join(ch_lns)) if ch_lns else 0
            out["channel_tokens"] = ch_toks
    if not used_structured_span_check:
        body_kept = [
            ln
            for ln in clipped_lines[1:]
            if ln.strip() and (ln.startswith("# VOCODER [") or not ln.startswith("# "))
        ]
        if len(orig_lines) >= 2 and not body_kept:
            return _framing_err(max(budget_tokens + 1, cur_tok))
    raw_tok = int(out.get("raw_tokens") or 0)
    out["packet"] = clipped
    out["packet_tokens"] = new_tok
    out["truncated"] = True
    out["compression_ratio"] = round(raw_tok / max(1, new_tok), 2) if raw_tok else 1.0
    out["savings_pct"] = round(100.0 * (1.0 - new_tok / max(1, raw_tok)), 1) if raw_tok else 0.0
    return out


_BLIND_PATH_KEYED_DICTS: frozenset[str] = frozenset(
    {"per_file_gr_db", "per_file_raw_tokens", "asymmetric_motifs", "resolved_paths"}
)
_BLIND_SYM_VALUE_KEYS: frozenset[str] = frozenset(
    {"top_resonances", "ring_diff_untested", "ring_diff_covered", "shared_motifs"}
)
_BLIND_SKIP_VALUE_KEYS: frozenset[str] = frozenset(
    {"blind_file_map", "blind_ident_map", "packet", "skeleton", "task", "mode", "carrier_mode", "preset", "error"}
)


def _scrub_blind_payload(
    payload: dict[str, Any],
    *,
    files: Sequence[str],
    event_labels: Mapping[str, str],
    all_events: Sequence[SkeletonEvent],
) -> dict[str, Any]:
    """Scrub real paths and symbol names from blind-mode metadata payloads without mutating schema keys."""
    bfm = payload.get("blind_file_map")
    if not isinstance(bfm, dict) or not bfm:
        bfm = {f"@F{i}": event_labels.get(lbl, lbl) for i, lbl in enumerate(files)}
        payload = {**payload, "blind": True, "blind_file_map": bfm}
    else:
        payload = {**payload, "blind": True}
    rev: dict[str, str] = {}
    for alias, ev_l in bfm.items():
        rev[str(ev_l)] = str(alias)
    for idx_f, lbl in enumerate(files):
        ev_l = event_labels.get(lbl, lbl)
        al = rev.get(ev_l, f"@F{idx_f}")
        rev.setdefault(ev_l, al)
        rev[lbl] = al
    ev_rev: dict[str, str] = {}
    sym_rev: dict[str, str] = {}
    for ev_o in all_events:
        al = rev.get(ev_o.path)
        if al:
            ev_rev[ev_o.event_id] = f"{al}:L{ev_o.start_line}-L{ev_o.end_line}"
        nm = getattr(ev_o, "name", "")
        if isinstance(nm, str) and nm and nm not in sym_rev:
            sym_rev[nm] = f"@S{len(sym_rev)}"

    def _map_str(val: str, *, scrub_syms: bool = False) -> str:
        if val in rev:
            return rev[val]
        if val in ev_rev:
            return ev_rev[val]
        if "::" in val:
            p_part, _ = val.split("::", 1)
            if p_part in rev:
                return f"{rev[p_part]}:L?"
        if scrub_syms and val in sym_rev:
            return sym_rev[val]
        return val

    def _walk(obj: Any, *, scrub_syms: bool = False, map_keys: bool = False) -> Any:
        if isinstance(obj, str):
            return _map_str(obj, scrub_syms=scrub_syms)
        if isinstance(obj, list):
            return [_walk(x, scrub_syms=scrub_syms) for x in obj]
        if isinstance(obj, tuple):
            return [_walk(x, scrub_syms=scrub_syms) for x in obj]
        if isinstance(obj, dict):
            out_d: dict[Any, Any] = {}
            for k, v in obj.items():
                nk = _map_str(k, scrub_syms=scrub_syms) if (map_keys and isinstance(k, str)) else k
                if k in _BLIND_SKIP_VALUE_KEYS:
                    out_d[nk] = v
                else:
                    out_d[nk] = _walk(
                        v,
                        scrub_syms=(scrub_syms or (k in _BLIND_SYM_VALUE_KEYS)),
                        map_keys=(k in _BLIND_PATH_KEYED_DICTS),
                    )
            return out_d
        return obj

    return _walk(payload)


# Structured line provenance: (text, kind, owner, orig_lineno, was_midline_clipped)
_TaggedLine = tuple[str, str, str, int, bool]


def _stripped_blind_raw_lines(
    raw_lines: Sequence[str],
    path: str,
    *,
    full_source: str | None = None,
    start_line: int = 1,
) -> set[int]:
    """Return 1-based line numbers in ``raw_lines`` stripped by blind mode (docstrings & comment-only lines)."""
    stripped: set[int] = set()
    ext = Path(path).suffix.lower() if path else ""
    src = "\n".join(raw_lines)
    if ext in (".py", ".pyi", ".pyw"):
        import io
        import textwrap
        import tokenize

        def _py_tok_stripped(src_text: str) -> tuple[set[int], bool]:
            try:
                toks = list(tokenize.generate_tokens(io.StringIO(src_text).readline))
            except (tokenize.TokenError, IndentationError, SyntaxError):
                return set(), False
            # Mirror blind_prime._alpha_normalize_python docstring token detection 1-to-1
            doc_tok_idxs: set[int] = set()
            prev_sig = tokenize.INDENT
            prev_str = ""
            n_t = len(toks)
            idx_t = 0
            while idx_t < n_t:
                tk = toks[idx_t]
                tt, ts = tk.type, tk.string
                if tt in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT, tokenize.ENCODING):
                    idx_t += 1
                    continue
                at_doc = (prev_sig == tokenize.INDENT) or (prev_sig == tokenize.OP and prev_str == ":")
                if at_doc and (tt == tokenize.STRING or (tt == tokenize.OP and ts == "(")):
                    j = idx_t
                    hits: list[int] = []
                    paren_hits: list[int] = []
                    pdepth = 0
                    ok_doc = True
                    while j < n_t:
                        tj = toks[j]
                        if tj.type in (tokenize.NL, tokenize.COMMENT):
                            j += 1
                            continue
                        if tj.type == tokenize.STRING:
                            hits.append(j)
                            j += 1
                            continue
                        if tj.type == tokenize.OP and tj.string == "(":
                            pdepth += 1
                            paren_hits.append(j)
                            j += 1
                            continue
                        if tj.type == tokenize.OP and tj.string == ")" and pdepth > 0:
                            pdepth -= 1
                            paren_hits.append(j)
                            j += 1
                            continue
                        if pdepth == 0 and tj.type in (tokenize.NEWLINE, tokenize.ENDMARKER, tokenize.DEDENT):
                            break
                        ok_doc = False
                        break
                    if ok_doc and hits and pdepth == 0:
                        doc_tok_idxs.update(hits)
                        doc_tok_idxs.update(paren_hits)
                        prev_sig = tokenize.STRING
                        prev_str = ""
                        idx_t = j
                        continue
                prev_sig = tt
                prev_str = ts
                idx_t += 1

            doc_lns: set[int] = set()
            comment_lns: set[int] = set()
            exec_lns: set[int] = set()
            for idx_k, tk in enumerate(toks):
                tt = tk.type
                if tt == tokenize.COMMENT:
                    comment_lns.add(tk.start[0])
                elif idx_k in doc_tok_idxs:
                    for ln_no in range(tk.start[0], tk.end[0] + 1):
                        doc_lns.add(ln_no)
                elif tt not in (
                    tokenize.NL,
                    tokenize.NEWLINE,
                    tokenize.INDENT,
                    tokenize.DEDENT,
                    tokenize.ENDMARKER,
                    tokenize.ENCODING,
                ):
                    for ln_no in range(tk.start[0], tk.end[0] + 1):
                        exec_lns.add(ln_no)
            return (doc_lns | comment_lns) - exec_lns, True

        loc_st, tok_ok = _py_tok_stripped(src)
        if tok_ok:
            return loc_st
        loc_st_d, tok_ok_d = _py_tok_stripped(textwrap.dedent(src))
        if tok_ok_d:
            return loc_st_d
        if full_source is not None:
            file_st, tok_ok_f = _py_tok_stripped(full_source)
            if tok_ok_f:
                base_off = max(0, start_line - 1)
                return {ln - base_off for ln in file_st if base_off < ln <= base_off + len(raw_lines)}
        # Fallback matching blind_prime._alpha_normalize_generic(..., python_fallback=True)
        _py_fb_rx = re.compile(
            r"(?P<comment>#[^\n]*)"
            r'|(?P<docstring>"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\')'
            r"|(?P<string>[rRuUbBfF]{0,2}(?:\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'))"
            r"|(?P<ws>\s+)"
            r"|(?P<code>[^\s\"'#]+|[\"'#])"
        )
        fb_strip: set[int] = set()
        fb_exec: set[int] = set()
        cur_ln = 1
        for m in _py_fb_rx.finditer(src):
            txt_m = m.group(0)
            n_nl = txt_m.count("\n")
            kind = m.lastgroup
            if kind in ("comment", "docstring"):
                for ln_no in range(cur_ln, cur_ln + n_nl + 1):
                    fb_strip.add(ln_no)
            elif kind in ("string", "code"):
                for ln_no in range(cur_ln, cur_ln + n_nl + 1):
                    fb_exec.add(ln_no)
            cur_ln += n_nl
        return fb_strip - fb_exec
    in_block = False
    for idx_l, rln in enumerate(raw_lines, start=1):
        st = rln.strip()
        if in_block:
            end_i = st.find("*/")
            if end_i < 0:
                stripped.add(idx_l)
            else:
                in_block = False
                if not st[end_i + 2 :].strip():
                    stripped.add(idx_l)
            continue
        if st.startswith("//"):
            stripped.add(idx_l)
        elif st.startswith("/*"):
            end_i = st.find("*/", 2)
            if end_i < 0:
                stripped.add(idx_l)
                in_block = True
            elif not st[end_i + 2 :].strip():
                stripped.add(idx_l)
    return stripped


def _py_blind_comment_doc_edits(src_text: str) -> list[tuple[int, int, str]] | None:
    """Return blind-mode Python comment & docstring span edits via stdlib ``tokenize``."""
    import io
    import tokenize

    try:
        toks = list(tokenize.generate_tokens(io.StringIO(src_text).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    lines_ke = io.StringIO(src_text).readlines()
    line_offs: list[int] = []
    acc = 0
    for ln_k in lines_ke:
        line_offs.append(acc)
        acc += len(ln_k)

    def _to_off(pos: tuple[int, int]) -> int:
        r, c = pos
        if r <= 0:
            return 0
        if r > len(line_offs):
            return len(src_text)
        return line_offs[r - 1] + c

    doc_str_idxs: set[int] = set()
    prev_sig = tokenize.INDENT
    prev_str = ""
    n_t = len(toks)
    idx_t = 0
    while idx_t < n_t:
        tk = toks[idx_t]
        tt, ts = tk.type, tk.string
        if tt in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT, tokenize.ENCODING):
            idx_t += 1
            continue
        at_doc = (prev_sig == tokenize.INDENT) or (prev_sig == tokenize.OP and prev_str == ":")
        if at_doc and (tt == tokenize.STRING or (tt == tokenize.OP and ts == "(")):
            j = idx_t
            hits: list[int] = []
            pdepth = 0
            ok_doc = True
            while j < n_t:
                tj = toks[j]
                if tj.type in (tokenize.NL, tokenize.COMMENT):
                    j += 1
                    continue
                if tj.type == tokenize.STRING:
                    hits.append(j)
                    j += 1
                    continue
                if tj.type == tokenize.OP and tj.string == "(":
                    pdepth += 1
                    j += 1
                    continue
                if tj.type == tokenize.OP and tj.string == ")" and pdepth > 0:
                    pdepth -= 1
                    j += 1
                    continue
                if pdepth == 0 and tj.type in (tokenize.NEWLINE, tokenize.ENDMARKER, tokenize.DEDENT):
                    break
                ok_doc = False
                break
            if ok_doc and hits and pdepth == 0:
                doc_str_idxs.update(hits)
                prev_sig = tokenize.STRING
                prev_str = ""
                idx_t = j
                continue
        prev_sig = tt
        prev_str = ts
        idx_t += 1

    edits_py: list[tuple[int, int, str]] = []
    for idx_k, tk in enumerate(toks):
        if tk.type == tokenize.COMMENT:
            edits_py.append((_to_off(tk.start), _to_off(tk.end), ""))
        elif idx_k in doc_str_idxs:
            edits_py.append((_to_off(tk.start), _to_off(tk.end), '""'))
    return edits_py


def _generic_blind_comment_edits(src_text: str, path: str) -> list[tuple[int, int, str]]:
    """Return blind-mode multiline comment span edits mirroring ``prism.blind_prime``."""
    from prism._comments import comment_and_string
    from prism.blind_prime import (
        _GENERIC_LEX_RX,
        _JS_LEX_RX,
        _JS_LIKE_SUFFIXES,
        _PROSE_LEX_RX,
        _PROSE_SUFFIXES,
        _other_lex_rx,
        _with_other_letters,
    )

    ext = Path(path).suffix.lower() if path else ""
    other = comment_and_string(path, src_text)
    if other is not None:
        lex_rx = _other_lex_rx(*other)
    elif ext in _PROSE_SUFFIXES:
        lex_rx = _PROSE_LEX_RX
    elif ext in _JS_LIKE_SUFFIXES:
        lex_rx = _JS_LEX_RX
    else:
        lex_rx = _GENERIC_LEX_RX
    if not src_text.isascii():
        lex_rx = _with_other_letters(lex_rx)
    gen_edits: list[tuple[int, int, str]] = []
    for m in lex_rx.finditer(src_text):
        if m.lastgroup in ("block_comment", "line_comment"):
            gen_edits.append((m.start(), m.end(), "\n" if "\n" in m.group(0) else ""))
    return gen_edits


def _select_blind_strip_edits(
    raw_lines: Sequence[str],
    path: str,
    *,
    full_source: str | None = None,
    start_line: int = 1,
) -> tuple[str, list[tuple[int, int, str]], int, int]:
    """Return ``(src_text, edits, slice_start, slice_len)`` mirroring ``prism.blind_prime`` stripping."""
    src = "\n".join(raw_lines)
    ext = Path(path).suffix.lower() if path else ""
    n_raw = len(raw_lines)
    if ext in (".py", ".pyi", ".pyw"):
        import textwrap

        ed = _py_blind_comment_doc_edits(src)
        if ed is not None:
            return src, ed, 0, n_raw
        ded = textwrap.dedent(src)
        ed_d = _py_blind_comment_doc_edits(ded)
        if ed_d is not None:
            return ded, ed_d, 0, n_raw
        if full_source is not None:
            ed_f = _py_blind_comment_doc_edits(full_source)
            if ed_f is not None:
                base_o = max(0, start_line - 1)
                if base_o + n_raw <= len(full_source.split("\n")):
                    return full_source, ed_f, base_o, n_raw
        from prism.blind_prime import _PY_FALLBACK_LEX_RX

        fb_edits = [
            (m.start(), m.end(), "")
            for m in _PY_FALLBACK_LEX_RX.finditer(src)
            if m.lastgroup in ("line_comment", "docstring")
        ]
        return src, fb_edits, 0, n_raw

    return src, _generic_blind_comment_edits(src, path), 0, n_raw


def _strip_blind_comments_and_docstrings(
    raw_lines: Sequence[str],
    path: str,
    *,
    full_source: str | None = None,
    start_line: int = 1,
) -> list[str]:
    """Strip blind-mode comments & docstrings across an entire event/file while keeping 1-to-1 line count."""
    if not raw_lines:
        return []
    src_text, edits, base_o, n_raw = _select_blind_strip_edits(
        raw_lines, path, full_source=full_source, start_line=start_line
    )
    if not edits:
        lns = src_text.split("\n")
    else:
        chunks: list[str] = []
        cursor = 0
        for s_off, e_off, _ in sorted(edits, key=lambda e: e[0]):
            if s_off < cursor:
                continue
            chunks.append(src_text[cursor:s_off])
            kept_seps = "".join(ch for ch in src_text[s_off:e_off] if ch in "\n\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")
            chunks.append(f" {kept_seps} " if kept_seps else " ")
            cursor = e_off
        chunks.append(src_text[cursor:])
        lns = "".join(chunks).split("\n")
    return lns[base_o : base_o + n_raw]


def _blind_line_seg_sub_map(
    raw_lines: Sequence[str],
    path: str,
    *,
    full_source: str | None = None,
    start_line: int = 1,
) -> list[dict[int, list[tuple[int, str]]]]:
    """Map each 1-based physical line and U+2028/U+2029 segment to exact ``(rendered_frag_idx, kept_code)`` pairs."""
    if not raw_lines:
        return []
    src_text, edits, base_o, n_raw = _select_blind_strip_edits(
        raw_lines, path, full_source=full_source, start_line=start_line
    )
    split_other = frozenset("\r")
    split_ls = frozenset("\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")
    out_lines: list[dict[int, list[tuple[int, str]]]] = []
    cur_line_map: dict[int, list[tuple[int, str]]] = {}
    r_idx = 0
    seg_idx = 0
    cur_has_non_ws = False
    cur_seg_chunks: dict[int, list[str]] = {}

    def _flush_sub() -> None:
        nonlocal r_idx, cur_has_non_ws, cur_seg_chunks
        if cur_has_non_ws:
            for s_k, chs in cur_seg_chunks.items():
                txt_s = "".join(chs)
                if txt_s.strip():
                    cur_line_map.setdefault(s_k, []).append((r_idx, txt_s))
            r_idx += 1
        cur_has_non_ws = False
        cur_seg_chunks = {}

    def _finish_line() -> None:
        nonlocal cur_line_map, r_idx, seg_idx
        _flush_sub()
        out_lines.append(cur_line_map)
        cur_line_map = {}
        r_idx = 0
        seg_idx = 0

    def _feed_kept(chunk: str) -> None:
        nonlocal seg_idx, cur_has_non_ws
        for ch in chunk:
            if ch == "\n":
                _finish_line()
            elif ch in split_ls:
                _flush_sub()
                seg_idx += 1
            elif ch in split_other:
                _flush_sub()
            else:
                if not ch.isspace():
                    cur_has_non_ws = True
                cur_seg_chunks.setdefault(seg_idx, []).append(ch)

    cursor = 0
    for s_off, e_off, _ in sorted(edits, key=lambda e: e[0]):
        if s_off < cursor:
            continue
        if s_off > cursor:
            _feed_kept(src_text[cursor:s_off])
        span = src_text[s_off:e_off]
        if "\n" in span:
            for ch in span:
                if ch == "\n":
                    _finish_line()
                elif ch in split_ls:
                    seg_idx += 1
        else:
            for ch in span:
                if ch in split_ls:
                    seg_idx += 1
            if cur_has_non_ws:
                cur_seg_chunks.setdefault(seg_idx, []).append(" ")
        cursor = e_off
    if cursor < len(src_text):
        _feed_kept(src_text[cursor:])
    _finish_line()
    return out_lines[base_o : base_o + n_raw]


def _simulate_blind_line_map(
    raw_lines: Sequence[str],
    path: str,
    py_stripped_lns: set[int] | None = None,
) -> list[int] | None:
    """Compute exact 1-based raw line provenance per blind output line by mirroring blind_prime's span edits."""
    if not raw_lines:
        return []
    src = "\n".join(raw_lines)
    ext = Path(path).suffix.lower() if path else ""

    def _apply_edits_to_line_map(
        src_text: str,
        edits: Sequence[tuple[int, int, str]],
        doc_only_lns: set[int],
    ) -> list[int]:
        # Build char-index -> 1-based line number lookup via newline offsets
        line_starts: list[int] = [0]
        for idx_c, ch in enumerate(src_text):
            if ch == "\n":
                line_starts.append(idx_c + 1)

        def _line_at(pos: int) -> int:
            lo, hi = 0, len(line_starts) - 1
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if line_starts[mid] <= pos:
                    lo = mid
                else:
                    hi = mid - 1
            return lo + 1

        sim_lines: list[tuple[str, int]] = []
        cur_txt: list[str] = []
        cur_exec_ln = 0

        def _flush() -> None:
            nonlocal cur_txt, cur_exec_ln
            raw_ln = "".join(cur_txt)
            if not raw_ln:
                sub_lns = [""]
            else:
                sub_lns = raw_ln.splitlines()
                if not sub_lns or raw_ln[-1] in "\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029":
                    sub_lns.append("")
            for sub in sub_lns:
                s_clean = sub.rstrip()
                sim_lines.append((s_clean, cur_exec_ln if s_clean else 0))
            cur_txt = []
            cur_exec_ln = 0

        def _emit_kept(s_pos: int, e_pos: int) -> None:
            nonlocal cur_exec_ln
            if s_pos >= e_pos:
                return
            chunk = src_text[s_pos:e_pos]
            orig_ln = _line_at(s_pos)
            parts = chunk.split("\n")
            for p_i, part in enumerate(parts):
                if p_i > 0:
                    _flush()
                    orig_ln += 1
                if part:
                    cur_txt.append(part)
                    if cur_exec_ln == 0 and part.strip() and orig_ln not in doc_only_lns:
                        cur_exec_ln = orig_ln

        cursor = 0
        for s_off, e_off, rep in sorted(edits, key=lambda e: e[0]):
            if s_off < cursor:
                continue
            _emit_kept(cursor, s_off)
            if rep:
                rep_parts = rep.split("\n")
                for rp_i, rp in enumerate(rep_parts):
                    if rp_i > 0:
                        _flush()
                    if rp:
                        cur_txt.append(rp)
            cursor = e_off
        _emit_kept(cursor, len(src_text))
        _flush()

        # Mirror `re.sub(r"\n{3,}", "\n\n", "\n".join(cleaned_lines)).strip("\n")` 1-to-1
        start_i = 0
        end_i = len(sim_lines)
        while start_i < end_i and sim_lines[start_i][0] == "":
            start_i += 1
        while end_i > start_i and sim_lines[end_i - 1][0] == "":
            end_i -= 1
        collapsed: list[int] = []
        prev_blank = False
        for txt_l, ln_m in sim_lines[start_i:end_i]:
            if txt_l == "":
                if prev_blank:
                    continue
                prev_blank = True
                collapsed.append(0)
            else:
                prev_blank = False
                collapsed.append(ln_m)
        return collapsed

    if ext in (".py", ".pyi", ".pyw"):
        import textwrap

        py_doc_only = py_stripped_lns if py_stripped_lns is not None else set()
        ed = _py_blind_comment_doc_edits(src)
        if ed is not None:
            return _apply_edits_to_line_map(src, ed, py_doc_only)
        ded = textwrap.dedent(src)
        ed_d = _py_blind_comment_doc_edits(ded)
        if ed_d is not None:
            return _apply_edits_to_line_map(ded, ed_d, py_doc_only)
        from prism.blind_prime import _PY_FALLBACK_LEX_RX

        fb_edits: list[tuple[int, int, str]] = []
        for m in _PY_FALLBACK_LEX_RX.finditer(src):
            k = m.lastgroup
            if k == "line_comment":
                fb_edits.append((m.start(), m.end(), ""))
            elif k == "docstring":
                fb_edits.append((m.start(), m.end(), '""'))
        return _apply_edits_to_line_map(src, fb_edits, set())

    # All non-Python comments are stripped as explicit edits, so any kept non-whitespace text is executable code
    return _apply_edits_to_line_map(src, _generic_blind_comment_edits(src, path), set())


def _map_blind_lines_to_raw(
    raw_lines: Sequence[str],
    blind_lines: Sequence[str],
    *,
    path: str,
    leaf: str,
    fn_idx: int,
    full_source: str | None = None,
    start_line: int = 1,
) -> list[int]:
    """Map each alpha-normalized blind line back to its 1-based line number inside ``raw_lines``."""
    if not blind_lines:
        return []
    stripped_lns = _stripped_blind_raw_lines(raw_lines, path, full_source=full_source, start_line=start_line)
    sim_map = _simulate_blind_line_map(raw_lines, path, stripped_lns)
    if sim_map is not None and len(sim_map) == len(blind_lines):
        return sim_map
    if len(blind_lines) == len(raw_lines):
        return [
            i + 1 if (bln.strip() and bln.strip() != '""' and (i + 1) not in stripped_lns) else 0
            for i, bln in enumerate(blind_lines)
        ]
    from prism.blind_prime import alpha_normalize_source

    unstripped = alpha_normalize_source(
        "\n".join(raw_lines),
        path=path,
        defined_names=(leaf,),
        strip_comments=False,
        strip_docstrings=False,
        fn_start_index=fn_idx,
    ).blind_source
    u_lines = split_source_lines(unstripped)
    out: list[int] = []
    cursor = 0
    n_u = len(u_lines)
    for bln in blind_lines:
        if not bln.strip() or bln.strip() == '""':
            out.append(0)
            continue
        matched = 0
        for k in range(cursor, n_u):
            if (k + 1) in stripped_lns:
                continue
            uk = u_lines[k].rstrip()
            if uk == bln or (uk.startswith(bln) and uk[len(bln) :].lstrip().startswith(("#", "//", "/*"))):
                matched = k + 1
                cursor = k + 1
                break
        if matched == 0:
            while cursor < len(raw_lines) and (cursor + 1) in stripped_lns:
                cursor += 1
            if cursor < len(raw_lines):
                matched = cursor + 1
                cursor += 1
        out.append(matched)
    return out


def _build_tagged_skeleton_lines(
    compressed: CompressedSkeleton,
    sources_by_path: Mapping[str, str],
    rendered_skel: str,
    *,
    collapse_gaps: bool = False,
    all_events_by_path: Mapping[str, Sequence[SkeletonEvent | CompressedEvent]] | None = None,
    position_independent: bool = False,
    blind: bool = False,
    blind_path_order: Sequence[str] | None = None,
    call_edges: Mapping[str, Sequence[str]] | None = None,
    branch_guards: Mapping[str, Sequence[tuple[int, str]]] | None = None,
) -> list[_TaggedLine]:
    """Emit structured provenance lines matching ``render_skeleton`` line-for-line."""
    skel_lines = split_source_lines(rendered_skel)
    hdr_line = skel_lines[0] if skel_lines else ""
    tagged: list[_TaggedLine] = [(hdr_line, "skel_hdr", "", 0, False)] if hdr_line else []

    if blind:
        from prism.blind_prime import _symbol_leaf_name, alpha_normalize_signature, alpha_normalize_source

        path_to_alias: dict[str, str] = {}

        def _alias_for(p_key: str) -> str:
            existing = path_to_alias.get(p_key)
            if existing is not None:
                return existing
            al = f"@F{len(path_to_alias)}"
            path_to_alias[p_key] = al
            return al

        if blind_path_order:
            for p_ord in blind_path_order:
                _alias_for(p_ord)

        lines_cache = {p: split_source_lines(s) for p, s in sources_by_path.items()}
        last_path: str | None = None
        per_file_fn_idx: dict[str, int] = {}
        for ce in compressed.events:
            ev = ce.event
            al = _alias_for(ev.path)
            if ev.path != last_path:
                ext = Path(ev.path).suffix.lower() or "text"
                tagged.append((f"## {al} ({ext})", "file_hdr", ev.path, 0, False))
                last_path = ev.path
            loc = f"L{ev.start_line}-L{ev.end_line}"
            leaf = _symbol_leaf_name(ev.event_id)
            fn_idx = per_file_fn_idx.get(ev.path, 0)
            if ev.kind in ("func", "async_func", "method", "class"):
                per_file_fn_idx[ev.path] = fn_idx + 1
            if ce.mode == "full" and ev.path in sources_by_path:
                raw_ev_lines = lines_cache[ev.path][ev.start_line - 1 : ev.end_line]
                norm = alpha_normalize_source(
                    "\n".join(raw_ev_lines), path=ev.path, defined_names=(leaf,), fn_start_index=fn_idx
                )
                blind_lns = split_source_lines(norm.blind_source) if norm.blind_source else ("",)
                orig_lns = _map_blind_lines_to_raw(
                    raw_ev_lines,
                    blind_lns,
                    path=ev.path,
                    leaf=leaf,
                    fn_idx=fn_idx,
                    full_source=sources_by_path.get(ev.path),
                    start_line=ev.start_line,
                )
                tagged.append(("", "sep", ev.event_id, 0, False))
                tagged.append((f"[{ev.band}:full] {loc}", "event_hdr", ev.event_id, 0, False))
                for bln, oln in zip(blind_lns, orig_lns):
                    tagged.append((bln, "event_body", ev.event_id, oln, False))
            elif ce.mode == "stub":
                blind_sig = alpha_normalize_signature(ev.signature, path=ev.path, symbol_name=leaf, fn_start_index=fn_idx)
                ln_s = f"[{ev.band}:stub]: {blind_sig}" if position_independent else f"[{ev.band}:stub] {loc}: {blind_sig}"
                tagged.append((ln_s, "event_hdr", ev.event_id, 0, False))
            else:
                ln_s = f"[{ev.band}:addr]" if position_independent else f"[{ev.band}:addr] {loc}"
                tagged.append((ln_s, "event_hdr", ev.event_id, 0, False))
        return tagged

    lines_by_path: dict[str, tuple[str, ...]] = (
        {p: split_source_lines(s) for p, s in sources_by_path.items()}
        if any(ce.mode == "full" for ce in compressed.events)
        else {}
    )
    kind_by_id: dict[str, str] | None = None
    line_by_id: dict[str, int] | None = None
    short_path_by_path: dict[str, str] | None = None
    if call_edges:
        kind_by_id = {ce.event.event_id: ce.event.kind for ce in compressed.events}
        line_by_id = {ce.event.event_id: ce.event.start_line for ce in compressed.events}
        known_p: set[str] = {ce.event.path for ce in compressed.events} | set(sources_by_path.keys())
        if all_events_by_path:
            for p_k, evs_k in all_events_by_path.items():
                known_p.add(p_k)
                for e_k in evs_k:
                    ev_o = e_k.event if isinstance(e_k, CompressedEvent) else e_k
                    kind_by_id.setdefault(ev_o.event_id, ev_o.kind)
                    line_by_id.setdefault(ev_o.event_id, ev_o.start_line)
                    known_p.add(ev_o.path)
        for tgts in call_edges.values():
            for tgt in tgts:
                tp, sep, _ = tgt.partition("::")
                if sep and tp:
                    known_p.add(tp)
        short_path_by_path = _build_short_path_labels(known_p)

    by_path: dict[str, list[CompressedEvent]] = {}
    for ce in compressed.events:
        by_path.setdefault(ce.event.path, []).append(ce)
    visible: set[str] = {ce.event.event_id for ce in compressed.events}
    lead: dict[str, list[str]] = {}
    trail: dict[str, list[str]] = {}
    orphan: list[tuple[str, list[str]]] = []
    if collapse_gaps:
        universe: dict[str, list[SkeletonEvent | CompressedEvent]] = {p: list(v) for p, v in by_path.items()}
        for p, evs in (all_events_by_path or {}).items():
            universe.setdefault(p, []).extend(evs)
        if all_events_by_path:
            present_addr: dict[str, CompressedEvent] = {}
            kept_g = list(compressed.events)
        else:
            present_addr = {ce.event.event_id: ce for ce in compressed.events if ce.mode == "addr"}
            kept_g = [ce for ce in compressed.events if ce.mode != "addr"]
        runs = collapse_elided_gap_runs(kept_g, universe)
        for p, p_runs in runs.items():
            plain = {
                (e.event if isinstance(e, CompressedEvent) else e).event_id: (
                    e.event if isinstance(e, CompressedEvent) else e
                )
                for e in universe[p]
            }
            kept_p = sorted((ce.event for ce in kept_g if ce.event.path == p), key=lambda e: (e.start_line, e.end_line))
            markers: list[tuple[int, str]] = []
            for run in p_runs:
                if run[2] == 1 and present_addr:
                    lone = next(
                        (e for e in plain.values() if e.event_id in present_addr and (e.start_line, e.end_line) == run[:2]),
                        None,
                    )
                    if lone is not None:
                        continue
                marker_txt = _gap_marker(run)
                for e in plain.values():
                    if run[0] <= e.start_line and e.end_line <= run[1] and e.event_id in present_addr:
                        visible.discard(e.event_id)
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

    last_path_nb: str | None = None
    led: set[str] = set()
    for ce in compressed.events:
        ev = ce.event
        if ev.event_id not in visible:
            continue
        if ev.path != last_path_nb:
            hdr_f = f"## {ev.path}"
            f_lns = split_source_lines(hdr_f)
            if hdr_f.endswith(("\n", "\r")):
                f_lns = (*f_lns, "")
            for h_ln in f_lns:
                tagged.append((h_ln, "file_hdr", ev.path, 0, False))
            last_path_nb = ev.path
        if ev.path not in led:
            led.add(ev.path)
            for m in lead.get(ev.path, ()):
                tagged.append((m, "gap_marker", ev.path, 0, False))
        if ce.mode == "full" and ev.path in sources_by_path:
            head_s = _render_head(ev, "full")
            if ev.event_id.startswith(ev.path) and len(ev.event_id) > len(ev.path):
                head_s = head_s.replace(f"] {ev.event_id} (L", f"] {ev.event_id[len(ev.path):]} (L", 1)
            tagged.append(("", "sep", ev.event_id, 0, False))
            tagged.append((head_s, "event_hdr", ev.event_id, 0, False))
            ev_src = lines_by_path[ev.path][ev.start_line - 1 : ev.end_line]
            if ev_src:
                for local_ln, bln in enumerate(ev_src, start=1):
                    tagged.append((bln, "event_body", ev.event_id, local_ln, False))
            else:
                tagged.append(("", "event_body", ev.event_id, 1, False))
        else:
            entry = _render_entry(
                ce,
                sources_by_path,
                position_independent,
                False,
                lines_by_path,
                call_edges,
                kind_by_id,
                line_by_id,
                short_path_by_path,
                branch_guards,
            )
            if ev.event_id.startswith(ev.path) and len(ev.event_id) > len(ev.path):
                if position_independent and ce.mode in ("stub", "addr"):
                    entry = entry.replace(f"] {ev.event_id}", f"] {ev.event_id[len(ev.path):]}", 1)
                else:
                    entry = entry.replace(f"] {ev.event_id} (L", f"] {ev.event_id[len(ev.path):]} (L", 1)
            entry_lns = split_source_lines(entry)
            if entry_lns:
                tagged.append((entry_lns[0], "event_hdr", ev.event_id, 0, False))
                for c_idx, cln in enumerate(entry_lns[1:], start=1):
                    tagged.append((cln, "event_body", ev.event_id, c_idx, False))
        for m in trail.get(ev.event_id, ()):
            tagged.append((m, "gap_marker", ev.path, 0, False))
    for p, markers in orphan:
        if p != last_path_nb:
            hdr_p = f"## {p}"
            p_lns = split_source_lines(hdr_p)
            if hdr_p.endswith(("\n", "\r")):
                p_lns = (*p_lns, "")
            for h_ln in p_lns:
                tagged.append((h_ln, "file_hdr", p, 0, False))
            last_path_nb = p
        for m in markers:
            tagged.append((m, "gap_marker", p, 0, False))
    return tagged


def _build_tagged_passthrough_lines(
    passthrough_files: Sequence[str],
    passthrough_blocks: Sequence[str],
    event_labels: Mapping[str, str],
) -> list[_TaggedLine]:
    """Emit structured provenance lines for raw passthrough blocks."""
    out: list[_TaggedLine] = []
    for idx_b, (lbl, blk) in enumerate(zip(passthrough_files, passthrough_blocks)):
        if idx_b > 0:
            out.append(("", "sep", "", 0, False))
        ev_lbl = event_labels.get(lbl, lbl)
        blk_lns = split_source_lines(blk)
        if blk_lns:
            hdr_h = min(len(blk_lns), len(split_source_lines(f"# PRISM RAW PASSTHROUGH: {ev_lbl} ()")))
            for h_ln in blk_lns[:hdr_h]:
                out.append((h_ln, "passthrough_hdr", ev_lbl, 0, False))
            for src_ln, txt in enumerate(blk_lns[hdr_h:], start=1):
                out.append((txt, "passthrough_body", ev_lbl, src_ln, False))
    return out


def _clip_tagged_lines(
    tagged: Sequence[_TaggedLine],
    avail_bytes: int,
    clip_marker: str = "\n... [clipped to budget]",
) -> tuple[str, list[_TaggedLine]]:
    """Clip provenance-tagged lines to ``avail_bytes`` UTF-8 bytes without re-parsing text."""
    marker_b = len(clip_marker.encode("utf-8"))
    if avail_bytes > marker_b:
        inner_cap = avail_bytes - marker_b
        kept: list[_TaggedLine] = []
        used_b = 0
        for txt, kind, owner, orig_ln, _ in tagged:
            ln_b = len(txt.encode("utf-8"))
            sep_b = 1 if kept else 0
            if used_b + sep_b + ln_b > inner_cap:
                if not kept:
                    part = _clip_utf8_bytes(txt, inner_cap).rstrip()
                    if part:
                        kept.append((part, kind, owner, orig_ln, True))
                break
            kept.append((txt, kind, owner, orig_ln, False))
            used_b += sep_b + ln_b
        return "\n".join(t[0] for t in kept) + clip_marker, kept
    kept_tiny: list[_TaggedLine] = []
    used_b = 0
    for txt, kind, owner, orig_ln, _ in tagged:
        ln_b = len(txt.encode("utf-8"))
        sep_b = 1 if kept_tiny else 0
        if used_b + sep_b + ln_b > avail_bytes:
            rem = avail_bytes - used_b - sep_b
            if rem > 0:
                part = _clip_utf8_bytes(txt, rem).rstrip()
                if part:
                    kept_tiny.append((part, kind, owner, orig_ln, True))
            break
        kept_tiny.append((txt, kind, owner, orig_ln, False))
        used_b += sep_b + ln_b
    return "\n".join(t[0] for t in kept_tiny).rstrip(), kept_tiny


def _clip_tagged_to_token_budget(
    tagged: Sequence[_TaggedLine],
    max_tokens: int,
    marker: str = "\n... [clipped to budget]\n",
) -> tuple[str, list[_TaggedLine]]:
    """Clip provenance-tagged lines to ``estimate_tokens(out) <= max_tokens``."""
    max_total_bytes = max(0, max_tokens * 4 + (2 if (max_tokens % 2 == 0) else 1))
    avail = max_total_bytes
    while True:
        clipped, kept = _clip_tagged_lines(tagged, avail, clip_marker=marker)
        if estimate_tokens(clipped) <= max_tokens or avail <= 0:
            return clipped, kept
        avail = max(0, avail - 4)


def _surviving_events_from_tagged(
    events: Sequence[CompressedEvent],
    kept_tagged: Sequence[_TaggedLine],
) -> tuple[list[CompressedEvent], dict[str, str], dict[str, tuple[str, bool]], dict[str, dict[int, list[tuple[str, bool]]]]]:
    """Extract surviving events, text, header flags, and 1-based body line fragment lists from clipped tags."""
    surv_hdr: dict[str, tuple[str, bool]] = {}
    surv_body: dict[str, dict[int, list[tuple[str, bool]]]] = {}
    surv_body_nonempty: set[str] = set()
    surv_lines: dict[str, list[str]] = {}
    for txt, kind, owner, orig_ln, mid_clip in kept_tagged:
        if kind == "event_hdr":
            surv_hdr[owner] = (txt, mid_clip)
            surv_lines.setdefault(owner, []).append(txt)
        elif kind == "event_body":
            if orig_ln > 0:
                surv_body.setdefault(owner, {}).setdefault(orig_ln, []).append((txt, mid_clip))
            if txt.strip():
                surv_body_nonempty.add(owner)
            surv_lines.setdefault(owner, []).append(txt)
    kept: list[CompressedEvent] = []
    surv_text: dict[str, str] = {}
    for ce in events:
        eid = ce.event.event_id
        if eid not in surv_hdr:
            continue
        if ce.mode == "full" and eid not in surv_body_nonempty:
            continue
        kept.append(ce)
        surv_text[eid] = "\n".join(surv_lines.get(eid, ()))
    return kept, surv_text, surv_hdr, surv_body


_BUS_SUBSTANTIVE_KINDS: frozenset[str] = frozenset({"func", "async_func", "method", "class", "heading"})
_BUS_MAX_TASK_KEYS = 5


def _select_task_bus_keys(
    events: Sequence[SkeletonEvent],
    task: str,
    *,
    max_keys: int = _BUS_MAX_TASK_KEYS,
) -> list[str]:
    """Select top task-relevant symbols to drive shared-bus sidechain ducking on multi-file batches.

    Prefers substantive declarations (functions, methods, headings, small classes, and TYPES-band
    schemas/contracts) over boilerplate (`imports`, `__all__`, module docstrings) and skips large
    container classes/namespaces (>= 4 nested members) so matching child symbols are keyed directly.
    """
    if not events or not task.strip():
        return []
    rel = score_task_relevance(events, task, include_path_terms=True)
    best = max(rel, default=0.0)
    if best <= 0.0:
        return []

    descendant_counts: Counter[str] = Counter()
    for ev in events:
        if "::" in ev.event_id:
            prefix, sym = ev.event_id.split("::", 1)
            if "." in sym:
                parts = sym.split(".")
                for depth in range(1, len(parts)):
                    descendant_counts[f"{prefix}::{'.'.join(parts[:depth])}"] += 1

    def _is_large_container(ev: SkeletonEvent) -> bool:
        return (ev.kind == "class" or ev.container_end_line > ev.end_line) and descendant_counts.get(ev.event_id, 0) >= 4

    def _is_substantive(ev: SkeletonEvent) -> bool:
        if ev.kind == "imports" or ev.event_id.endswith("::__all__"):
            return False
        if _is_large_container(ev):
            return False
        if ev.kind in _BUS_SUBSTANTIVE_KINDS:
            return True
        if ev.kind == "const" and ev.band == "TYPES":
            return True
        return False

    substantive = [(i, rel[i]) for i, ev in enumerate(events) if rel[i] > 0.0 and _is_substantive(ev)]
    if substantive:
        sub_best = max(score for _, score in substantive)
        cands: list[tuple[int, float, int]] = [
            (i, score, 1) for i, score in substantive if score >= 0.40 * sub_best
        ]
        for i, ev in enumerate(events):
            if (
                ev.kind == "const"
                and ev.band != "TYPES"
                and not ev.event_id.endswith("::__all__")
                and rel[i] >= 0.75 * best
            ):
                cands.append((i, rel[i], 0))
    else:
        cands = [
            (i, rel[i], 0)
            for i, ev in enumerate(events)
            if rel[i] >= 0.40 * best
            and ev.kind != "imports"
            and not ev.event_id.endswith("::__all__")
            and not _is_large_container(ev)
        ]
        if not cands:
            cands = [
                (i, rel[i], 0)
                for i, ev in enumerate(events)
                if rel[i] >= 0.40 * best and not _is_large_container(ev)
            ]

    cands.sort(key=lambda t: (-round(t[1], 4), -t[2], -events[t[0]].novelty_crest))
    return [events[i].event_id for i, _, _ in cands[:max_keys]]


def _select_crossfile_bus_keys(
    events: Sequence[SkeletonEvent],
    edges: Mapping[str, Sequence[str]],
    *,
    max_keys: int = 4,
) -> list[str]:
    """Select top cross-file call-graph hub symbols as shared-bus sidechain keys.

    Enables automatic shared-bus ducking on multi-file skeleton batches even when no
    explicit ``task`` query was supplied: symbols connected across >= 2 distinct files
    stay visible while off-hub helper siblings duck to ``[addr]``.
    """
    if not events or not edges:
        return []
    path_by_id = {ev.event_id: ev.path for ev in events}
    scored: list[tuple[int, int, float, str]] = []
    for ev in events:
        if ev.kind == "imports" or ev.event_id.endswith("::__all__"):
            continue
        if (ev.kind == "class" or ev.container_end_line > ev.end_line) and ev.raw_tokens > LARGE_CONTAINER_TOKENS:
            continue
        nbs = edges.get(ev.event_id, ())
        if not nbs:
            continue
        other_files = {path_by_id[nb] for nb in nbs if nb in path_by_id and path_by_id[nb] != ev.path}
        if not other_files:
            continue
        scored.append((len(other_files), len(nbs), ev.novelty_crest, ev.event_id))
    if not scored:
        return []
    scored.sort(key=lambda t: (-t[0], -t[1], -t[2], t[3]))
    return [eid for _, _, _, eid in scored[:max_keys]]


def _compress_with_shared_bus(
    skel_events: Sequence[SkeletonEvent],
    skel_sources: Mapping[str, str],
    *,
    rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
    explicit_keys: Sequence[str] = (),
    task: str = "",
    enable_bus_task_ducking: bool = False,
    call_edges: Mapping[str, Sequence[str]] | None = None,
    amortize_paths: bool = False,
) -> CompressedSkeleton:
    """Compress skeleton events with explicit sidechain or multi-file shared-bus ducking.

    When ``enable_bus_task_ducking=True`` and no explicit ``sidechain_key_ids`` were given:
    - With ``task``: promotes top task-relevant symbols as bus sidechain keys (``reason="task"``).
    - Without ``task``: promotes top cross-file call-graph hubs as bus keys (``reason="bus_hub"``),
      keeping hubs ``[full]`` and 1-hop neighbors ``[stub]`` while ducking off-hub siblings.
    """
    auto_bus_keys: list[str] = []
    auto_bus_reason = "task"
    active_keys: Sequence[str] = explicit_keys
    edges: Mapping[str, Sequence[str]] | None = call_edges

    if not explicit_keys and enable_bus_task_ducking:
        if task.strip():
            auto_bus_keys = _select_task_bus_keys(skel_events, task)
            active_keys = auto_bus_keys
        else:
            if edges is None:
                edges = extract_call_edges(skel_events, skel_sources)
            auto_bus_keys = _select_crossfile_bus_keys(skel_events, edges)
            auto_bus_reason = "bus_hub"
            active_keys = auto_bus_keys

    neighbor_ids: tuple[str, ...] = ()
    if active_keys:
        if edges is None:
            edges = extract_call_edges(skel_events, skel_sources)
        nb: set[str] = set()
        for kid in active_keys:
            nb.update(edges.get(kid, ()))
        neighbor_ids = tuple(sorted(nb))

    comp = compress_skeleton(
        skel_events,
        rack=rack,
        sidechain_key_ids=active_keys,
        neighbor_ids=neighbor_ids,
        task=task,
        amortize_paths=amortize_paths,
    )
    if auto_bus_keys:
        relabeled = [
            CompressedEvent(ce.event, ce.mode, ce.tokens_used, auto_bus_reason)
            if ce.reason == "sidechain_key"
            else ce
            for ce in comp.events
        ]
        comp = _rebuild_compressed(comp, relabeled, amortize_paths=amortize_paths)
    return comp


def _apply_synergy_bus(
    comp: CompressedSkeleton,
    skel_events: Sequence[SkeletonEvent],
    skel_sources: Mapping[str, str],
    *,
    task: str = "",
    explicit_keys: Sequence[str] = (),
    amortize_paths: bool = False,
) -> tuple[CompressedSkeleton, dict[str, Any] | None]:
    """Apply Hermitian cross-file Synergy auto-fusion and auto-ducking on multi-file batches.

    - Positive synergy (`delta_max > +0.5%`, split prime `4 + 9 = 13`): promotes the sibling's
      top substantive symbol to `[stub]` (or `[full]` if small & task-matched) so both halves
      of a split prime stay visible together.
    - Strong anti-synergy (`delta_avg < -5.0%`, orthogonal concern): ducks off-task, non-key
      entries down to `[addr]` so orthogonal imports never pollute the anchor's spectrum.
    """
    ev_paths = list(skel_sources.keys())
    if len(ev_paths) < 2:
        return comp, None

    events_by_p: dict[str, list[SkeletonEvent]] = {}
    for ev in skel_events:
        events_by_p.setdefault(ev.path, []).append(ev)
    if len(events_by_p) < 2:
        return comp, None

    # Pick anchor file: explicit key's file > highest task-relevance file > first path
    anchor_path = ev_paths[0]
    if explicit_keys:
        ev_map = {ev.event_id: ev.path for ev in skel_events}
        for k in explicit_keys:
            if k in ev_map and ev_map[k] in skel_sources:
                anchor_path = ev_map[k]
                break
    elif task.strip():
        rel_scores = score_task_relevance(skel_events, task, include_path_terms=True)
        best_by_p: dict[str, float] = {}
        for ev, sc in zip(skel_events, rel_scores):
            if sc > best_by_p.get(ev.path, -1.0):
                best_by_p[ev.path] = sc
        if best_by_p:
            top_p = max(ev_paths, key=lambda p: best_by_p.get(p, 0.0))
            if best_by_p.get(top_p, 0.0) > 0.0:
                anchor_path = top_p

    synergy = analyze_batch_synergy(skel_sources, events_by_p, anchor_path)
    task_terms_set = _terms(task) if task.strip() else set()
    fused_files = {r["file"] for r in synergy["fused_primes"]}
    # Never synergy-duck a file whose filename stem is explicitly named in the user's task!
    ducked_files = {
        r["file"]
        for r in synergy["ducked_orthogonal"]
        if not (task_terms_set and (_terms(Path(r["file"]).stem.replace("-", " ")) & task_terms_set))
    }
    if not fused_files and not ducked_files:
        return comp, synergy

    rel_by_id: dict[str, float] = {}
    if task.strip():
        for ev, sc in zip(skel_events, score_task_relevance(skel_events, task, include_path_terms=True)):
            rel_by_id[ev.event_id] = sc

    hard_protected = frozenset({"sidechain_key", "fm_modulator", "focus"})
    items = list(comp.events)
    changed = False

    # 1. Auto-Fuse: ensure every positive-synergy split-prime sibling exposes its top substantive entry
    for fpath in fused_files:
        file_idxs = [i for i, ce in enumerate(items) if ce.event.path == fpath]
        if not file_idxs:
            continue
        cands = [
            i for i in file_idxs
            if items[i].event.kind in _BUS_SUBSTANTIVE_KINDS
            and not ((items[i].event.kind == "class" or items[i].event.container_end_line > items[i].event.end_line) and items[i].event.raw_tokens > LARGE_CONTAINER_TOKENS)
        ]
        if cands:
            best_i = max(cands, key=lambda i: (rel_by_id.get(items[i].event.event_id, 0.0), items[i].event.novelty_crest))
            ev = items[best_i].event
            if items[best_i].mode == "addr":
                ev_full_t = amortized_event_tokens(ev, "full") if amortize_paths else ev.full_tokens
                ev_stub_t = amortized_event_tokens(ev, "stub") if amortize_paths else ev.stub_tokens
                if rel_by_id.get(ev.event_id, 0.0) > 0.0 and ev_full_t <= 600:
                    items[best_i] = CompressedEvent(ev, "full", ev_full_t, "synergy_fuse")
                else:
                    items[best_i] = CompressedEvent(ev, "stub", ev_stub_t, "synergy_fuse")
                changed = True
            elif items[best_i].reason not in hard_protected:
                # Tag top fused-prime symbol with synergy_fuse priority so budget demotion protects it!
                items[best_i] = CompressedEvent(ev, items[best_i].mode, items[best_i].tokens_used, "synergy_fuse")
                changed = True

    # 2. Auto-Duck: compress orthogonal anti-synergy siblings (`delta_avg < -5%`)!
    #    - Explicit user sidechain_key/focus stay untouched.
    #    - Any [full] entry in an orthogonal file steps down to [stub] (never dump full orthogonal bodies!).
    #    - Off-task/weak entries step down to [addr], keeping at most 1 top [stub] entry for orientation.
    for dpath in ducked_files:
        d_idxs = [i for i, ce in enumerate(items) if ce.event.path == dpath]
        if not d_idxs:
            continue
        top_orth_i = max(d_idxs, key=lambda i: (rel_by_id.get(items[i].event.event_id, 0.0), items[i].event.novelty_crest))
        for i in d_idxs:
            ce = items[i]
            if ce.reason in hard_protected:
                continue
            ev_stub_t = amortized_event_tokens(ce.event, "stub") if amortize_paths else ce.event.stub_tokens
            ev_addr_t = amortized_event_tokens(ce.event, "addr") if amortize_paths else ce.event.addr_tokens
            if ce.mode == "full":
                # Keep at most 1 [stub] if top entry had strong task relevance; duck rest to [addr]
                if i == top_orth_i and rel_by_id.get(ce.event.event_id, 0.0) > 0.0:
                    items[i] = CompressedEvent(ce.event, "stub", ev_stub_t, "synergy_duck")
                else:
                    items[i] = CompressedEvent(ce.event, "addr", ev_addr_t, "synergy_duck")
                changed = True
            elif ce.mode == "stub" and not (i == top_orth_i and rel_by_id.get(ce.event.event_id, 0.0) > 0.0):
                items[i] = CompressedEvent(ce.event, "addr", ev_addr_t, "synergy_duck")
                changed = True

    if changed:
        comp = _rebuild_compressed(comp, items, amortize_paths=amortize_paths)
    return comp, synergy


_BRANCH_GUARD_TASK_RX = re.compile(
    r"\b(?:fallback|fallbacks|guard|guards|dispatch|dispatches|native|error|errors|"
    r"exception|exceptions|fail|fails|failure|failures|audit|audits|abort|rollback|"
    r"early[-_ ]?return)\b",
    re.IGNORECASE,
)


def _select_packet_branch_guards(
    skeleton_files: Sequence[str],
    event_labels: Mapping[str, str],
    skel_sources: Mapping[str, str],
    events_by_canonical: Mapping[str, Sequence[SkeletonEvent]],
    skel_events: Sequence[SkeletonEvent],
    *,
    task: str,
    effective_keys: Sequence[str],
    directed_call_edges: Mapping[str, Sequence[str]],
    skel_body_budget: int,
    position_independent: bool = False,
) -> dict[str, tuple[tuple[int, str], ...]] | None:
    """Extract and budget-bound high-signal AST branch guards for `tool_prism_packet`.

    On small corpora where all guards fit within the guard budget share (~14% of
    `skel_body_budget`), keeps every extracted callable guard. On large tightly budgeted
    corpora, sidechains guards onto task-matched, sidechain-key, and 1-hop/2-hop
    dispatch-chain callables so low-priority boilerplate never crowds out stubs or
    promoted callees.
    """
    raw_guards: dict[str, tuple[tuple[int, str], ...]] = {}
    for lbl in skeleton_files:
        ev_lbl = event_labels[lbl]
        src_g = skel_sources.get(ev_lbl, "")
        evs_g = events_by_canonical.get(lbl, ())
        if src_g and evs_g:
            raw_guards.update(extract_branch_guards(src_g, evs_g, max_per_event=4))
    if not raw_guards:
        return None

    ev_by_id = {ev.event_id: ev for ev in skel_events}
    guard_tok_cap = min(
        max(48, int(skel_body_budget * 0.25)),
        max(180, int(skel_body_budget * 0.11)),
    )

    def _guard_cost(eid: str, g_list: Sequence[tuple[int, str]]) -> int:
        ev_o = ev_by_id.get(eid)
        if ev_o is None:
            return 0
        suf = _format_branch_guard_suffix(ev_o, {eid: g_list}, include_line=not position_independent)
        return estimate_tokens(suf)

    total_raw_tok = sum(_guard_cost(eid, gs) for eid, gs in raw_guards.items())
    if total_raw_tok <= guard_tok_cap:
        return raw_guards

    rel_sym = (
        dict(zip((ev.event_id for ev in skel_events), score_task_relevance(skel_events, task, include_path_terms=False)))
        if task.strip()
        else {}
    )
    key_set = set(effective_keys)
    # Identify 1-hop and 2-hop dispatch callees of direct task/key roots (e.g. _init_xray_fused -> get_stage4_lib -> _load_once)
    direct_roots = {eid for eid in ev_by_id if eid in key_set or rel_sym.get(eid, 0.0) > 0.0}
    hop1_callees: set[str] = set()
    hop1_callers: set[str] = set()
    for src_id, dsts in directed_call_edges.items():
        if src_id in direct_roots:
            for d in dsts:
                if d != src_id and d in ev_by_id:
                    hop1_callees.add(d)
        for d in dsts:
            if d in direct_roots and src_id != d and src_id in ev_by_id:
                hop1_callers.add(src_id)
    hop2_callees: set[str] = set()
    for src_id in hop1_callees:
        for d in directed_call_edges.get(src_id, ()):
            if d != src_id and d in ev_by_id:
                hop2_callees.add(d)

    # Compute in-degree (and cross-file in-degree) from dispatch roots to prioritize shared fallback hubs
    dispatch_in_deg: Counter[str] = Counter()
    cross_in_deg: Counter[str] = Counter()
    dispatch_sources = direct_roots | hop1_callees
    for src_id in dispatch_sources:
        src_ev = ev_by_id.get(src_id)
        src_path = src_ev.path if src_ev is not None else ""
        for d in directed_call_edges.get(src_id, ()):
            if d != src_id and d in ev_by_id:
                dispatch_in_deg[d] += 1
                if src_path and ev_by_id[d].path != src_path:
                    cross_in_deg[d] += 1

    # Also track callees of cross-file dispatch hubs (e.g. get_stage4_lib -> _load_once)
    cross_hub_callees: set[str] = set()
    for hub_id, c_deg in cross_in_deg.items():
        if c_deg > 0:
            for d in directed_call_edges.get(hub_id, ()):
                if d != hub_id and d in ev_by_id:
                    cross_hub_callees.add(d)

    max_rel = max(rel_sym.values(), default=0.0)
    _sig_rx = re.compile(
        r"\b(?:except|raise|none|lib|disabled|fallback|err|error|status|st|ok|abi|prism_ok|fail|native|is_file|exists|hasattr)\b|!=|\belse:",
        re.IGNORECASE,
    )

    def _guard_signal_density(gs: Sequence[tuple[int, str]]) -> float:
        if not gs:
            return 0.0
        hits = sum(1 for _ln, txt in gs if _sig_rx.search(txt))
        return hits / len(gs)

    # Prioritize callables with balanced unit-scaled [0..1] terms: task relevance, sidechain
    # membership, dispatch-hub centrality, and guard-signal density (real failure/fallback/except
    # guards outrank loop-counter checks).
    def _rank_score(eid: str) -> float:
        rel_norm = (rel_sym.get(eid, 0.0) / max_rel) if max_rel > 0.0 else 0.0
        hub_norm = min(1.0, (dispatch_in_deg[eid] + 1.5 * cross_in_deg[eid]) / 6.0)
        if eid in cross_hub_callees:
            hub_norm = max(hub_norm, 0.85)
        hop_norm = 1.0 if (eid in hop1_callees or eid in cross_hub_callees) else (0.7 if eid in hop2_callees else (0.3 if eid in hop1_callers else 0.0))
        sig_norm = _guard_signal_density(raw_guards[eid])
        return 2.4 * rel_norm + 3.0 * hub_norm + 3.0 * sig_norm + 1.4 * hop_norm

    ranked_eids = sorted(
        raw_guards.keys(),
        key=lambda eid: (
            -(1 if eid in key_set else 0),
            -round(_rank_score(eid), 4),
            -len(raw_guards[eid]),
            eid,
        ),
    )

    selected: dict[str, tuple[tuple[int, str], ...]] = {}
    used_tok = 0
    for eid in ranked_eids:
        is_primary = eid in key_set or rel_sym.get(eid, 0.0) > 0.0
        is_dispatch = eid in hop1_callees or eid in hop2_callees or eid in cross_hub_callees or dispatch_in_deg[eid] > 0
        if not is_primary and not is_dispatch:
            continue
        cap_n = 4 if (is_primary or cross_in_deg[eid] > 0 or eid in cross_hub_callees or dispatch_in_deg[eid] >= 2) else 3
        g_slice = tuple(raw_guards[eid][:cap_n])
        cost = _guard_cost(eid, g_slice)
        if used_tok + cost > guard_tok_cap and len(g_slice) > 2:
            g_slice = g_slice[:2]
            cost = _guard_cost(eid, g_slice)
        if used_tok + cost <= guard_tok_cap:
            selected[eid] = g_slice
            used_tok += cost
    if not selected:
        # Fallback when task has zero lexical symbol hits (e.g. explicit `branch_guards=True`
        # on a generic task): surface the highest-signal hubs/guards within `guard_tok_cap`.
        global_in: Counter[str] = Counter()
        global_cross: Counter[str] = Counter()
        for src_id, dsts in directed_call_edges.items():
            src_ev = ev_by_id.get(src_id)
            src_path = src_ev.path if src_ev is not None else ""
            for d in dsts:
                if d != src_id and d in ev_by_id:
                    global_in[d] += 1
                    if src_path and ev_by_id[d].path != src_path:
                        global_cross[d] += 1
        fallback_ranked = sorted(
            raw_guards.keys(),
            key=lambda eid: (
                -round(
                    3.0 * _guard_signal_density(raw_guards[eid])
                    + 2.0 * min(1.0, (global_in[eid] + 1.5 * global_cross[eid]) / 6.0),
                    4,
                ),
                -len(raw_guards[eid]),
                eid,
            ),
        )
        for eid in fallback_ranked:
            g_slice = tuple(raw_guards[eid][:3])
            cost = _guard_cost(eid, g_slice)
            if used_tok + cost > guard_tok_cap and len(g_slice) > 2:
                g_slice = g_slice[:2]
                cost = _guard_cost(eid, g_slice)
            if used_tok + cost <= guard_tok_cap:
                selected[eid] = g_slice
                used_tok += cost
    return selected or None


def _demote_compressed_to_budget(
    comp: CompressedSkeleton,
    sources_by_path: Mapping[str, str],
    max_tokens: int,
    *,
    task: str = "",
    preserve_per_file: bool = False,
    blind: bool = False,
    blind_path_order: Sequence[str] | None = None,
    call_edges: Mapping[str, Sequence[str]] | None = None,
    branch_guards: Mapping[str, Sequence[tuple[int, str]]] | None = None,
    collapse_gaps: bool = False,
    all_events_by_path: Mapping[str, Sequence[SkeletonEvent | CompressedEvent]] | None = None,
    position_independent: bool = False,
    amortize_paths: bool | None = None,
) -> tuple[CompressedSkeleton, list[str], bool]:
    """Progressively demote full->stub->addr, then drop lowest-priority entries to fit ``max_tokens``.

    Preserves immutable task-relevance + declaration priorities across all passes so callables
    (including private top-level `def _foo(...)` stubs) and task-matched symbols are NEVER
    dropped ahead of irrelevant constants/blocks, degrades oversized `[full]` bodies to compact
    1-line `[stub]`s before dropping declarations into blind gaps, and measures true rendered
    tokens accurately under `suppress_repeat_headers=True`.
    Returns ``(compressed, omitted_event_ids, truncated)``.
    """
    items: list[CompressedEvent] = list(comp.events)
    if not items:
        return comp, [], False

    if amortize_paths is None:
        if any(
            ce.tokens_used == amortized_event_tokens(ce.event, ce.mode)
            < event_mode_tokens(ce.event, ce.mode, amortize_paths=False)
            for ce in items
        ):
            use_amortized = True
        else:
            hdr_t = sum(header_tokens_by_band(items, amortize_paths=True).values())
            use_amortized = hdr_t > 0 and comp.compressed_total_tokens == sum(ce.tokens_used for ce in items) + hdr_t
    else:
        use_amortized = bool(amortize_paths)
        norm_items = [
            CompressedEvent(ce.event, ce.mode, event_mode_tokens(ce.event, ce.mode, amortize_paths=use_amortized), ce.reason)
            for ce in items
        ]
        norm_comp = _rebuild_compressed(comp, norm_items, amortize_paths=use_amortized)
        if (
            norm_items != items
            or norm_comp.compressed_total_tokens != comp.compressed_total_tokens
            or norm_comp.per_band_compressed != comp.per_band_compressed
        ):
            items = norm_items
            comp = norm_comp

    if (
        estimate_tokens(
            render_skeleton(
                comp,
                sources_by_path,
                collapse_gaps=collapse_gaps,
                all_events_by_path=all_events_by_path,
                position_independent=position_independent,
                blind=blind,
                blind_path_order=blind_path_order,
                call_edges=call_edges,
                branch_guards=branch_guards,
            )
        ) <= max_tokens
    ):
        return comp, [], False

    tier_rank = {"high": 2, "mid": 1, "low": 0}
    reason_rank = {
        "sidechain_key": 5,
        "fm_modulator": 5,
        "focus": 4,
        "anti_alias": 4,
        "callee_edge": 4,
        "neighbor_guard": 3,
        "reverb_1hop": 3,
        "synergy_fuse": 3,
        "parallel_upward": 3,
        "task": 2,
        "bus_hub": 2,
        "reverb_2hop": 1,
        "multiband_fit": 1,
        "unmask_notch": 0,
        "deess_notch": 0,
        "full_cheaper_than_stub": 0,
        "multiband_limit": 0,
        "sidechain_ducked": 0,
        "synergy_duck": 0,
    }
    kind_rank = {"func": 2, "async_func": 2, "method": 2, "class": 2, "heading": 2, "block": 1, "doc": 1, "const": 0, "imports": 0}

    evs_only = [ce.event for ce in items]
    rel_path = score_task_relevance(evs_only, task, include_path_terms=True) if task.strip() else [0.0 for _ in items]
    rel_sym = score_task_relevance(evs_only, task, include_path_terms=False) if task.strip() else [0.0 for _ in items]
    # Immutable priority per original index: NEVER overwritten when Pass 1/2 demotes mode!
    # Substantive declarations (func/async_func/method/class/heading — including private `def _foo`)
    # and direct symbol/body task hits ALWAYS outrank path-only constants/blocks.
    orig_reason = [ce.reason for ce in items]
    is_substantive = [1 if items[i].event.kind in _BUS_SUBSTANTIVE_KINDS else 0 for i in range(len(items))]
    has_direct_rel = [1 if (orig_reason[i] != "synergy_duck" and rel_sym[i] > 0.0) else 0 for i in range(len(items))]
    orig_pri = [
        (
            1 if orig_reason[i] == "sidechain_key" else 0,
            1 if orig_reason[i] in ("focus", "fm_modulator", "synergy_fuse") else 0,
            1 if (is_substantive[i] or has_direct_rel[i]) else 0,
            has_direct_rel[i],
            round(rel_sym[i], 4) if has_direct_rel[i] else 0.0,
            kind_rank.get(items[i].event.kind, 1),
            0.0 if orig_reason[i] == "synergy_duck" else round(rel_path[i], 4),
            reason_rank.get(orig_reason[i], 0),
            tier_rank.get(items[i].event.relative_tier, 1),
            items[i].event.novelty_crest,
        )
        for i in range(len(items))
    ]

    if use_amortized:
        items = [
            CompressedEvent(ce.event, ce.mode, amortized_event_tokens(ce.event, ce.mode), ce.reason)
            for ce in items
        ]

    # When a task is active in packet mode, ensure top task-relevant entries start with signatures (`stub`)
    # even if their band limiter pushed them down to `addr`, so irrelevant constants demote/drop first.
    if task.strip() and preserve_per_file:
        for i, ce in enumerate(items):
            if ce.mode == "addr" and (rel_sym[i] > 0.0 or (is_substantive[i] and rel_path[i] > 0.0)) and orig_reason[i] not in ("synergy_duck", "callee_edge"):
                stub_t = event_mode_tokens(ce.event, "stub", amortize_paths=use_amortized)
                items[i] = CompressedEvent(ce.event, "stub", stub_t, ce.reason)

    lines_by_path_est: dict[str, list[str]] = {p: split_source_lines(s) for p, s in sources_by_path.items()}
    kind_by_id_est: dict[str, str] | None = None
    line_by_id_est: dict[str, int] | None = None
    short_path_est: dict[str, str] | None = None
    if call_edges and not blind:
        kind_by_id_est = {ce.event.event_id: ce.event.kind for ce in items}
        line_by_id_est = {ce.event.event_id: ce.event.start_line for ce in items}
        known_p: set[str] = {ce.event.path for ce in items} | set(sources_by_path.keys())
        if all_events_by_path:
            for pk, evs in all_events_by_path.items():
                known_p.add(pk)
                for e in evs:
                    eo = e.event if isinstance(e, CompressedEvent) else e
                    kind_by_id_est.setdefault(eo.event_id, eo.kind)
                    line_by_id_est.setdefault(eo.event_id, eo.start_line)
                    known_p.add(eo.path)
        for tgts in call_edges.values():
            for t in tgts:
                tp, sep, _ = t.partition("::")
                if sep and tp:
                    known_p.add(tp)
        short_path_est = _build_short_path_labels(known_p)

    # Pre-estimate compact rendered tokens per entry strictly from rendered text (never synthetic token overrides)
    def _compact_entry_tokens(ev: SkeletonEvent, mode: str) -> int:
        if not blind:
            cid = _compact_event_id(ev)
            if mode == "full":
                head = f"[{ev.band}:full] {cid} (L{ev.start_line}-L{ev.end_line})"
                src_lines = lines_by_path_est.get(ev.path)
                if src_lines is not None:
                    body = "\n".join(src_lines[ev.start_line - 1 : ev.end_line])
                    return estimate_tokens(f"\n{head}\n{body}")
                return estimate_tokens(head)
            if position_independent:
                head = f"[{ev.band}:{mode}] {cid}"
            else:
                head = f"[{ev.band}:{mode}] {cid} (L{ev.start_line}-L{ev.end_line})"
            if mode == "stub" and ev.signature:
                head = f"{head}: {ev.signature}"
            if call_edges:
                head += _format_call_edge_suffix(
                    ev,
                    call_edges,
                    kind_by_id_est,
                    line_by_id=line_by_id_est,
                    short_path_by_path=short_path_est,
                    include_line=not position_independent,
                )
            if branch_guards:
                head += _format_branch_guard_suffix(ev, branch_guards, include_line=not position_independent)
            return estimate_tokens(head)
        if mode == "full":
            src_lines = lines_by_path_est.get(ev.path)
            if src_lines is not None:
                body = "\n".join(src_lines[ev.start_line - 1 : ev.end_line])
                return estimate_tokens(f"\n{_render_head(ev, 'full')}\n{body}")
            return estimate_tokens(_render_head(ev, "full"))
        return estimate_tokens(_render_head(ev, mode, position_independent))

    n_items = len(items)
    keep_flags = [True] * n_items
    prev_live = [k - 1 for k in range(n_items)]
    next_live = [k + 1 for k in range(n_items)]
    file_counts = Counter(ce.event.path for ce in items)
    est_tokens = [_compact_entry_tokens(ce.event, ce.mode) for ce in items]
    header_total = sum(header_tokens_by_band(items, amortize_paths=not blind).values())
    if not blind and collapse_gaps and all_events_by_path:
        for pk, evs in all_events_by_path.items():
            if pk and evs and file_counts.get(pk, 0) == 0:
                header_total += _file_header_tokens(pk) + 8
    est_total = sum(est_tokens) + header_total + 32

    def _can_demote(idx: int, target_mode: str) -> bool:
        ev = items[idx].event
        if _compact_entry_tokens(ev, target_mode) >= est_tokens[idx]:
            return False
        return event_mode_tokens(ev, target_mode, amortize_paths=use_amortized) < items[idx].tokens_used

    def _set_mode(idx: int, mode: str) -> None:
        nonlocal est_total
        ev = items[idx].event
        tok_used = event_mode_tokens(ev, mode, amortize_paths=use_amortized)
        items[idx] = CompressedEvent(ev, mode, tok_used, orig_reason[idx])
        new_est = _compact_entry_tokens(ev, mode)
        est_total += new_est - est_tokens[idx]
        est_tokens[idx] = new_est

    def _drop_idx(idx: int) -> None:
        nonlocal est_total
        if not keep_flags[idx]:
            return
        keep_flags[idx] = False
        est_total -= est_tokens[idx]
        p = items[idx].event.path
        file_counts[p] -= 1
        lp = prev_live[idx]
        rp = next_live[idx]
        if lp >= 0:
            next_live[lp] = rp
        if rp < n_items:
            prev_live[rp] = lp
        if not blind:
            p_left = items[lp].event.path if lp >= 0 else None
            p_right = items[rp].event.path if rp < n_items else None
            before_hdr = (
                (_file_header_tokens(p) if (p and p != p_left) else 0)
                + (_file_header_tokens(p_right) if (p_right and p_right != p) else 0)
            )
            after_hdr = _file_header_tokens(p_right) if (p_right and p_right != p_left) else 0
            est_total += after_hdr - before_hdr
            if collapse_gaps and all_events_by_path and file_counts[p] == 0 and all_events_by_path.get(p):
                est_total += _file_header_tokens(p) + 8

    def _drop_order(indices: Sequence[int]) -> list[int]:
        return sorted(
            indices,
            key=lambda i: (orig_pri[i], -items[i].tokens_used),
        )

    def _fits(curr: Sequence[CompressedEvent]) -> CompressedSkeleton | None:
        if not blind and not collapse_gaps and est_total > int(max_tokens * 1.15) + 96:
            return None
        cand = _rebuild_compressed(comp, curr, amortize_paths=use_amortized)
        if (
            estimate_tokens(
                render_skeleton(
                    cand,
                    sources_by_path,
                    collapse_gaps=collapse_gaps,
                    all_events_by_path=all_events_by_path,
                    position_independent=position_independent,
                    blind=blind,
                    blind_path_order=blind_path_order,
                    call_edges=call_edges,
                    branch_guards=branch_guards,
                )
            ) <= max_tokens
        ):
            return cand
        return None

    _protected_reasons = frozenset(
        {"sidechain_key", "fm_modulator", "focus", "anti_alias", "callee_edge", "synergy_fuse", "parallel_upward", "neighbor_guard", "reverb_1hop"}
    )
    peak_rel = max(rel_sym, default=0.0)
    gate_thresh = min(0.18, 0.25 * peak_rel) if peak_rel > 0.0 else 0.0

    # Pass 1A: Demote below-gate unpinned full -> stub first (skip when stub is not cheaper than full)
    low_full = [
        i for i, ce in enumerate(items)
        if ce.mode == "full" and orig_reason[i] not in _protected_reasons and rel_sym[i] <= gate_thresh
    ]
    for idx in _drop_order(low_full):
        if not _can_demote(idx, "stub"):
            continue
        _set_mode(idx, "stub")
        fitted = _fits(items)
        if fitted is not None:
            return fitted, [], False

    # Pass 1A2: Degrade oversized unpinned full bodies (>30% of budget) to 1-line stubs BEFORE
    # dropping sibling-file symbols into blind contiguous gaps!
    oversize_cap = max(320, int(max_tokens * 0.30))
    if len(file_counts) > 1:
        oversized_full = sorted(
            [
                i for i, ce in enumerate(items)
                if ce.mode == "full"
                and orig_reason[i] != "sidechain_key"
                and est_tokens[i] > oversize_cap
            ],
            key=lambda i: (-est_tokens[i], orig_pri[i]),
        )
        for idx in oversized_full:
            if not _can_demote(idx, "stub"):
                continue
            _set_mode(idx, "stub")
            fitted = _fits(items)
            if fitted is not None:
                return fitted, [], False

    # Pass 2A: Demote below-gate unpinned stub (or full whose stub>=full) -> addr
    unmatched_stubs = [
        i for i, ce in enumerate(items)
        if (
            ce.mode == "stub"
            or (ce.mode == "full" and not _can_demote(i, "stub"))
        )
        and orig_reason[i] not in _protected_reasons
        and rel_sym[i] <= gate_thresh
    ]
    for idx in _drop_order(unmatched_stubs):
        if not _can_demote(idx, "addr"):
            continue
        _set_mode(idx, "addr")
        fitted = _fits(items)
        if fitted is not None:
            return fitted, [], False

    # Pass 2B (Ch. 12 Fig. 12.10 Noise Gate): gate below-threshold non-substantive addr room hiss
    # (constants/imports/blocks — NEVER dropping callable defs while full bodies can still degrade to stubs!)
    if preserve_per_file and task.strip():
        noise_addrs = _drop_order([
            i for i, ce in enumerate(items)
            if keep_flags[i]
            and ce.mode == "addr"
            and not is_substantive[i]
            and orig_reason[i] not in _protected_reasons
            and rel_sym[i] <= gate_thresh
        ])
        for idx in noise_addrs:
            p = items[idx].event.path
            if file_counts[p] <= 1:
                continue
            _drop_idx(idx)
            kept = [ce for k, ce in enumerate(items) if keep_flags[k]]
            fitted = _fits(kept)
            if fitted is not None:
                omitted_ids = [items[k].event.event_id for k in range(len(items)) if not keep_flags[k]]
                return fitted, omitted_ids, True

    # Pass 1B: Demote remaining high-signal non-key full -> stub only if still over budget
    rem_full = [
        i for i, ce in enumerate(items)
        if keep_flags[i] and ce.mode == "full" and orig_reason[i] != "sidechain_key"
    ]
    for idx in _drop_order(rem_full):
        if not _can_demote(idx, "stub"):
            continue
        _set_mode(idx, "stub")
        kept = [ce for k, ce in enumerate(items) if keep_flags[k]]
        fitted = _fits(kept)
        if fitted is not None:
            omitted_ids = [items[k].event.event_id for k in range(len(items)) if not keep_flags[k]]
            return fitted, omitted_ids, bool(omitted_ids)

    # Pass 2C: Drop non-substantive unmatched addr noise (trivial constants/imports/blocks) BEFORE
    # stripping signatures off substantive callable stubs (`def _foo(...)`)!
    non_sub_addrs = _drop_order([
        i for i, ce in enumerate(items)
        if keep_flags[i]
        and ce.mode == "addr"
        and not is_substantive[i]
        and not has_direct_rel[i]
        and orig_reason[i] not in _protected_reasons
    ])
    for idx in non_sub_addrs:
        p = items[idx].event.path
        if preserve_per_file and file_counts[p] <= 1:
            continue
        _drop_idx(idx)
        kept = [ce for k, ce in enumerate(items) if keep_flags[k]]
        fitted = _fits(kept)
        if fitted is not None:
            omitted_ids = [items[k].event.event_id for k in range(len(items)) if not keep_flags[k]]
            return fitted, omitted_ids, True

    # Pass 2D: Demote remaining non-key stub (or full whose stub>=full) -> addr
    rem_stubs = [
        i for i, ce in enumerate(items)
        if keep_flags[i]
        and (
            ce.mode == "stub"
            or (ce.mode == "full" and not _can_demote(i, "stub"))
        )
        and orig_reason[i] not in ("sidechain_key", "fm_modulator")
    ]
    for idx in _drop_order(rem_stubs):
        if not _can_demote(idx, "addr"):
            continue
        _set_mode(idx, "addr")
        kept = [ce for k, ce in enumerate(items) if keep_flags[k]]
        fitted = _fits(kept)
        if fitted is not None:
            omitted_ids = [items[k].event.event_id for k in range(len(items)) if not keep_flags[k]]
            return fitted, omitted_ids, bool(omitted_ids)

    # Pass 3: Drop lowest-priority remaining non-key entries (preserve >= 1 top entry per file before final pass)
    droppable = _drop_order([
        i for i in range(len(items))
        if keep_flags[i] and orig_reason[i] not in ("sidechain_key", "fm_modulator")
    ])

    if preserve_per_file:
        deferred: list[int] = []
        for idx in droppable:
            p = items[idx].event.path
            if file_counts[p] <= 1:
                deferred.append(idx)
                continue
            _drop_idx(idx)
            kept = [ce for k, ce in enumerate(items) if keep_flags[k]]
            fitted = _fits(kept)
            if fitted is not None:
                omitted_ids = [items[k].event.event_id for k in range(len(items)) if not keep_flags[k]]
                return fitted, omitted_ids, True
        remaining_droppable = deferred
    else:
        remaining_droppable = droppable

    for idx in remaining_droppable:
        _drop_idx(idx)
        kept = [ce for k, ce in enumerate(items) if keep_flags[k]]
        fitted = _fits(kept)
        if fitted is not None:
            omitted_ids = [items[k].event.event_id for k in range(len(items)) if not keep_flags[k]]
            return fitted, omitted_ids, True

    kept = [ce for k, ce in enumerate(items) if keep_flags[k]]
    omitted_ids = [items[k].event.event_id for k in range(len(items)) if not keep_flags[k]]
    return _rebuild_compressed(comp, kept, amortize_paths=use_amortized), omitted_ids, True


def _resolve_event_ids(
    requested_ids: Sequence[str],
    events: Sequence[SkeletonEvent],
) -> tuple[list[str], list[str], dict[str, list[str]]]:
    """Map exact, suffix, or unqualified C++/class leaf names to canonical ``SkeletonEvent.event_id``s.

    Returns ``(resolved_ids, missing_ids, ambiguous_matches)``.
    """
    by_exact: dict[str, str] = {e.event_id: e.event_id for e in events}
    by_suffix: dict[str, list[str]] = {}
    by_tail: dict[str, list[str]] = {}

    for ev in events:
        if "::" in ev.event_id:
            suf = ev.event_id.split("::", 1)[1]
            by_suffix.setdefault(suf, []).append(ev.event_id)
            # Index dot-qualified tails (`geo.route_math.find_gaps` -> `route_math.find_gaps`, `find_gaps`)
            if "." in suf:
                parts = suf.split(".")
                for start_i in range(1, len(parts)):
                    tail = ".".join(parts[start_i:])
                    by_tail.setdefault(tail, []).append(ev.event_id)
        elif "#" in ev.event_id:
            suf = ev.event_id.split("#", 1)[1]
            by_suffix.setdefault(suf, []).append(ev.event_id)
            by_suffix.setdefault(f"#{suf}", []).append(ev.event_id)

    resolved: list[str] = []
    missing: list[str] = []
    ambiguous: dict[str, list[str]] = {}
    seen_resolved: set[str] = set()

    def _add_resolved(eid: str) -> None:
        if eid not in seen_resolved:
            seen_resolved.add(eid)
            resolved.append(eid)

    for raw in requested_ids:
        rid = raw.strip()
        if rid in by_exact:
            _add_resolved(by_exact[rid])
            continue
        candidate_suf = rid.split("::", 1)[1] if "::" in rid else (rid.split("#", 1)[1] if "#" in rid else rid)
        matches = by_suffix.get(rid) or by_suffix.get(candidate_suf) or []
        if len(matches) == 1:
            _add_resolved(matches[0])
            continue
        if len(matches) > 1:
            missing.append(rid)
            ambiguous[rid] = matches[:8]
            continue
        tail_matches = by_tail.get(candidate_suf, [])
        if len(tail_matches) == 1:
            _add_resolved(tail_matches[0])
            continue
        if len(tail_matches) > 1:
            missing.append(rid)
            ambiguous[rid] = tail_matches[:8]
            continue
        missing.append(rid)
    return resolved, missing, ambiguous


# ---------------------------------------------------------------------------
# Stateful MCP Server Instance (Blue-Team Confinement + LRU Sessions)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _FileFingerprint:
    label: str
    real_path: str
    mtime_ns: int
    sha256: str
    charset: str = ""  # if it is an older one than Unicode


@dataclass
class _SessionRecord:
    session_id: str
    files: tuple[str, ...]
    session: FrozenPrefixSession
    task: str
    fingerprints: tuple[_FileFingerprint, ...] = ()
    tap_digest: str = ""
    seen_note_lines: set[str] = field(default_factory=set)
    event_last_turn: dict[str, int] = field(default_factory=dict)
    last_band_ref: list[str] = field(default_factory=list)
    envelope_state: dict[str, Any] = field(default_factory=dict)


@dataclass
class _LeftOut:
    """The files in folders that a call did not take. Without a word on them, part of a project passes for all of it."""

    more: int = 0  # over the limit
    limit: str = ""  # what a call takes
    too_large: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)

    def note(self, *, names: bool = True) -> str:
        parts = []
        if self.more:
            count = f"{self.more:,}{'+' if self.more >= MAX_COUNTED_LEFT_OUT else ''}"
            parts.append(f"{count} more {'file' if self.more == 1 else 'files'}: {self.limit}. Name folders or files to see others")
        for files, why in ((self.too_large, "too large"), (self.unreadable, "can't be read")):
            if files:
                shown = ", ".join(files[:5]) + (f" and {len(files) - 5:,} more" if len(files) > 5 else "")
                parts.append(f"{shown if names else len(files)} ({why})")
        return "; ".join(parts)


def _but(left: _LeftOut) -> str:
    """For an error: the files that are there, but too large or not readable."""
    note = left.note()
    return f", but {note}" if note else ""


def _says_what_it_left_out(tool: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    """For a tool that takes folders: its answer has ``files_left_out`` if it did not take all of their files."""

    @functools.wraps(tool)
    def run(self: "PrismMCPServer", arguments: dict[str, Any]) -> dict[str, Any]:
        left_out = _LeftOut()
        result = tool(self, arguments, left_out)
        note = left_out.note(names=arguments.get("blind") is not True)
        return {**result, "files_left_out": note} if note else result

    return run


# Packed identifiers are scoped to canonical paths even when event labels are
# shorter, e.g. the same relative path in two allowed repositories.
def _packed_names(events: Sequence[SkeletonEvent]) -> tuple[str, ...]:
    names = tuple(e.event_id.removeprefix(e.path) for e in events)
    if not names or any(not name for name in names) or len(set(names)) != len(names):
        raise ValueError("Empty or ambiguous identifier set. Use a regular skeleton and line ranges.")
    return names


def _packed_records(packet: str) -> dict[str, tuple[str, tuple[str, ...] | str]]:
    if not isinstance(packet, str) or len(packet) > 4 * MAX_BUDGET_TOKENS + 2:
        raise ValueError("Invalid or oversized packed_ids")
    return unpack_files(packet, max_files=MAX_FILES_PER_CALL)


def _packed_value(events: Sequence[SkeletonEvent], text: str, floor: int | None) -> tuple[str, ...] | str:
    if floor is None:
        return _packed_names(events)
    if estimate_tokens(text) <= floor:
        return text
    try:
        names = _packed_names(events)
    except ValueError:
        return text
    if any("\n" in name for name in names) or sum(len(k.encode()) + 1 for k in names) >= len(text.encode()):
        return text
    return names


_SYMBOL_BOUNDARY_KINDS: frozenset[str] = frozenset({"func", "async_func", "method", "class", "heading"})


def _resolved_path_fields(
    fingerprints: Sequence[_FileFingerprint],
    allowed_roots: Sequence[str],
) -> dict[str, Any]:
    """Return canonical resolved-path metadata (`resolved_path` and `resolved_paths`) for non-blind responses."""
    if not fingerprints:
        return {}
    resolved_map = {fp.label: fp.real_path for fp in fingerprints}
    if len(fingerprints) == 1:
        resolved_single = fingerprints[0].real_path
    else:
        try:
            resolved_single = os.path.commonpath([fp.real_path for fp in fingerprints])
        except ValueError:
            resolved_single = allowed_roots[0] if allowed_roots else fingerprints[0].real_path
    return {"resolved_path": resolved_single, "resolved_paths": resolved_map}


def _effective_symbol_bounds(events: Sequence[SkeletonEvent]) -> list[tuple[SkeletonEvent, int, int]]:
    """Return `(event, start_line, full_end_line)` for symbol boundaries (functions, methods, classes, headings)."""
    ordered = sorted(events, key=lambda e: (e.path, e.start_line, len(e.event_id)))
    out: list[tuple[SkeletonEvent, int, int]] = []
    n = len(ordered)
    for idx, ev in enumerate(ordered):
        if ev.kind not in _SYMBOL_BOUNDARY_KINDS:
            continue
        if ev.container_end_line > 0:
            # Extractor already computed exact lexical container end (e.g. C++/Java/Rust/Ruby/C#/Kotlin/Swift/PHP);
            # never stretch past it onto external out-of-line methods like C++ `Foo::bar()`.
            end = max(ev.end_line, ev.container_end_line)
        elif ev.kind == "class" and Path(ev.path).suffix.lower() != ".go":
            # Walk lexically contiguous child members in source order (e.g. Python class methods/attrs);
            # stop at the first non-child sibling so external methods never swallow unrelated symbols.
            end = ev.end_line
            prefix = ev.event_id + "."
            for j in range(idx + 1, n):
                m = ordered[j]
                if m.path != ev.path or not m.event_id.startswith(prefix):
                    break
                end = max(end, m.end_line, m.container_end_line)
        else:
            end = ev.end_line
        if ev.start_line >= 1 and end >= ev.start_line:
            out.append((ev, ev.start_line, end))
    return out


def _detect_cut_symbols(
    s_ln: int,
    e_ln: int,
    sym_bounds: Sequence[tuple[SkeletonEvent, int, int]],
) -> list[tuple[SkeletonEvent, int, int]]:
    """Return symbols intersected and cut mid-body by `[s_ln, e_ln]`, preferring inner methods over enclosing classes."""
    overlapping = [(ev, a, b) for ev, a, b in sym_bounds if s_ln <= b and e_ln >= a]
    if not overlapping:
        return []
    cut_inner = [
        (ev, a, b)
        for ev, a, b in overlapping
        if ev.kind != "class" and (a < s_ln or b > e_ln)
    ]
    if cut_inner:
        return cut_inner
    covered_inner = [
        (ev, a, b)
        for ev, a, b in overlapping
        if ev.kind != "class" and a >= s_ln and b <= e_ln
    ]
    cut_classes: list[tuple[SkeletonEvent, int, int]] = []
    for ev, a, b in overlapping:
        if ev.kind != "class" or not (a < s_ln or b > e_ln):
            continue
        # Selecting a complete method (or contiguous complete methods) strictly inside a class
        # below the class header is symbol-aligned, not a mid-symbol truncation.
        has_covered_child = any(
            m_ev.event_id.startswith(ev.event_id + ".")
            for m_ev, _, _ in covered_inner
        )
        if has_covered_child and s_ln > ev.end_line:
            continue
        cut_classes.append((ev, a, b))
    return cut_classes


def _primary_symbol_bounds(
    s_ln: int,
    e_ln: int,
    cut_syms: Sequence[tuple[SkeletonEvent, int, int]],
) -> dict[str, Any]:
    """Select the primary cut symbol (largest line overlap with `[s_ln, e_ln]`) as `{id, start_line, end_line}`."""
    best_ev, best_a, best_b = max(
        cut_syms,
        key=lambda item: (min(e_ln, item[2]) - max(s_ln, item[1]) + 1, -item[1], -(item[2] - item[1])),
    )
    return {"id": best_ev.event_id, "start_line": best_a, "end_line": best_b}


def _extract_directed_call_edges(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
) -> dict[str, tuple[str, ...]]:
    """Build AST-scoped directed call edges for Python files, with lexical fallback for non-Python files."""
    out_edges, _ = extract_ast_seam_edges(events, sources_by_path)
    return {
        src_id: tuple(sorted({dst_id for dst_id, _ in targets}))
        for src_id, targets in out_edges.items()
        if targets
    }


def _format_numbered_source(source: str, start_line: int, end_line: int | None = None) -> str:
    """Format hydrated source lines with compact 1-indexed `L<n>: <line>` prefixes."""
    if not source and start_line < 1:
        return ""
    lines = split_source_lines(source) if source else []
    if end_line is not None and start_line >= 1 and end_line >= start_line:
        expected = end_line - start_line + 1
        if len(lines) < expected:
            lines.extend([""] * (expected - len(lines)))
    return "\n".join(f"L{start_line + idx}: {ln}" for idx, ln in enumerate(lines))


def _fallback_span(path: str, text: str, allow_large: bool) -> dict[str, Any]:
    """Retain exact line endings and the final newline, even for an empty file."""
    tokens = estimate_tokens(text)
    if text:
        breaks = text.count("\n") + text.count("\r") - text.count("\r\n")
        start_line = 1
        lines = breaks + int(not text.endswith(("\n", "\r")))
    else:
        start_line = 0
        lines = 0
    span = {
        "path": path, "event_id": path + "#source", "tokens": tokens,
        "start_line": start_line, "end_line": lines,
    }
    result = {"ok": True, "path": path, "fallback": True, "missing_ids": [], "partial": False}
    if tokens > LARGE_CONTAINER_TOKENS and not allow_large:
        return {
            **result, "spans": [], "total_tokens": 0,
            "guarded_containers": [{**span, "hint": "Request lines or use allow_large=true."}],
        }
    return {**result, "spans": [{**span, "source": text}], "total_tokens": tokens}


def _packed_selection(
    names: tuple[str, ...], events: Sequence[SkeletonEvent], requested: Sequence[str],
) -> list[str]:
    """Only exact names or 1-based ordinals. Never autocorrect a packed lookup."""
    if len(requested) > 32:
        raise ValueError("Request at most 32 packed IDs at a time")
    exact = {name: e.event_id for name, e in zip(names, events)}
    selected: list[str] = []
    for key in requested:
        if key in exact:
            selected.append(exact[key])
        elif re.fullmatch(r"@[1-9][0-9]{0,8}", key) and int(key[1:]) <= len(events):
            selected.append(events[int(key[1:]) - 1].event_id)
        else:
            raise ValueError("Unknown packed identifier or ordinal")
    return list(dict.fromkeys(selected))


def _own_files() -> set[tuple[str, int, int]] | None:
    """Prism's own files, when each was written, and its size. That changes when pip or git puts another version there."""
    try:
        with os.scandir(os.path.dirname(__file__)) as entries:
            found: set[tuple[str, int, int]] = set()
            for e in entries:
                if not e.name.endswith(".py"):
                    continue
                try:
                    st = e.stat()
                except OSError:
                    continue
                found.add((e.name, st.st_mtime_ns, st.st_size))
            return found
    except OSError:  # run from a zip file or directory unreadable
        return None


def _strip_none_args(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize explicit `None` optional arguments as omitted (required args still validate fail-closed)."""
    return {k: v for k, v in arguments.items() if v is not None}


def _coerce_paths_arg(arguments: Mapping[str, Any]) -> Any:
    """Coerce missing `paths` when an agent guesses `path`/`file`/`file_path`/`files`/`file_paths`; keep bare string `paths` rejected with a hint."""
    raw = arguments.get("paths")
    if raw is None:
        for alias in ("files", "file_paths", "path", "file", "file_path"):
            cand = arguments.get(alias)
            if isinstance(cand, str) and cand.strip():
                return [cand.strip()]
            if isinstance(cand, list) and cand and all(isinstance(x, str) and x.strip() for x in cand):
                return [x.strip() for x in cand]
        return None
    if isinstance(raw, str):
        example = raw.strip() or "src/app.py"
        raise ValueError(f"'paths' must be a list of file path strings (got str); pass {{\"paths\": [{example!r}]}}.")
    return raw


def _coerce_single_path_arg(arguments: Mapping[str, Any]) -> Any:
    """Coerce common single-file aliases (`file_path`, `file`, or 1-element `paths`) when `path` is omitted."""
    raw = arguments.get("path")
    if raw is not None:
        return raw
    for alias in ("file_path", "file"):
        cand = arguments.get(alias)
        if isinstance(cand, str) and cand.strip():
            return cand.strip()
    raw_paths = arguments.get("paths")
    if isinstance(raw_paths, list) and raw_paths:
        if len(raw_paths) == 1 and isinstance(raw_paths[0], str) and raw_paths[0].strip():
            return raw_paths[0].strip()
        if len(raw_paths) > 1:
            raise ValueError(
                f"This tool takes a single 'path' string (got {len(raw_paths)} items in 'paths'); "
                f"call once per file with {{\"path\": {raw_paths[0]!r}}}."
            )
    return None


def _coerce_hydrate_lines(arguments: Mapping[str, Any], *, packed: bool) -> list[str]:
    """Accept canonical `'10-45'` strings plus natural `[[10, 45]]`, `[10]`, `start_line`/`end_line` shapes."""
    raw_lines = arguments.get("lines")
    if raw_lines is None or raw_lines == []:
        if not packed and ("start_line" in arguments or "end_line" in arguments):
            s_val = arguments.get("start_line")
            e_val = arguments.get("end_line", s_val)
            if (
                isinstance(s_val, bool)
                or not isinstance(s_val, int)
                or s_val < 1
                or isinstance(e_val, bool)
                or not isinstance(e_val, int)
                or e_val < 1
            ):
                raise ValueError("Invalid 'start_line'/'end_line'; use 'lines': ['10-45'] (1-based integers).")
            return [f"{s_val}-{e_val}" if e_val != s_val else str(s_val)]
        return []

    if isinstance(raw_lines, str) and raw_lines.strip():
        raw_seq: list[Any] = [raw_lines.strip()]
    elif isinstance(raw_lines, list):
        raw_seq = raw_lines
    else:
        raise ValueError("'lines' must be a list of line ranges like ['10-45'] (or pairs like [[10, 45]]).")

    if len(raw_seq) > 32:
        raise ValueError("Too many line ranges (max 32 per call).")

    out: list[str] = []
    for item in raw_seq:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        elif isinstance(item, int) and not isinstance(item, bool) and item >= 1:
            out.append(str(item))
        elif isinstance(item, (list, tuple)) and len(item) in (1, 2):
            if all(isinstance(v, int) and not isinstance(v, bool) and v >= 1 for v in item):
                out.append(f"{item[0]}-{item[1]}" if len(item) == 2 else str(item[0]))
            else:
                raise ValueError("'lines' pairs must be 1-based positive integers, e.g. lines=[[10, 45]] or ['10-45'].")
        elif isinstance(item, Mapping):
            s_v = item.get("start_line", item.get("start"))
            e_v = item.get("end_line", item.get("end", s_v))
            if (
                isinstance(s_v, int)
                and not isinstance(s_v, bool)
                and s_v >= 1
                and isinstance(e_v, int)
                and not isinstance(e_v, bool)
                and e_v >= 1
            ):
                out.append(f"{s_v}-{e_v}" if e_v != s_v else str(s_v))
            else:
                raise ValueError("'lines' range objects need positive int start/end, e.g. lines=['10-45'].")
        else:
            raise ValueError("'lines' must be line range strings like ['10-45'] (or pairs like [[10, 45]]).")
    return out


class PrismMCPServer:
    """Blue-Team-hardened MCP server holding root confinement and LRU-bounded sessions."""

    def __init__(
        self,
        allowed_roots: Sequence[str] | None = None,
        *,
        env: Mapping[str, str] | None = None,
        max_sessions: int = MAX_SESSIONS,
        debug: bool = False,
        audit_log: str | Path | None = None,
        audit_model: str = "",
        audit_agent: str = "",
        audit_session: str = "",
        enable_ac_tool: bool | None = None,
    ) -> None:
        self.allowed_roots: tuple[str, ...] = _resolve_roots(allowed_roots, env=env)
        self._root_aliases: dict[str, str] = _build_root_aliases(self.allowed_roots)
        self.max_sessions = max(1, int(max_sessions))
        self.debug = bool(debug)
        self._files_at_start = _own_files()
        self._lock = threading.RLock()
        self._sessions: OrderedDict[str, _SessionRecord] = OrderedDict()
        env_src = env if env is not None else os.environ
        cache_db_env = env_src.get("PRISM_SUMMARY_CACHE_DB", "").strip()
        self._summary_cache: SummaryBlockCache | None = SummaryBlockCache(cache_db_env) if cache_db_env else None
        self._mem_event_cache: OrderedDict[tuple[str, str], tuple[SkeletonEvent, ...]] = OrderedDict()
        self._last_node_ids: dict[str, str] = {}

        audit_path_raw = str(audit_log).strip() if audit_log is not None else env_src.get("PRISM_AUDIT_LOG", "").strip()
        self._audit_ledger: PrismAuditLedger | None = (
            PrismAuditLedger(
                audit_path_raw,
                model=audit_model or env_src.get("PRISM_AUDIT_MODEL", "").strip(),
                agent=audit_agent or env_src.get("PRISM_AUDIT_AGENT", "").strip(),
                session_id=audit_session or env_src.get("PRISM_AUDIT_SESSION", "").strip(),
                visibility="mcp_blackbox",
            )
            if audit_path_raw
            else None
        )

        self._typo_corrector = TypoCorrector()
        self._single_flight = SingleFlightCoalescer()
        self._neg_cache = NegativeLookupCache()
        self._neg_file_shas: dict[str, str] = {}
        self._packet_cache = BoundedSlackPacketCache()

        if enable_ac_tool is not None and type(enable_ac_tool) is not bool:
            raise ValueError("'enable_ac_tool' must be a boolean or None.")
        self.enable_ac_tool: bool = (
            enable_ac_tool
            if enable_ac_tool is not None
            else env_src.get("PRISM_MCP_ENABLE_AC", "").strip().lower() in ("1", "true", "yes")
        )

        self._tool_handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "prism_skeleton": self.tool_prism_skeleton,
            "prism_hydrate": self.tool_prism_hydrate,
            "prism_session": self.tool_prism_session,
            "prism_spectrum": self.tool_prism_spectrum,
            "prism_packet": self.tool_prism_packet,
            "prism_log": self.tool_prism_log,
            "prism_binary": self.tool_prism_binary,
        }
        if self.enable_ac_tool:
            self._tool_handlers["prism_ac"] = self.tool_prism_ac

    def _extract_cached_events(self, source: str, label: str) -> tuple[SkeletonEvent, ...]:
        """PoCL SHA-256 + Audacity MinMaxRMS cached event extraction for code files."""
        suf = Path(label).suffix.lower()
        if suf in LEDGER_SUFFIXES or suf in _MD_SUFFIXES:
            return _extract_file_events(source, label)
        sha = hashlib.sha256(source.encode("utf-8", errors="replace")).hexdigest()
        mkey = (sha, label)
        with self._lock:
            cached = self._mem_event_cache.get(mkey)
            if cached is not None:
                self._mem_event_cache.move_to_end(mkey)
                return cached
        if self._summary_cache is not None:
            evs = self._single_flight.do(mkey, lambda: self._summary_cache.get_or_extract(source, label)[0])
        else:
            evs = self._single_flight.do(mkey, lambda: _extract_file_events(source, label))
        with self._lock:
            self._mem_event_cache[mkey] = evs
            while len(self._mem_event_cache) > 256:
                self._mem_event_cache.popitem(last=False)
        return evs

    def _log(self, msg: str, *, always: bool = False) -> None:
        if not (self.debug or always):
            return
        try:
            sys.stderr.write(f"[prism-mcp] {msg}\n")
            sys.stderr.flush()
        except (AttributeError, OSError, ValueError):  # nobody reads it
            pass

    def _record_audit_call(
        self,
        tool_name: str,
        raw_args: Mapping[str, Any] | None,
        response: Mapping[str, Any] | None,
        *,
        is_error: bool = False,
        error_text: str = "",
        elapsed_ms: int | None = None,
    ) -> None:
        if self._audit_ledger is None:
            return
        try:
            self._audit_ledger.record_tool_call(
                tool_name,
                raw_args,
                response,
                is_error=is_error,
                error_text=error_text,
                elapsed_ms=elapsed_ms,
            )
        except Exception as exc:
            self._log(f"audit ledger write warning: {type(exc).__name__}: {exc}")

    def _canonical_label(self, real_path: str, matched_root: str) -> str:
        rel = Path(os.path.relpath(real_path, matched_root)).as_posix()
        if len(self.allowed_roots) == 1:
            return rel
        return f"{self._root_aliases[matched_root]}/{rel}"

    def _compact_event_label(self, real_path: str, matched_root: str) -> str:
        """Compute a compact repo-relative (or root-relative) label for event IDs.

        Avoids burning ~35% of skeleton tokens on worktree container prefixes like
        ``repo-worktrees/<worktree>/...`` while staying strictly inside ``matched_root``.
        """
        cur = os.path.dirname(real_path)
        while _is_within_root(cur, matched_root):
            if os.path.exists(os.path.join(cur, ".git")):
                return Path(os.path.relpath(real_path, cur)).as_posix()
            if cur == matched_root:
                break
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent
        return Path(os.path.relpath(real_path, matched_root)).as_posix()

    def _outside_roots_error(self) -> SecurityError:
        """Return a fail-closed outside-root SecurityError naming configured allowed_roots (zero secret/outside leakage)."""
        roots_hint = ", ".join(str(r).replace("\r", " ").replace("\n", " ") for r in self.allowed_roots)
        return SecurityError(
            f"Access denied: path escapes allowed roots (allowed_roots=[{roots_hint}])."
        )

    def _resolve_allowed_file_with_root(self, raw_path: str) -> tuple[str, str, str]:
        """Resolve ``raw_path`` into ``(canonical_label, real_abs_path, matched_root)``.

        Checks null bytes, unconditional deny-list (on BOTH logical and resolved realpath),
        and ``os.path.realpath`` root confinement BEFORE touching file contents.
        Never leaks host paths outside allowed roots in error strings.
        """
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("Path must be a non-empty string.")
        if "\x00" in raw_path:
            raise SecurityError("Access denied: invalid path.")

        cleaned = _drive_path(raw_path.strip())

        # Check unconditional deny-list on the raw/logical path FIRST (catches non-existent .env / .claude/projects / .xlsx)
        if _matches_deny_list(cleaned):
            raise SecurityError("Access denied: path matches security deny-list.")

        expanded = os.path.expanduser(cleaned)
        if expanded != cleaned and _matches_deny_list(expanded):
            raise SecurityError("Access denied: path matches security deny-list.")
        if _on_another_host(expanded, self.allowed_roots):
            raise self._outside_roots_error()

        if os.path.isabs(expanded):
            real = os.path.realpath(expanded)
            matched_root: str | None = None
            for root in self.allowed_roots:
                if _is_within_root(real, root):
                    matched_root = root
                    break
            if matched_root is None:
                raise self._outside_roots_error()
            if _matches_deny_list(real):
                raise SecurityError("Access denied: path matches security deny-list.")
            if not os.path.exists(real):
                raise FileNotFoundError(f"File not found within allowed roots: {self._canonical_label(real, matched_root)}")
            return self._canonical_label(real, matched_root), real, matched_root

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
                    # Immediate refusal if an actual symlink in this root escapes confinement
                    if os.path.lexists(cand):
                        raise self._outside_roots_error()
                    saw_escape = True
                    continue
                if _matches_deny_list(real):
                    raise SecurityError("Access denied: path matches security deny-list.")
                label = self._canonical_label(real, root)
                if os.path.exists(real):
                    return label, real, root
                if first_valid_missing is None:
                    first_valid_missing = (label, real)

        if saw_escape:
            raise self._outside_roots_error()
        if first_valid_missing is not None:
            raise FileNotFoundError(f"File not found within allowed roots: {first_valid_missing[0]}")
        raise self._outside_roots_error()

    def _resolve_allowed_file(self, raw_path: str) -> tuple[str, str]:
        label, real, _ = self._resolve_allowed_file_with_root(raw_path)
        return label, real

    def _read_safe_file_meta(self, raw_path: str) -> tuple[str, str, str, int, _FileFingerprint]:
        """Validate and read a single bounded text file.

        Returns ``(canonical_label, compact_event_label, text, byte_len, fingerprint)``.
        """
        label, real, matched_root = self._resolve_allowed_file_with_root(raw_path)
        try:
            st = os.stat(real)
        except OSError as exc:
            raise FileNotFoundError(f"Unable to read file: {label}") from exc

        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Path is not a regular file: {label}")
        file_cap = MAX_MD_FILE_BYTES if Path(real).suffix.lower() in _MD_SUFFIXES else MAX_FILE_BYTES
        if st.st_size > file_cap:
            raise ValueError(f"File {label!r} exceeds per-file size limit ({file_cap:,} bytes).")

        try:
            with open(real, "rb") as fh:
                raw = fh.read(file_cap + 1)
        except OSError as exc:
            raise FileNotFoundError(f"Unable to read file: {label} ({exc.strerror or type(exc).__name__})") from exc
        if len(raw) > file_cap:
            raise ValueError(f"File {label!r} exceeds per-file size limit ({file_cap:,} bytes).")
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")) and not raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
            charset = ""
            try:
                text = raw.decode("utf-16")
            except UnicodeDecodeError as exc:
                raise ValueError(f"Binary file refused: {label}") from exc
            if "\x00" in text[:4096]:
                raise ValueError(f"Binary file refused: {label}")
        else:
            if b"\x00" in raw[:8192]:
                raise ValueError(f"Binary file refused: {label}")
            text, charset = decoded(raw)
        compact = self._compact_event_label(real, matched_root)
        fp = _FileFingerprint(
            label=label,
            real_path=real,
            mtime_ns=st.st_mtime_ns,
            sha256=hashlib.sha256(raw).hexdigest(),
            charset=charset,
        )
        return label, compact, text, len(raw), fp

    def _read_safe_file(self, raw_path: str) -> tuple[str, str, int]:
        """Validate and read a single bounded text file -> ``(label, text, byte_len)``."""
        label, _, text, byte_len, _ = self._read_safe_file_meta(raw_path)
        return label, text, byte_len

    def _expand_directory_entries(
        self,
        raw_path: str,
        max_count: int,
        left_out: _LeftOut | None = None,
        named: frozenset[str] = frozenset(),
        seen: set[str] | None = None,
    ) -> list[str]:
        """Safely expand a directory argument into bounded, sorted, non-sensitive source files.

        ``left_out`` takes note of the others. ``named`` are files that the call has already.
        """
        left = _LeftOut() if left_out is None else left_out
        seen_files = set(named) if seen is None else seen
        label, real, matched_root = self._resolve_allowed_file_with_root(raw_path)
        if not os.path.isdir(real):
            return [raw_path]
        found: list[str] = []
        has_named = False
        more_here = 0
        before_tl = len(left.too_large)
        before_ur = len(left.unreadable)

        def _shut(exc: OSError) -> None:
            if not exc.filename:
                return
            fn = os.fspath(exc.filename)
            if _matches_deny_list(fn):
                return
            lbl = f"{self._canonical_label(fn, matched_root)}/"
            if lbl not in left.unreadable:
                left.unreadable.append(lbl)

        for dirpath, dirnames, filenames in walk_folders(real, onerror=_shut):
            rel_parts = set(Path(os.path.relpath(dirpath, real)).parts)
            inside_src = bool(rel_parts & _DIR_EXPAND_SOURCE_ANCESTORS)
            # Prune hidden/build/denied directories in-place before descending
            kept_dirs: list[str] = []
            for d in sorted(dirnames):
                if d in _DIR_EXPAND_SKIP_DIRS or d.startswith("."):
                    continue
                if d in _DIR_EXPAND_BUILD_OUT_DIRS and not inside_src:
                    continue
                cand_d = os.path.join(dirpath, d)
                real_d = os.path.realpath(cand_d)
                if not _is_within_root(real_d, matched_root) or _matches_deny_list(cand_d) or _matches_deny_list(real_d):
                    continue
                kept_dirs.append(d)
            dirnames[:] = kept_dirs
            for fn in sorted(filenames):
                fn_low = fn.lower()
                if (
                    Path(fn).suffix.lower() not in _DIR_EXPAND_SUFFIXES
                    and fn not in SUPPORTED_SKELETON_FILENAMES
                    and not fn.startswith("Kconfig.")
                    and not fn_low.endswith(("_defconfig", "-defconfig"))
                    and not fn_low.startswith("config-")
                ):
                    continue
                cand_f = os.path.join(dirpath, fn)
                if os.path.islink(cand_f):
                    continue
                real_f = os.path.realpath(cand_f)
                if not _is_within_root(real_f, matched_root) or _matches_deny_list(cand_f) or _matches_deny_list(real_f):
                    continue
                if real_f in seen_files:
                    has_named = True
                    continue
                try:
                    st = os.stat(real_f)
                except OSError:
                    seen_files.add(real_f)
                    left.unreadable.append(self._canonical_label(real_f, matched_root))
                    continue
                file_cap = MAX_MD_FILE_BYTES if Path(real_f).suffix.lower() in _MD_SUFFIXES else MAX_FILE_BYTES
                if not stat.S_ISREG(st.st_mode) or st.st_size == 0:
                    continue
                if st.st_size > file_cap:
                    seen_files.add(real_f)
                    left.too_large.append(self._canonical_label(real_f, matched_root))
                    continue
                if len(found) >= max_count:
                    seen_files.add(real_f)
                    left.more += 1
                    more_here += 1
                    if left.more >= MAX_COUNTED_LEFT_OUT:
                        return found
                    continue
                try:
                    with open(real_f, "rb") as _fh:
                        _head = _fh.read(8192)
                except OSError:
                    seen_files.add(real_f)
                    left.unreadable.append(self._canonical_label(real_f, matched_root))
                    continue
                if b"\x00" in _head and not (
                    _head.startswith((b"\xff\xfe", b"\xfe\xff"))
                    and not _head.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff"))
                ):
                    continue
                seen_files.add(real_f)
                found.append(real_f)
        if not (found or has_named or more_here):
            here = _LeftOut(too_large=left.too_large[before_tl:], unreadable=left.unreadable[before_ur:])
            raise ValueError(f"Directory {label!r} contains no supported non-sensitive source files{_but(here)}.")
        return found

    def _focus_packet_paths(
        self,
        raw_paths: Any,
        task: str,
        *,
        focus_top_k: int | None = None,
        min_files: int = 1,
        left_out: _LeftOut | None = None,
    ) -> tuple[Any, dict[str, Any] | None]:
        """Focus directory/multi-file inputs via N-Lambdaphone before packet compression.

        - ``focus_top_k == 0``: explicit opt-out (returns ``raw_paths`` unchanged).
        - ``focus_top_k is None`` and no directory in ``raw_paths``: preserves explicit file list unchanged.
        - Directory input (auto) or ``focus_top_k >= 1``: collects Blue-Team-sanitized candidates
          (confined to ``allowed_roots`` and filtered by ``_matches_deny_list``) and ranks them with
          ``focus_lambdaphones`` (+ git co-change when available).
        """
        if focus_top_k == 0:
            return raw_paths, None
        if not isinstance(raw_paths, list) or not raw_paths:
            return raw_paths, None
        if len(raw_paths) > MAX_FILES_PER_CALL:
            return raw_paths, None

        resolved_items: list[tuple[str, str, str, bool]] = []
        has_dir = False
        for item in raw_paths:
            if not isinstance(item, str) or not item.strip():
                return raw_paths, None
            _, real_probe, matched_root = self._resolve_allowed_file_with_root(item)
            is_dir = os.path.isdir(real_probe)
            if is_dir:
                has_dir = True
            resolved_items.append((item, real_probe, matched_root, is_dir))

        if not has_dir and focus_top_k is None:
            return raw_paths, None

        explicit_reals: list[str] = []
        candidate_reals: list[tuple[str, str, bool]] = []  # (real_path, matched_root, from_dir)
        seen_reals: set[str] = set()
        left = _LeftOut() if left_out is None else left_out
        left.limit = f"prism_packet compares up to {MAX_FOCUS_SCAN_FILES} files and {MAX_FOCUS_SCAN_BYTES // 1_000_000} MB"
        named = frozenset(real_probe for _, real_probe, _, is_dir in resolved_items if not is_dir)
        walked_seen: set[str] = set(named)
        for item, real_probe, matched_root, is_dir in resolved_items:
            if is_dir:
                room = MAX_FOCUS_SCAN_FILES - len(named | seen_reals)
                for fp_str in self._expand_directory_entries(item, room, left, named, seen=walked_seen):
                    if fp_str not in seen_reals:
                        seen_reals.add(fp_str)
                        candidate_reals.append((fp_str, matched_root, True))
            else:
                if real_probe not in seen_reals:
                    seen_reals.add(real_probe)
                    candidate_reals.append((real_probe, matched_root, False))
                if real_probe not in explicit_reals:
                    explicit_reals.append(real_probe)

        if not candidate_reals:
            return raw_paths, None

        eff_top_k = focus_top_k if focus_top_k is not None else DEFAULT_FOCUS_TOP_K
        if has_dir and focus_top_k is None and explicit_reals:
            eff_top_k = max(eff_top_k, len(explicit_reals))
        eff_top_k = min(MAX_FILES_PER_CALL, eff_top_k)

        distinct_roots = sorted({mr for _, mr, _ in candidate_reals})
        multi_root = len(distinct_roots) > 1
        root_idx = {mr: i for i, mr in enumerate(distinct_roots)}

        rel_sources: dict[str, str] = {}
        rel_to_real: dict[str, str] = {}
        real_to_rel: dict[str, str] = {}
        scan_bytes = 0
        for real_f, matched_root, from_dir in sorted(candidate_reals, key=lambda cand: cand[2]):  # files that were named first
            if from_dir and scan_bytes >= MAX_FOCUS_SCAN_BYTES:
                left.more += 1
                continue
            try:
                _, _, text, byte_len, _ = self._read_safe_file_meta(real_f)
            except (ValueError, FileNotFoundError) as exc:
                if from_dir:
                    if isinstance(exc, FileNotFoundError):
                        left.unreadable.append(self._canonical_label(real_f, matched_root))
                    continue
                raise
            if scan_bytes + byte_len > MAX_FOCUS_SCAN_BYTES:
                if from_dir and rel_sources:
                    left.more += 1
                    continue
                if not from_dir and not rel_sources:
                    raise ValueError(f"Total read size exceeds focus limit ({MAX_FOCUS_SCAN_BYTES:,} bytes).")
                continue
            rel = os.path.relpath(real_f, matched_root).replace("\\", "/")
            if multi_root:
                rel = f"r{root_idx[matched_root]}/{rel}"
            if rel in rel_sources:
                continue
            scan_bytes += byte_len
            rel_sources[rel] = text
            rel_to_real[rel] = real_f
            real_to_rel[real_f] = rel

        if not rel_sources:
            return raw_paths, None

        cochange = None
        if not multi_root and distinct_roots:
            cochange = build_git_cochange(
                Path(distinct_roots[0]),
                max_commits=120,
                allowed_paths=frozenset(rel_sources.keys()),
            )

        focus_res = focus_lambdaphones(
            task,
            rel_sources,
            cochange=cochange,
            top_k=eff_top_k,
        )

        selected_reals: list[str] = []
        selected_set: set[str] = set()

        def _push(real_f: str) -> None:
            if real_f not in selected_set:
                selected_set.add(real_f)
                selected_reals.append(real_f)

        # Preserve explicitly named anchor files when auto-focusing a mixed [file, dir] call
        if has_dir and focus_top_k is None:
            for rf in explicit_reals:
                if rf in real_to_rel:
                    _push(rf)

        for hit in focus_res.hits:
            if len(selected_reals) >= eff_top_k:
                break
            rf = rel_to_real.get(hit.path)
            if rf:
                _push(rf)

        fallback_reason: str | None = None
        if focus_top_k is None and len(rel_sources) <= eff_top_k:
            # Small directories (<= top_k): keep every file, ordered with N-Lambdaphone hits first
            for rf, _, _ in candidate_reals:
                if rf in real_to_rel:
                    _push(rf)
        elif len(selected_reals) < min_files:
            # Fail-visible top-up (e.g. mode='mid_side' requires >=2 files when dir has >=2)
            if not selected_reals:
                fallback_reason = "no_lexical_hits"
            target_n = eff_top_k if not selected_reals else min(eff_top_k, max(min_files, len(selected_reals)))
            for rf, _, _ in candidate_reals:
                if rf in real_to_rel:
                    _push(rf)
                    if len(selected_reals) >= target_n:
                        break

        meta: dict[str, Any] = {
            "active": True,
            "scanned_files": len(rel_sources),
            "selected_files": len(selected_reals),
            "top_k": eff_top_k,
            "channels": list(focus_res.active_channels),
            "cochange_commits": focus_res.cochange_commits_scanned,
            "hits": [
                {
                    "path": h.path,
                    "score": round(h.score, 4),
                    "channels": {k: round(v, 3) for k, v in h.channel_scores.items()},
                }
                for h in focus_res.hits
            ],
        }
        if focus_res.cochange_error:
            meta["cochange_error"] = focus_res.cochange_error
        if fallback_reason:
            meta["fallback"] = fallback_reason
        return selected_reals, meta

    def _load_paths_detailed(
        self,
        raw_paths: Any,
        left_out: _LeftOut | None = None,
    ) -> tuple[
        list[str],
        dict[str, str],
        dict[str, str],
        dict[str, str],
        dict[str, list[SkeletonEvent]],
        list[SkeletonEvent],
        list[_FileFingerprint],
    ]:
        """Validate, bound, read, and extract skeletons with collision-free compact event labels."""
        if not isinstance(raw_paths, list) or not raw_paths:
            raise ValueError("'paths' must be a non-empty list of file path strings, e.g. {\"paths\": [\"src/app.py\"]}.")
        if len(raw_paths) > MAX_FILES_PER_CALL:
            raise ValueError(f"Too many files ({len(raw_paths)} > {MAX_FILES_PER_CALL}).")

        left = _LeftOut() if left_out is None else left_out
        reals: list[str] = []
        for item in raw_paths:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("Every entry in 'paths' must be a non-empty string.")
            reals.append(self._resolve_allowed_file_with_root(item)[1])
        named = frozenset(real for real in reals if not os.path.isdir(real))  # these have their place, whatever the folders hold
        expanded_inputs: list[tuple[str, bool]] = []
        room = MAX_FILES_PER_CALL - len(named)
        walked_seen: set[str] = set(named)
        for item, real in zip(raw_paths, reals):
            if real in named:
                expanded_inputs.append((item, False))
                continue
            left.limit = f"a call takes up to {MAX_FILES_PER_CALL} files and {MAX_TOTAL_BYTES // 1_000_000} MB"
            taken = self._expand_directory_entries(item, room, left, named, seen=walked_seen)
            room -= len(taken)
            expanded_inputs.extend((fp_str, True) for fp_str in taken)

        loaded: list[tuple[str, str, str, _FileFingerprint]] = []
        seen_canonical: set[str] = set()
        total_bytes = 0

        for item, from_dir in sorted(expanded_inputs, key=lambda pair: pair[1]):  # reserve byte budget for named files first
            try:
                label, compact, text, byte_len, fp = self._read_safe_file_meta(item)
            except (ValueError, FileNotFoundError) as exc:
                if from_dir:
                    if isinstance(exc, FileNotFoundError):
                        left.unreadable.append(self._resolve_allowed_file(item)[0])
                    continue
                raise
            if label in seen_canonical:
                continue
            if total_bytes + byte_len > MAX_TOTAL_BYTES:
                if from_dir and loaded:
                    left.more += 1
                    continue
                raise ValueError(f"Total read size exceeds per-call limit ({MAX_TOTAL_BYTES:,} bytes).")
            total_bytes += byte_len
            seen_canonical.add(label)
            loaded.append((label, compact, text, fp))
        if not loaded:
            raise ValueError("No readable source files found within per-call size limits.")

        compact_counts = Counter(c for _, c, _, _ in loaded)
        canonical_files: list[str] = []
        event_labels: dict[str, str] = {}
        sources_by_canonical: dict[str, str] = {}
        sources_by_event_label: dict[str, str] = {}
        events_by_canonical: dict[str, list[SkeletonEvent]] = {}
        all_events: list[SkeletonEvent] = []
        fingerprints: list[_FileFingerprint] = []

        for label, compact, text, fp in loaded:
            ev_label = label if compact_counts[compact] > 1 else compact
            canonical_files.append(label)
            event_labels[label] = ev_label
            sources_by_canonical[label] = text
            sources_by_event_label[ev_label] = text
            file_events = list(self._extract_cached_events(text, ev_label))
            events_by_canonical[label] = file_events
            all_events.extend(file_events)
            fingerprints.append(fp)

        return (
            canonical_files,
            event_labels,
            sources_by_canonical,
            sources_by_event_label,
            events_by_canonical,
            all_events,
            fingerprints,
        )

    def _check_session_staleness(self, rec: _SessionRecord) -> list[str]:
        """Re-check recorded ``(mtime_ns, sha256)`` fingerprints against disk safely."""
        stale: list[str] = []
        for fp in rec.fingerprints:
            real_now = os.path.realpath(fp.real_path)
            if not any(_is_within_root(real_now, root) for root in self.allowed_roots):
                stale.append(fp.label)
                continue
            if _matches_deny_list(real_now):
                stale.append(fp.label)
                continue
            try:
                st = os.stat(real_now)
                file_cap = MAX_MD_FILE_BYTES if Path(real_now).suffix.lower() in _MD_SUFFIXES else MAX_FILE_BYTES
                if not stat.S_ISREG(st.st_mode) or st.st_size > file_cap:
                    stale.append(fp.label)
                    continue
                with open(real_now, "rb") as fh:
                    raw = fh.read(file_cap + 1)
                if len(raw) > file_cap:
                    stale.append(fp.label)
                    continue
                cur_sha = hashlib.sha256(raw).hexdigest()
                if cur_sha != fp.sha256:
                    stale.append(fp.label)
            except OSError:
                stale.append(fp.label)
        return stale

    # -----------------------------------------------------------------------
    # Tool 1: prism_skeleton
    # -----------------------------------------------------------------------

    @_says_what_it_left_out
    def tool_prism_skeleton(self, arguments: dict[str, Any], left_out: _LeftOut) -> dict[str, Any]:
        return self._tool_prism_skeleton_impl(arguments, left_out, _allow_min_search=True)

    def _tool_prism_skeleton_impl(
        self,
        arguments: dict[str, Any],
        left_out: _LeftOut,
        *,
        _allow_min_search: bool = True,
    ) -> dict[str, Any]:
        arguments = _strip_none_args(arguments)
        raw_paths = _coerce_paths_arg(arguments)
        task = arguments.get("task", "")
        if not isinstance(task, str):
            raise ValueError("'task' must be a string.")

        raw_keys = arguments.get("sidechain_key_ids", [])
        if isinstance(raw_keys, str) and raw_keys.strip():
            raw_keys = [raw_keys.strip()]
        if not isinstance(raw_keys, list) or not all(isinstance(k, str) for k in raw_keys):
            raise ValueError("'sidechain_key_ids' must be a list of strings.")

        band_gains = arguments.get("band_gains")
        rack = _build_gain_rack(band_gains) if band_gains is not None else DEFAULT_MULTIBAND_RACK

        raw_max_tokens = arguments.get("max_tokens")
        if raw_max_tokens is None:
            max_tokens = DEFAULT_SKELETON_MAX_TOKENS
        else:
            if isinstance(raw_max_tokens, bool) or not isinstance(raw_max_tokens, int):
                raise ValueError("'max_tokens' must be an integer.")
            if raw_max_tokens < MIN_MAX_TOKENS or raw_max_tokens > MAX_BUDGET_TOKENS:
                raise ValueError(f"'max_tokens' must be between {MIN_MAX_TOKENS} and {MAX_BUDGET_TOKENS}.")
            max_tokens = raw_max_tokens

        raw_floor = arguments.get("passthrough_below_tokens", DEFAULT_PASSTHROUGH_BELOW_TOKENS)
        if isinstance(raw_floor, bool) or not isinstance(raw_floor, int) or raw_floor < 0:
            raise ValueError("'passthrough_below_tokens' must be an integer >= 0.")
        passthrough_floor = raw_floor

        include_event_ids = arguments.get("include_event_ids", False)
        if not isinstance(include_event_ids, bool):
            raise ValueError("'include_event_ids' must be a boolean.")

        packet_mode = arguments.get("mode", "skeleton")
        if not isinstance(packet_mode, str) or packet_mode not in ("skeleton", "granular", "mid_side", "vocoder", "ambisonic"):
            raise ValueError("'mode' must be one of: skeleton, granular, mid_side, vocoder, ambisonic.")

        window = arguments.get("window", 3)
        if isinstance(window, bool) or not isinstance(window, int) or window < 0 or window > 12:
            raise ValueError("'window' must be an integer between 0 and 12.")

        position_independent = arguments.get("position_independent", False)
        if not isinstance(position_independent, bool):
            raise ValueError("'position_independent' must be a boolean.")

        blind_mode = arguments.get("blind", False)
        if not isinstance(blind_mode, bool):
            raise ValueError("'blind' must be a boolean.")

        (
            files,
            event_labels,
            sources_by_canonical,
            sources_by_ev,
            events_by_canonical,
            all_events,
            fingerprints,
        ) = self._load_paths_detailed(raw_paths, left_out)

        resolved_meta = {} if blind_mode else _resolved_path_fields(fingerprints, self.allowed_roots)

        if "pack" in arguments:
            packing = arguments["pack"]
            if packing not in ("fast", "dense", "lossless"):
                raise ValueError("'pack' must be 'fast', 'dense' or 'lossless'")
            if task or raw_keys or band_gains or packet_mode != "skeleton" or include_event_ids or blind_mode:
                raise ValueError("Packed mode indexes every name. Omit task, filters and blind mode.")
            # Only the explicit lossless mode can put source text into a packet.
            floor = passthrough_floor if packing == "lossless" else None
            records = {
                fp.label: (fp.sha256, _packed_value(
                    events_by_canonical[fp.label], sources_by_canonical[fp.label], floor
                ))
                for fp in fingerprints
            }
            if packing == "lossless":
                packet = pack_files((p, digest, value) for p, (digest, value) in records.items())
            else:
                packet = pack_ids(
                    ((p, (digest, *names)) for p, (digest, names) in records.items()),
                    dense=packing == "dense",
                )
            tokens = estimate_tokens(packet)
            if tokens > max_tokens:
                raise ValueError(f"Packed IDs need {tokens} tokens. Raise max_tokens or split the batch.")
            if _packed_records(packet) != records:
                raise ValueError("Packed file round trip failed")
            fallbacks = [p for p, (_, value) in records.items() if isinstance(value, str)]
            return {
                "ok": True, "mode": "packed_ids", "files": files, "packed_ids": packet,
                "counts": [0 if p in fallbacks else len(records[p][1]) for p in files], "tokens": tokens,
                **resolved_meta,
                **({"fallback_files": fallbacks} if packing == "lossless" else {}),
            }

        _skel_retry_ok = (
            (
                lambda cb: bool(
                    self._tool_prism_skeleton_impl(
                        {**arguments, "max_tokens": cb}, _LeftOut(), _allow_min_search=False
                    ).get("ok")
                )
            )
            if _allow_min_search
            else None
        )

        # Granular Cloud Synthesis mode: cross-file +/-window micro-grains under max_tokens
        if packet_mode == "granular":
            gc = granular_cloud(
                sources_by_ev,
                task,
                window=window,
                budget_tokens=max_tokens,
                blind=blind_mode,
                _include_spans=True,
                _compute_min_req=_allow_min_search,
            )
            out_sgc: dict[str, Any] = {
                "ok": True,
                "mode": "granular",
                "task": task,
                "files": files,
                **resolved_meta,
                "files_hit": gc["files_hit"],
                "raw_tokens": gc["raw_tokens"],
                "packet_tokens": gc["cloud_tokens"],
                "budget_tokens": max_tokens,
                "compression_ratio": gc["compression_ratio"],
                "savings_pct": gc["savings_pct"],
                "truncated": gc["truncated"],
                "grains_total": gc["grains_total"],
                "grains_included": gc["grains_included"],
                "deduped_grains": gc["deduped_grains"],
                "packet": gc["cloud"],
                "_grain_spans": gc.get("_grain_spans"),
                "_min_required_tokens": gc.get("_min_required_tokens", 0),
            }
            if blind_mode:
                out_sgc["blind"] = True
                out_sgc["blind_file_map"] = gc.get("blind_file_map", {})
            res_sgc = _enforce_packet_mode_budget(
                out_sgc, max_tokens, blind=blind_mode, retry_ok_fn=_skel_retry_ok, is_probe=not _allow_min_search
            )
            return _scrub_blind_payload(res_sgc, files=files, event_labels=event_labels, all_events=all_events) if blind_mode else res_sgc

        # Ch. 9 Mid/Side (M/S) Matrix mode: shared core emitted ONCE (Mid) + unique deltas per file (Side)
        if packet_mode == "mid_side":
            ev_by_ev_lbl = {event_labels[lbl]: events_by_canonical[lbl] for lbl in files}
            ms = mid_side_encode(
                sources_by_ev, ev_by_ev_lbl, task=task, budget_tokens=max_tokens, blind=blind_mode, _include_internal=True
            )
            res_sms = _enforce_packet_mode_budget(
                {
                    "ok": True,
                    "mode": "mid_side",
                    "task": task,
                    "files": files,
                    **resolved_meta,
                    "budget_tokens": max_tokens,
                    **ms,
                },
                max_tokens,
                blind=blind_mode,
                retry_ok_fn=_skel_retry_ok,
                is_probe=not _allow_min_search,
            )
            return _scrub_blind_payload(res_sms, files=files, event_labels=event_labels, all_events=all_events) if blind_mode else res_sms

        # Ch. 9 First-Order 3D Ambisonics B-Format (W, X, Y, Z) mode
        if packet_mode == "ambisonic":
            ev_by_ev_lbl = {event_labels[lbl]: events_by_canonical[lbl] for lbl in files}
            amb = ambisonic_bformat_encode(
                sources_by_ev, ev_by_ev_lbl, task=task, budget_tokens=max_tokens, blind=blind_mode, _include_internal=True
            )
            res_samb = _enforce_packet_mode_budget(
                {
                    "ok": True,
                    "mode": "ambisonic",
                    "task": task,
                    "files": files,
                    **resolved_meta,
                    "budget_tokens": max_tokens,
                    **amb,
                },
                max_tokens,
                blind=blind_mode,
                retry_ok_fn=_skel_retry_ok,
                is_probe=not _allow_min_search,
            )
            return _scrub_blind_payload(res_samb, files=files, event_labels=event_labels, all_events=all_events) if blind_mode else res_samb

        # Ch. 8 Channel Vocoder + Ch. 5 Ring-Mod Diff mode: paths[0] modulates paths[1:] (or task modulates paths[0])
        if packet_mode == "vocoder":
            if len(files) >= 2:
                mod_lbl = files[0]
                mod_ev_lbl = event_labels[mod_lbl]
                mod_txt = sources_by_canonical[mod_lbl]
                mod_evs = events_by_canonical[mod_lbl]
                carr_sources = {event_labels[lbl]: sources_by_canonical[lbl] for lbl in files[1:]}
                carr_evs = [ev for lbl in files[1:] for ev in events_by_canonical[lbl]]
            else:
                mod_ev_lbl = "task_envelope"
                mod_txt = task
                mod_evs = []
                carr_sources = dict(sources_by_ev)
                carr_evs = list(all_events)
            voc = vocoder_cross_synth(
                mod_ev_lbl,
                mod_txt,
                mod_evs,
                carr_sources,
                carr_evs,
                task=task,
                budget_tokens=max_tokens,
                blind=blind_mode,
                _include_internal=True,
            )
            res_svoc = _enforce_packet_mode_budget(
                {
                    "ok": True,
                    "mode": "vocoder",
                    "task": task,
                    "files": files,
                    **resolved_meta,
                    "budget_tokens": max_tokens,
                    **voc,
                },
                max_tokens,
                blind=blind_mode,
                retry_ok_fn=_skel_retry_ok,
                is_probe=not _allow_min_search,
            )
            return _scrub_blind_payload(res_svoc, files=files, event_labels=event_labels, all_events=all_events) if blind_mode else res_svoc

        per_file_raw_tok = {lbl: estimate_tokens(sources_by_canonical[lbl]) for lbl in files}
        raw_total = sum(per_file_raw_tok.values())

        # Determine eligible raw-passthrough files (small <= floor OR defensive TSX truncation fallback).
        # Single small files stay dry at 1.00x unity gain; multi-file batches WITH a task disable
        # auto-passthrough so shared-bus multiband + task-sidechain ducking can shrink off-task siblings.
        passthrough_files: list[str] = []
        passthrough_blocks: list[str] = []
        skeleton_files: list[str] = []
        has_task = bool(task.strip())
        allow_auto_passthrough = (not blind_mode) and (not raw_keys) and (band_gains is None) and not (has_task and len(files) > 1)

        if allow_auto_passthrough:
            cand_pt_files: list[str] = []
            cand_pt_blocks: list[str] = []
            for lbl in files:
                text = sources_by_canonical[lbl]
                ev_lbl = event_labels[lbl]
                ftok = per_file_raw_tok[lbl]
                fevs = events_by_canonical[lbl]
                is_small = passthrough_floor > 0 and ftok <= passthrough_floor
                is_truncated_tsx = Path(lbl).suffix.lower() in _JSX_SUFFIXES and _has_truncated_tsx_span(fevs, text)
                if is_small or is_truncated_tsx:
                    why = "tsx truncation guard" if (is_truncated_tsx and not is_small) else f"<= {passthrough_floor:,} floor"
                    cand_pt_files.append(lbl)
                    cand_pt_blocks.append(_format_raw_passthrough(ev_lbl, text, ftok, passthrough_floor, reason=why))
                else:
                    skeleton_files.append(lbl)

            pt_tok = estimate_tokens("\n\n".join(cand_pt_blocks) + "\n") if cand_pt_blocks else 0
            # Keep raw passthrough only when it respects max_tokens (leaving room for any skeletonized files)
            min_skel_room = 128 if skeleton_files else 0
            if cand_pt_files and pt_tok + min_skel_room <= max_tokens:
                passthrough_files = cand_pt_files
                passthrough_blocks = cand_pt_blocks
            else:
                skeleton_files = list(files)
        else:
            skeleton_files = list(files)

        # Case 1: All files passed through raw (no skeleton overhead!)
        if passthrough_files and not skeleton_files:
            rendered = "\n\n".join(passthrough_blocks) + "\n"
            skel_tokens = estimate_tokens(rendered)
            ratio = round(raw_total / max(1, skel_tokens), 2) if raw_total else 1.0
            savings_pct = round(100.0 * (1.0 - skel_tokens / max(1, raw_total)), 1) if raw_total else 0.0
            out: dict[str, Any] = {
                "ok": True,
                "mode": "raw_passthrough",
                "files": files,
                **resolved_meta,
                "raw_passthrough_files": passthrough_files,
                "raw_tokens": raw_total,
                "skeleton_tokens": skel_tokens,
                "compression_ratio": ratio,
                "savings_pct": savings_pct,
                "sidechain_active": False,
                "truncated": False,
                "omitted_events": 0,
                "events_summary": {"total": len(all_events), "full": 0, "stub": 0, "addr": 0},
                "skeleton": rendered,
            }
            if include_event_ids:
                out["event_ids"] = [ev.event_id for ev in all_events]
            return out

        # Case 2: Skeletonize remaining files (plus any mixed raw-passthrough blocks)
        skel_events: list[SkeletonEvent] = [ev for lbl in skeleton_files for ev in events_by_canonical[lbl]]
        skel_sources: dict[str, str] = {event_labels[lbl]: sources_by_canonical[lbl] for lbl in skeleton_files}
        notes: list[str] = []

        if not skel_events:
            if passthrough_blocks:
                rendered = "\n\n".join(passthrough_blocks) + "\n"
                skel_tokens = estimate_tokens(rendered)
            else:
                rendered = "(No supported skeleton entries found.)"
                skel_tokens = 0
            out_empty: dict[str, Any] = {
                "ok": True,
                "mode": "mixed" if passthrough_files else "skeleton",
                "files": files,
                **resolved_meta,
                "raw_passthrough_files": passthrough_files,
                "raw_tokens": raw_total,
                "skeleton_tokens": skel_tokens,
                "compression_ratio": round(raw_total / max(1, skel_tokens), 2) if skel_tokens else 1.0,
                "savings_pct": round(100.0 * (1.0 - skel_tokens / max(1, raw_total)), 1) if skel_tokens and raw_total else 0.0,
                "sidechain_active": False,
                "truncated": False,
                "omitted_events": 0,
                "events_summary": {"total": 0, "full": 0, "stub": 0, "addr": 0},
                "skeleton": rendered,
            }
            if include_event_ids:
                out_empty["event_ids"] = []
            if blind_mode:
                out_empty = _scrub_blind_payload(out_empty, files=files, event_labels=event_labels, all_events=all_events)
            return out_empty

        resolved_keys, _, _ = _resolve_event_ids(raw_keys, skel_events) if raw_keys else ([], [], {})
        multi_file_bus_duck = (band_gains is None) and (len(skeleton_files) > 1) and (len({ev.path for ev in skel_events}) > 1)
        skel_directed_edges: dict[str, tuple[str, ...]] | None = None
        if not blind_mode and skel_events:
            skel_directed_edges = _extract_directed_call_edges(skel_events, skel_sources)
        comp = _compress_with_shared_bus(
            skel_events,
            skel_sources,
            rack=rack,
            explicit_keys=resolved_keys,
            task=task,
            enable_bus_task_ducking=multi_file_bus_duck,
            amortize_paths=not blind_mode,
        )
        synergy_summary: dict[str, Any] | None = None
        if multi_file_bus_duck:
            comp, synergy_summary = _apply_synergy_bus(
                comp,
                skel_events,
                skel_sources,
                task=task,
                explicit_keys=resolved_keys,
                amortize_paths=not blind_mode,
            )

        # Large Markdown (>10k raw tok) with no task/sidechain/EQ -> compact headings-only TOC!
        large_md_ev_paths = {
            event_labels[lbl]
            for lbl in skeleton_files
            if Path(lbl).suffix.lower() in _MD_SUFFIXES and per_file_raw_tok[lbl] > LARGE_MD_TOC_TOKENS
        }
        if large_md_ev_paths and not task.strip() and not resolved_keys and band_gains is None:
            toc_events: list[CompressedEvent] = []
            for ce in comp.events:
                if ce.event.path in large_md_ev_paths and ce.mode != "stub":
                    toc_stub = amortized_event_tokens(ce.event, "stub") if not blind_mode else ce.event.stub_tokens
                    toc_events.append(CompressedEvent(ce.event, "stub", toc_stub, "md_toc"))
                else:
                    toc_events.append(ce)
            comp = _rebuild_compressed(comp, toc_events, amortize_paths=not blind_mode)
            notes.append(
                "Large Markdown (>10k tok, no task): rendered as headings-only TOC; "
                "pass task='...' or call prism_hydrate(path, ['#heading-slug']) for exact sections."
            )

        comp_before_demote = comp
        pt_text = "\n\n".join(passthrough_blocks) if passthrough_blocks else ""
        pt_tokens = estimate_tokens(pt_text) + 4 if pt_text else 0
        skel_budget = max(MIN_MAX_TOKENS, max_tokens - pt_tokens)
        blind_order_skel = [event_labels[lbl] for lbl in files] if blind_mode else None
        ev_by_skel_lbl_s = {event_labels[lbl]: events_by_canonical[lbl] for lbl in skeleton_files}
        comp, omitted_ids, truncated = _demote_compressed_to_budget(
            comp_before_demote,
            skel_sources,
            skel_budget,
            task=task,
            blind=blind_mode,
            blind_path_order=blind_order_skel,
            call_edges=skel_directed_edges,
            all_events_by_path=ev_by_skel_lbl_s,
            position_independent=position_independent,
            amortize_paths=not blind_mode,
        )

        use_verbatim_on_bloat = (
            (not blind_mode)
            and (not raw_keys)
            and (not task.strip())
            and (not comp.sidechain_active)
            and (band_gains is None)
            and (not truncated)
            and (not position_independent)
        )
        rendered_skel = render_skeleton(
            comp,
            skel_sources,
            all_events_by_path=ev_by_skel_lbl_s,
            position_independent=position_independent,
            blind=blind_mode,
            blind_path_order=blind_order_skel,
            call_edges=skel_directed_edges,
            verbatim_on_bloat=use_verbatim_on_bloat,
        )
        if use_verbatim_on_bloat and pt_text:
            skel_paths = list(dict.fromkeys(ce.event.path for ce in comp.events))
            if len(skel_paths) == 1 and skel_paths[0] in skel_sources and rendered_skel == skel_sources[skel_paths[0]]:
                with_hdr = f"## {skel_paths[0]}\n{rendered_skel}"
                if estimate_tokens(with_hdr) <= skel_budget:
                    rendered_skel = with_hdr
                else:
                    rendered_skel = render_skeleton(
                        comp,
                        skel_sources,
                        all_events_by_path=ev_by_skel_lbl_s,
                        position_independent=position_independent,
                        blind=blind_mode,
                        blind_path_order=blind_order_skel,
                        call_edges=skel_directed_edges,
                        verbatim_on_bloat=False,
                    )
        if pt_text:
            is_verbatim_skel = use_verbatim_on_bloat and not rendered_skel.startswith("# PRISM SKELETON: ")
            if is_verbatim_skel:
                sep = "\n" if rendered_skel.endswith(("\n", "\r")) else "\n\n"
                rendered = f"{rendered_skel}{sep}{pt_text}\n"
            else:
                rendered = f"{rendered_skel.rstrip()}\n\n{pt_text}\n"
        else:
            rendered = rendered_skel
        skel_tokens = estimate_tokens(rendered)
        pt_has_surviving_body = any(sources_by_canonical[lbl].strip() for lbl in passthrough_files)
        if skel_tokens > max_tokens:
            orig_skel_tokens = skel_tokens
            truncated = True
            is_verbatim_skel_clip = use_verbatim_on_bloat and not rendered_skel.startswith("# PRISM SKELETON")
            if comp.events and not is_verbatim_skel_clip:
                tagged_s = _build_tagged_skeleton_lines(
                    comp,
                    skel_sources,
                    rendered_skel,
                    collapse_gaps=False,
                    all_events_by_path=ev_by_skel_lbl_s,
                    position_independent=position_independent,
                    blind=blind_mode,
                    blind_path_order=blind_order_skel,
                    call_edges=skel_directed_edges,
                )
                if pt_text:
                    tagged_s.append(("", "sep", "", 0, False))
                    tagged_s.extend(_build_tagged_passthrough_lines(passthrough_files, passthrough_blocks, event_labels))
                rendered, kept_tagged_s = _clip_tagged_to_token_budget(tagged_s, max_tokens)
                skel_tokens = estimate_tokens(rendered)
                pt_has_surviving_body = any(t[1] == "passthrough_body" and t[0].strip() for t in kept_tagged_s)
                surv_s, surv_txt_s, _, _ = _surviving_events_from_tagged(comp.events, kept_tagged_s)
                surv_ids_s = {ce.event.event_id for ce in surv_s}
                clipped_out_s = [ce.event.event_id for ce in comp.events if ce.event.event_id not in surv_ids_s]
                if clipped_out_s:
                    om_seen_s = set(omitted_ids)
                    omitted_ids = [*omitted_ids, *(eid for eid in clipped_out_s if eid not in om_seen_s)]
                surv_capped_s = [
                    CompressedEvent(
                        ce.event,
                        ce.mode,
                        min(ce.tokens_used, estimate_tokens(surv_txt_s[ce.event.event_id])),
                        ce.reason,
                    )
                    for ce in surv_s
                ]
                comp = _rebuild_compressed(comp, surv_capped_s, amortize_paths=not blind_mode)
            else:
                rendered = _clip_text_to_token_budget(rendered, max_tokens)
                skel_tokens = estimate_tokens(rendered)
        if skel_events and not comp.events and not pt_has_surviving_body:
            if not _allow_min_search:
                return {"ok": False}
            lo_s = max_tokens
            hi_s = min(MAX_BUDGET_TOKENS, max(max_tokens + 1, max_tokens * 2))
            min_s_need: int | None = None
            if max_tokens < MAX_BUDGET_TOKENS and _skel_retry_ok is not None:
                hi_ok = _skel_retry_ok(hi_s)
                while not hi_ok and hi_s < MAX_BUDGET_TOKENS:
                    lo_s = hi_s
                    hi_s = min(MAX_BUDGET_TOKENS, hi_s * 2)
                    hi_ok = _skel_retry_ok(hi_s)
                if hi_ok:
                    while lo_s + 1 < hi_s:
                        mid_s = (lo_s + hi_s) // 2
                        if _skel_retry_ok(mid_s):
                            hi_s = mid_s
                        else:
                            lo_s = mid_s
                    min_s_need = hi_s
            err_s: dict[str, Any] = {
                "ok": False,
                "error": (
                    f"max_tokens ({max_tokens:,}) is too small to fit any skeleton event "
                    + (
                        f"(need >= {min_s_need:,} tokens). Increase max_tokens or pass fewer/shorter paths."
                        if min_s_need is not None
                        else f"(exceeds MAX_BUDGET_TOKENS={MAX_BUDGET_TOKENS:,}). Shorten paths/lines or unpin oversized symbols."
                    )
                ),
                "files": files,
                **resolved_meta,
                "max_tokens": max_tokens,
            }
            if min_s_need is not None:
                err_s["min_budget_tokens"] = min_s_need
            return (
                _scrub_blind_payload(err_s, files=files, event_labels=event_labels, all_events=all_events)
                if blind_mode
                else err_s
            )
        ratio = round(raw_total / max(1, skel_tokens), 2) if raw_total else 1.0
        savings_pct = round(100.0 * (1.0 - skel_tokens / max(1, raw_total)), 1) if raw_total else 0.0

        blind_map_skel = {f"@F{i}": event_labels[lbl] for i, lbl in enumerate(files)} if blind_mode else {}
        rev_blind_skel = {real_p: alias for alias, real_p in blind_map_skel.items()} if blind_mode else None
        safeguard = _jsx_or_low_ratio_note(
            [event_labels[lbl] for lbl in skeleton_files],
            ratio,
            blind_aliases=rev_blind_skel,
        )
        if safeguard:
            notes.append(safeguard)

        mode_counts = Counter(ce.mode for ce in comp.events)
        result: dict[str, Any] = {
            "ok": True,
            "mode": "mixed" if passthrough_files else "skeleton",
            "files": files,
            **resolved_meta,
            "raw_passthrough_files": passthrough_files,
            "raw_tokens": raw_total,
            "skeleton_tokens": skel_tokens,
            "compression_ratio": ratio,
            "savings_pct": savings_pct,
            "sidechain_active": comp.sidechain_active,
            "shared_bus_active": comp.sidechain_active and multi_file_bus_duck,
            "truncated": truncated,
            "omitted_events": len(omitted_ids),
            "events_summary": {
                "total": len(comp.events),
                "full": mode_counts.get("full", 0),
                "stub": mode_counts.get("stub", 0),
                "addr": mode_counts.get("addr", 0),
            },
            "skeleton": rendered,
        }
        if blind_mode:
            result["blind"] = True
            result["blind_file_map"] = blind_map_skel
        if notes:
            result["note"] = " ".join(notes)
        if synergy_summary is not None:
            result["synergy"] = synergy_summary
        if include_event_ids:
            result["event_ids"] = [ce.event.event_id for ce in comp.events]
        if blind_mode:
            result = _scrub_blind_payload(result, files=files, event_labels=event_labels, all_events=all_events)
        return result

    # -----------------------------------------------------------------------
    # Tool 2: prism_hydrate
    # -----------------------------------------------------------------------

    def tool_prism_hydrate(self, arguments: dict[str, Any]) -> dict[str, Any]:
        arguments = _strip_none_args(arguments)
        raw_path = _coerce_single_path_arg(arguments)
        raw_ids = arguments.get("event_ids")
        include_constants = arguments.get("include_constants", False)

        if raw_ids is not None:
            if isinstance(raw_ids, str) and raw_ids.strip():
                raw_ids = [raw_ids.strip()]
            if not isinstance(raw_ids, list) or not all(isinstance(x, str) and x.strip() for x in raw_ids):
                raise ValueError("'event_ids' must be a list of non-empty strings, e.g. ['file.py::func'].")
        else:
            raw_ids = []

        if not isinstance(include_constants, bool):
            raise ValueError("'include_constants' must be a boolean.")

        packed = "packed_ids" in arguments
        raw_lines = _coerce_hydrate_lines(arguments, packed=packed)
        if packed and ((raw_ids and raw_lines) or include_constants):
            raise ValueError("Use packed_ids with exact event_ids or fallback lines")
        if not packed and not raw_ids and not raw_lines and not include_constants:
            raise ValueError(
                "Provide at least one of 'event_ids': ['file.py::func'], 'lines': ['10-45'], or 'include_constants': true."
            )

        allow_large = arguments.get("allow_large", False)
        if not isinstance(allow_large, bool):
            raise ValueError("'allow_large' must be a boolean.")

        line_numbers = arguments.get("line_numbers", False)
        if not isinstance(line_numbers, bool):
            raise ValueError("'line_numbers' must be a boolean.")

        expand_symbol = arguments.get("expand_symbol", False)
        if not isinstance(expand_symbol, bool):
            raise ValueError("'expand_symbol' must be a boolean.")

        label, compact_label, text, _, fp = self._read_safe_file_meta(raw_path)
        with self._lock:
            prev_sha = self._neg_file_shas.get(compact_label)
            if prev_sha is not None and prev_sha != fp.sha256:
                self._neg_cache.invalidate_path(compact_label)
            self._neg_file_shas[compact_label] = fp.sha256

        events = self._extract_cached_events(text, compact_label)
        ev_by_id = {ev.event_id: ev for ev in events}

        resolved_ids: list[str] = []
        missing_ids: list[str] = []
        ambiguous_ids: dict[str, list[str]] = {}
        auto_corrected: dict[str, str] = {}
        neg_cache_hits: list[str] = []
        charset_note = f"The file is in {fp.charset}, not UTF-8. Keep that when you write it." if fp.charset else ""
        if packed:
            # The caller's explicit path has already passed the ordinary root,
            # suffix and size checks. Never open a path decoded from a packet.
            record = _packed_records(arguments["packed_ids"]).get(label)
            if record is None or record[0] != fp.sha256:
                raise ValueError("Packed path or source digest changed. Repack the file.")
            value = record[1]
            if isinstance(value, str):
                # CRC protects transport integrity, not authenticity. Verify
                # against the allowed source before returning any client text.
                if value != text:
                    raise ValueError("Packed fallback does not match the source")
                if not raw_lines and not raw_ids:
                    res = _fallback_span(label, value, allow_large)
                    res["resolved_path"] = fp.real_path
                    if line_numbers:
                        for sp_d in res.get("spans", ()):
                            numbered = _format_numbered_source(
                                sp_d["source"], int(sp_d["start_line"]), int(sp_d["end_line"])
                            )
                            sp_d["source"] = numbered
                            sp_d["tokens"] = estimate_tokens(numbered)
                        if res.get("spans"):
                            res["total_tokens"] = sum(int(sp_d["tokens"]) for sp_d in res["spans"])
                        res["line_numbers"] = True
                    if charset_note:
                        res["note"] = charset_note
                    return res
                if raw_ids:
                    resolved_ids = _packed_selection(_packed_names(events), events, raw_ids)
            else:
                if raw_lines:
                    raise ValueError("Packed line ranges require a fallback file")
                names = _packed_names(events)
                if names != value:
                    raise ValueError("Packed identifier list changed. Repack the file.")
                if not raw_ids:
                    res = {"ok": True, "path": label, "resolved_path": fp.real_path, "event_ids": list(names)}
                    if charset_note:
                        res["note"] = charset_note
                    return res
                resolved_ids = _packed_selection(names, events, raw_ids)
        elif raw_ids:
            # FreeBSD/OpenMatrix negative-lookup short-circuit for previously proved misses
            ids_to_lookup: list[str] = []
            for rid in raw_ids:
                r_clean = rid.strip()
                if self._neg_cache.is_known_absent(compact_label, r_clean):
                    neg_cache_hits.append(r_clean)
                    missing_ids.append(r_clean)
                else:
                    ids_to_lookup.append(rid)

            if ids_to_lookup:
                r_res, r_miss, ambiguous_ids = _resolve_event_ids(ids_to_lookup, events)
                resolved_ids.extend(r_res)
                # Clang Sema TypoCorrector: self-heal unique close event_id typos (never guesses on ties)
                if r_miss and events:
                    full_ids = [ev.event_id for ev in events]
                    still_missing: list[str] = []
                    seen_r = set(resolved_ids)
                    for mid in r_miss:
                        if mid in ambiguous_ids:
                            still_missing.append(mid)
                            continue
                        healed, _ = self._typo_corrector.suggest(mid, full_ids, scope=compact_label)
                        if healed is not None and healed in ev_by_id:
                            auto_corrected[mid] = healed
                            if healed not in seen_r:
                                resolved_ids.append(healed)
                                seen_r.add(healed)
                        else:
                            still_missing.append(mid)
                            self._neg_cache.record_miss(compact_label, mid, positive_count=len(events))
                    missing_ids.extend(still_missing)
                else:
                    for mid in r_miss:
                        if mid not in ambiguous_ids:
                            self._neg_cache.record_miss(compact_label, mid, positive_count=len(events))
                    missing_ids.extend(r_miss)

        if include_constants:
            seen_r = set(resolved_ids)
            for ev in events:
                if ev.kind == "const" and ev.event_id not in seen_r:
                    resolved_ids.append(ev.event_id)
                    seen_r.add(ev.event_id)

        spans = hydrate_spans(events, {compact_label: text}, resolved_ids) if resolved_ids else ()

        span_dicts: list[dict[str, Any]] = []
        guarded_containers: list[dict[str, Any]] = []
        for sp in spans:
            ev = ev_by_id.get(sp.event_id)
            is_container = ev is not None and (ev.kind == "class" or ev.container_end_line > ev.end_line)
            if is_container and sp.tokens > LARGE_CONTAINER_TOKENS and not allow_large:
                children = [
                    c.event_id
                    for c in events
                    if c.event_id != ev.event_id and c.start_line >= ev.start_line and c.end_line <= sp.end_line
                ]
                if children:
                    guarded_containers.append(
                        {
                            "event_id": sp.event_id,
                            "start_line": sp.start_line,
                            "end_line": sp.end_line,
                            "tokens": sp.tokens,
                            "child_count": len(children),
                            "child_event_ids": children[:40],
                            "symbol_bounds": {
                                "id": sp.event_id,
                                "start_line": sp.start_line,
                                "end_line": sp.end_line,
                            },
                            "hint": (
                                f"Container exceeds {LARGE_CONTAINER_TOKENS:,} tok; "
                                "hydrate specific child_event_ids or re-call with allow_large=true."
                            ),
                        }
                    )
                    continue
            src_out = _format_numbered_source(sp.source, sp.start_line, sp.end_line) if line_numbers else sp.source
            tok_out = estimate_tokens(src_out) if line_numbers else sp.tokens
            span_dicts.append(
                {
                    "event_id": sp.event_id,
                    "path": sp.path,
                    "start_line": sp.start_line,
                    "end_line": sp.end_line,
                    "tokens": tok_out,
                    "source": src_out,
                }
            )

        # Exact 1-indexed line-range hydration (replaces `sed -n` / `head` shell bypasses)
        if raw_lines:
            from prism.skeleton import split_source_lines
            src_lines = split_source_lines(text, keepends=True)
            total_lines = len(src_lines)
            sym_bounds = _effective_symbol_bounds(events) if events else []
            for spec in raw_lines:
                m = _LINE_RANGE_RX.match(spec)
                if not m:
                    raise ValueError(f"Invalid line range {spec!r}; expected 'START-END' or 'LINE'.")
                s_ln = int(m.group(1))
                e_ln = int(m.group(2)) if m.group(2) is not None else s_ln
                if s_ln < 1 or e_ln < s_ln:
                    raise ValueError(f"Invalid line range {spec!r}: start must be >= 1 and <= end.")
                if total_lines == 0 or s_ln > total_lines:
                    missing_ids.append(f"L{s_ln}-L{e_ln}")
                    continue
                e_clamped = min(e_ln, total_lines)
                orig_s, orig_e = s_ln, e_clamped
                cut_syms = _detect_cut_symbols(s_ln, e_clamped, sym_bounds) if sym_bounds else []
                primary_bounds = _primary_symbol_bounds(orig_s, orig_e, cut_syms) if cut_syms else None
                did_expand = False
                if expand_symbol and cut_syms:
                    s_ln = max(1, min(s_ln, *(a for _, a, _ in cut_syms)))
                    e_clamped = min(total_lines, max(e_clamped, *(b for _, _, b in cut_syms)))
                    did_expand = (s_ln != orig_s) or (e_clamped != orig_e)
                post_cut = _detect_cut_symbols(s_ln, e_clamped, sym_bounds) if (did_expand and sym_bounds) else cut_syms
                chunk = "".join(src_lines[s_ln - 1 : e_clamped])
                tok = estimate_tokens(chunk)
                if tok > LARGE_CONTAINER_TOKENS and not allow_large:
                    guard_rec: dict[str, Any] = {
                        "event_id": f"{compact_label}#L{s_ln}-L{e_clamped}",
                        "start_line": s_ln,
                        "end_line": e_clamped,
                        "tokens": tok,
                        "hint": (
                            f"Line range exceeds {LARGE_CONTAINER_TOKENS:,} tok; "
                            "narrow range or re-call with allow_large=true."
                        ),
                    }
                    if post_cut:
                        guard_rec["truncated_mid_symbol"] = True
                        guard_rec["symbol_bounds"] = _primary_symbol_bounds(s_ln, e_clamped, post_cut)
                    elif primary_bounds is not None:
                        guard_rec["symbol_bounds"] = primary_bounds
                    guarded_containers.append(guard_rec)
                    continue
                chunk_out = _format_numbered_source(chunk, s_ln, e_clamped) if line_numbers else chunk
                tok_out = estimate_tokens(chunk_out) if line_numbers else tok
                span_rec: dict[str, Any] = {
                    "event_id": f"{compact_label}#L{s_ln}-L{e_clamped}",
                    "path": compact_label,
                    "start_line": s_ln,
                    "end_line": e_clamped,
                    "tokens": tok_out,
                    "source": chunk_out,
                }
                if did_expand:
                    span_rec["expanded_symbol"] = True
                    if primary_bounds is not None:
                        span_rec["symbol_bounds"] = primary_bounds
                    if post_cut:
                        span_rec["truncated_mid_symbol"] = True
                        span_rec["symbol_bounds"] = _primary_symbol_bounds(s_ln, e_clamped, post_cut)
                elif cut_syms and primary_bounds is not None:
                    span_rec["truncated_mid_symbol"] = True
                    span_rec["symbol_bounds"] = primary_bounds
                span_dicts.append(span_rec)

        if not span_dicts and not guarded_containers:
            err_res: dict[str, Any] = {
                "ok": False,
                "error": "None of the requested event_ids/lines/constants matched.",
                "path": label,
                "resolved_path": fp.real_path,
                "spans": [],
                "missing_ids": missing_ids,
                "total_tokens": 0,
            }
            if ambiguous_ids:
                err_res["ambiguous_ids"] = ambiguous_ids
            if neg_cache_hits:
                err_res["negative_cache_hits"] = neg_cache_hits
            if events:
                err_res["available_event_ids"] = [ev.event_id for ev in events[:30]]
            return err_res

        partial = bool(missing_ids)
        result: dict[str, Any] = {
            "ok": True,
            "partial": partial,
            "path": label,
            "resolved_path": fp.real_path,
            "spans": span_dicts,
            "missing_ids": missing_ids,
            "total_tokens": sum(int(sp["tokens"]) for sp in span_dicts),
        }
        if line_numbers:
            result["line_numbers"] = True
        notes: list[str] = []
        if auto_corrected:
            result["auto_corrected"] = auto_corrected
            notes.append(f"Auto-corrected {len(auto_corrected)} event_id typo(s) via Clang-style unique-best lookup.")
        if neg_cache_hits:
            result["negative_cache_hits"] = neg_cache_hits
        if ambiguous_ids:
            result["ambiguous_ids"] = ambiguous_ids
        if partial:
            if events:
                result["available_event_ids"] = [ev.event_id for ev in events[:30]]
            notes.append("Some requested event_ids did not match (see missing_ids and available_event_ids).")
        if guarded_containers:
            result["guarded_containers"] = guarded_containers
            notes.append(
                f"Guarded {len(guarded_containers)} large container(s) > {LARGE_CONTAINER_TOKENS:,} tok; "
                "hydrate child_event_ids or pass allow_large=true."
            )
        if charset_note:
            notes.append(charset_note)
        if notes:
            result["note"] = " ".join(notes)
        return result

    # -----------------------------------------------------------------------
    # Tool 3: prism_session
    # -----------------------------------------------------------------------

    @_says_what_it_left_out
    def tool_prism_session(self, arguments: dict[str, Any], left_out: _LeftOut) -> dict[str, Any]:
        arguments = _strip_none_args(arguments)
        op = arguments.get("op")
        if op not in ("start", "delta", "status", "close"):
            raise ValueError("'op' must be one of: start, delta, status, close.")

        raw_sid = arguments.get("session_id")
        if raw_sid is not None:
            if not isinstance(raw_sid, str) or not _SESSION_ID_RX.fullmatch(raw_sid):
                raise ValueError("'session_id' must be 1-64 alphanumeric, '-', or '_' characters.")

        if op == "start":
            raw_paths = _coerce_paths_arg(arguments)
            task = arguments.get("task", "")
            if task is None:
                task = ""
            if not isinstance(task, str):
                raise ValueError("'task' must be a string.")

            include_event_ids = arguments.get("include_event_ids", False)
            if not isinstance(include_event_ids, bool):
                raise ValueError("'include_event_ids' must be a boolean.")

            files, _, _, sources_by_ev, _, events, fingerprints = self._load_paths_detailed(raw_paths, left_out)
            if not events:
                raise ValueError("No supported skeleton entries found in the provided paths.")

            sess = FrozenPrefixSession(events, sources_by_ev, task=task)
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
                    fingerprints=tuple(fingerprints),
                    tap_digest=build_delay_tap_digest(task, events),
                )

            payload: dict[str, Any] = {
                "ok": True,
                "op": "start",
                "session_id": sid,
                "files": files,
                "turn_index": turn1.turn_index,
                "prefix_sha256": turn1.prefix_sha256,
                "prefix_intact": turn1.prefix_intact,
                "frozen_prefix_tokens": turn1.total_prompt_tokens,
                "total_prompt_tokens": turn1.total_prompt_tokens,
                "stale": False,
                "stale_files": [],
                "prompt_text": turn1.prompt_text,
            }
            if include_event_ids:
                payload["event_ids"] = [ev.event_id for ev in sess.events]
            if evicted_id is not None:
                payload["evicted_session_id"] = evicted_id
            return payload

        if op == "status":
            with self._lock:
                if raw_sid is None:
                    summaries = []
                    for rec in self._sessions.values():
                        stale_files = self._check_session_staleness(rec)
                        item: dict[str, Any] = {
                            "session_id": rec.session_id,
                            "files": list(rec.files),
                            "turn_index": rec.session.turn_index,
                            "prefix_sha256": rec.session.prefix_sha256,
                            "frozen_prefix_tokens": rec.session.frozen_prefix_tokens,
                            "cache_hits": rec.session.cache_hits,
                            "stale": bool(stale_files),
                            "stale_files": stale_files,
                        }
                        if stale_files:
                            item["stale_warning"] = (
                                f"Disk changes detected in {', '.join(stale_files)}; "
                                "re-start session or prism_hydrate before editing."
                            )
                        summaries.append(item)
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
                stale_files = self._check_session_staleness(rec)
                status_out: dict[str, Any] = {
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
                    "stale": bool(stale_files),
                    "stale_files": stale_files,
                    "active_sessions": len(self._sessions),
                    "max_sessions": self.max_sessions,
                }
                if rec.envelope_state:
                    status_out["envelope"] = dict(rec.envelope_state)
                if stale_files:
                    status_out["stale_warning"] = (
                        f"Disk changes detected in {', '.join(stale_files)}; "
                        "re-start session or prism_hydrate before editing."
                    )
                return status_out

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

        include_full_prompt = arguments.get("include_full_prompt", False)
        if not isinstance(include_full_prompt, bool):
            raise ValueError("'include_full_prompt' must be a boolean.")

        with self._lock:
            rec = self._sessions.get(raw_sid)
            if rec is None:
                raise ValueError(f"Unknown session_id: {raw_sid!r}")
            self._sessions.move_to_end(raw_sid)
            if rec.session.turn_index >= MAX_SESSION_TURNS:
                raise ValueError(f"Session {raw_sid!r} reached max turn cap ({MAX_SESSION_TURNS}).")

            stale_files = self._check_session_staleness(rec)
            hyd_ids, missing_hyd, _ = _resolve_event_ids(raw_hyd, rec.session.events) if raw_hyd else ([], [], {})
            cue_ids, missing_cues, _ = _resolve_event_ids(raw_cues, rec.session.events) if raw_cues else ([], [], {})
            filtered_note, comb_cancelled = comb_notch_note(note, rec.seen_note_lines) if note.strip() else (note, 0)
            prior_len = len(rec.session.frozen_prefix) + sum(len(d) for d in rec.session._deltas)
            turn = rec.session.append_delta(
                hydrate_ids=hyd_ids,
                focus_cue_ids=cue_ids,
                note=filtered_note,
            )
            delay_tap = format_delay_tap(turn.turn_index, turn.prefix_sha256, rec.tap_digest)
            if delay_tap:
                # Append the delay tap into the session transcript itself so accumulated deltas and
                # `include_full_prompt` remain byte-identical with accurate token totals.
                tap_chunk = f"\n{delay_tap}\n"
                rec.session._deltas.append(tap_chunk)
                full_prompt_now = rec.session.frozen_prefix + "".join(rec.session._deltas)
                delta_text = full_prompt_now[prior_len:]
                delta_tok_total = estimate_tokens(delta_text) if delta_text else 0
                total_prompt_tok = estimate_tokens(full_prompt_now)
            else:
                full_prompt_now = turn.prompt_text
                delta_text = full_prompt_now[prior_len:]
                delta_tok_total = turn.appended_delta_tokens
                total_prompt_tok = turn.total_prompt_tokens
            active_turn_ids = list(dict.fromkeys([*hyd_ids, *cue_ids]))
            ev_bands = {ev.event_id: ev.band for ev in rec.session.events}
            doppler_info = doppler_trajectory_shift(
                turn.turn_index,
                active_turn_ids,
                rec.event_last_turn,
                event_bands=ev_bands,
                last_band_ref=rec.last_band_ref,
                stale_paths=stale_files,
            )

            envelope_info = update_session_envelope(rec.envelope_state, delta_tok_total)

        delta_out: dict[str, Any] = {
            "ok": True,
            "op": "delta",
            "session_id": raw_sid,
            "turn_index": turn.turn_index,
            "prefix_sha256": turn.prefix_sha256,
            "prefix_intact": full_prompt_now.startswith(rec.session.frozen_prefix),
            "cached_prefix_tokens": turn.cached_prefix_tokens,
            "appended_delta_tokens": delta_tok_total,
            "total_prompt_tokens": total_prompt_tok,
            "stale": bool(stale_files),
            "stale_files": stale_files,
            "missing_ids": missing_hyd + missing_cues,
            "delay_tap_fired": bool(delay_tap),
            "comb_cancelled_lines": comb_cancelled,
            "envelope": envelope_info,
            "delta_text": delta_text,
        }
        if doppler_info["blue_shifted"] or doppler_info["red_shifted"]:
            delta_out["doppler"] = doppler_info
        if delay_tap:
            delta_out["delay_tap"] = delay_tap
        if stale_files:
            delta_out["stale_warning"] = (
                f"Disk changes detected in {', '.join(stale_files)}; "
                "re-start session or prism_hydrate before editing."
            )
        if include_full_prompt:
            delta_out["prompt_text"] = full_prompt_now
        return delta_out

    # -----------------------------------------------------------------------
    # Tool 4: prism_spectrum
    # -----------------------------------------------------------------------

    @_says_what_it_left_out
    def tool_prism_spectrum(self, arguments: dict[str, Any], left_out: _LeftOut) -> dict[str, Any]:
        arguments = _strip_none_args(arguments)
        raw_paths = _coerce_paths_arg(arguments)
        depth = arguments.get("depth", 1)
        if isinstance(depth, bool) or not isinstance(depth, int) or depth not in (1, 2):
            raise ValueError("'depth' must be 1 or 2.")
        closure = arguments.get("closure", False)
        if not isinstance(closure, bool):
            raise ValueError("'closure' must be a boolean.")
        audit_mode = arguments.get("audit")
        if audit_mode is not None:
            if not isinstance(audit_mode, str) or audit_mode not in ("xray", "llm", "phase_delta", "ac"):
                raise ValueError("'audit' must be 'xray', 'llm', 'phase_delta', or 'ac'.")
        files, event_labels, sources_by_canonical, sources_by_ev, events_by_canonical, all_events, _ = (
            self._load_paths_detailed(raw_paths, left_out)
        )

        per_file: list[dict[str, Any]] = []
        engine_used = "prism.stdlib"
        total_bytes = 0
        total_est_tokens = 0
        total_skel_tokens = 0

        for label in files:
            text = sources_by_canonical[label]
            ev_label = event_labels[label]
            byte_len = len(text.encode("utf-8"))
            est_tok = estimate_tokens(text)
            spec = _compute_text_spectrum(text, ev_label)
            engine_used = spec["engine"]

            file_events = events_by_canonical[label]
            if file_events:
                comp = compress_skeleton(file_events, amortize_paths=True)
                skel_tok = estimate_tokens(render_skeleton(comp, {ev_label: text}))
            else:
                skel_tok = est_tok

            comp_ratio = round(est_tok / max(1, skel_tok), 2) if est_tok else 1.0
            savings_pct = round(100.0 * (1.0 - skel_tok / max(1, est_tok)), 1) if est_tok else 0.0

            total_bytes += byte_len
            total_est_tokens += est_tok
            total_skel_tokens += skel_tok

            file_entry: dict[str, Any] = {
                "path": label,
                "band": infer_se_band(ev_label),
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
            if depth == 2 or closure:
                slew_stats = [measure_event_slew(ev, text) for ev in file_events if ev.kind in ("func", "async_func", "method", "class")]
                file_entry["max_slew_rate"] = round(max((s["slew_rate"] for s in slew_stats), default=0.0), 3)
                file_entry["nyquist_hotspots"] = sum(1 for s in slew_stats if s["nyquist_exceeded"])
            if depth == 2:
                file_entry["recursive_12x12"] = recursive_prism(text, events=file_events, max_depth=2)
            per_file.append(file_entry)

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
            combined_text = "\n".join(sources_by_canonical[p] for p in files)
            worst = max(per_file, key=lambda r: (r["risk_score"], r["rework_risk_r"]))
            agg_spec = _compute_text_spectrum(combined_text, event_labels[worst["path"]])
            if all_events:
                agg_comp = compress_skeleton(all_events, amortize_paths=True)
                agg_skel_tok = estimate_tokens(render_skeleton(agg_comp, sources_by_ev))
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

        out_spec: dict[str, Any] = {
            "ok": True,
            "engine": engine_used,
            "totals": totals,
            "files": per_file,
        }
        if closure:
            from prism.bio_primitives import compute_3d_contact_12x12, find_fiedler_hinge_scissors

            ev_by_ev_lbl = {event_labels[lbl]: events_by_canonical[lbl] for lbl in files}
            out_spec["additive_duality"] = analyze_additive_duality(sources_by_ev, ev_by_ev_lbl)
            out_spec["repo_ir"] = build_repo_ir(sources_by_ev, ev_by_ev_lbl, additive_duality=out_spec["additive_duality"])
            out_spec["contacts_3d"] = compute_3d_contact_12x12(sources_by_ev, ev_by_ev_lbl)
            out_spec["hinge_scissors"] = find_fiedler_hinge_scissors(sources_by_ev, ev_by_ev_lbl, top_k=4)
            if len(files) >= 2:
                out_spec["imd_crosstalk"] = measure_imd_crosstalk(all_events, sources_by_ev)
        if audit_mode in ("xray", "llm"):
            ev_by_ev_lbl = {event_labels[lbl]: events_by_canonical[lbl] for lbl in files}
            non_atomic = scan_non_atomic_writes(sources_by_ev, ev_by_ev_lbl, max_findings=10)
            policy = scan_policy_scars(sources_by_ev, max_findings=10)
            graph_spec = compute_graph_spectrum(sources_by_ev, events_by_path=ev_by_ev_lbl, max_modes=6)
            audit_block: dict[str, Any] = {
                "mode": audit_mode,
                "graph_spectrum": graph_spec,
                "non_atomic_writes": non_atomic,
                "policy_scars": policy,
            }
            if audit_mode == "llm":
                audit_block["eval_grader_scars"] = scan_eval_grader_scars(sources_by_ev, max_findings=20)
                audit_block["dataset_pipeline_scars"] = scan_dataset_pipeline_scars(sources_by_ev, max_findings=20)
                comp_d = measure_compression_density(sources_by_ev, hydrate_sample_n=6)
                audit_block["compression_density"] = {
                    "stub_ratio": comp_d["stub_compression_ratio"],
                    "multiband_ratio": comp_d["multiband_compression_ratio"],
                    "boilerplate_reducible_pct": comp_d["boilerplate_reducible_pct"],
                    "hydration_lossless_pct": comp_d["hydration_lossless_pct"],
                }
            out_spec["audit"] = audit_block
        elif audit_mode == "phase_delta":
            from prism.blind_prime import audit_source_phase_delta

            ev_by_ev_lbl = {event_labels[lbl]: events_by_canonical[lbl] for lbl in files}
            all_pd = []
            for ev_lbl, src in sources_by_ev.items():
                all_pd.extend(audit_source_phase_delta(src, ev_lbl, events=ev_by_ev_lbl.get(ev_lbl)))
            all_pd.sort(key=lambda f: (-f.phase_delta, f.path, f.start_line))
            out_spec["audit"] = {
                "mode": "phase_delta",
                "scanned": len(all_pd),
                "critical_lies": sum(1 for f in all_pd if f.severity == "critical_lie"),
                "mismatches": sum(1 for f in all_pd if f.severity == "mismatch"),
                "drifts": sum(1 for f in all_pd if f.severity == "drift"),
                "findings": [f.to_dict() for f in all_pd[:25]],
            }
        elif audit_mode == "ac":
            from prism.ac import advise_ac, diagnose_ac, serial

            ac_targets = [lbl for lbl in files if Path(lbl).suffix.lower() == ".ac"]
            if not ac_targets and len(files) == 1 and len(raw_paths) == 1:
                try:
                    _, single_real, _ = self._resolve_allowed_file_with_root(raw_paths[0])
                    if not os.path.isdir(single_real):
                        ac_targets = list(files)
                except (SecurityError, ValueError, FileNotFoundError, OSError):
                    pass
            ac_reports: list[dict[str, Any]] = []
            for lbl in ac_targets:
                src_text = (
                    sources_by_canonical[lbl]
                    .removeprefix("\ufeff")
                    .replace("\r\n", "\n")
                    .replace("\r", "\n")
                )
                if len(src_text) > MAX_AC_INLINE_CHARS:
                    raise ValueError(f"AC file {lbl!r} exceeds {MAX_AC_INLINE_CHARS:,}-char cap.")
                try:
                    diag = json.loads(json.dumps(diagnose_ac(src_text), default=serial, allow_nan=False))
                    adv = advise_ac(text=src_text, limit=5, max_tokens=450)
                except (ValueError, ArithmeticError, RecursionError) as exc:
                    raise ValueError(str(exc)) from exc
                ac_reports.append({
                    "path": lbl,
                    "verdict": diag["verdict"],
                    "summary": diag["summary"],
                    "findings": diag["findings"],
                    "active_codes": adv["active_codes"],
                    "inferred_topology": adv["inferred_topology"],
                    "advice_card": adv["card_text"],
                })
            out_spec["audit"] = {
                "mode": "ac",
                "scanned": len(ac_reports),
                "pass_count": sum(1 for r in ac_reports if r["verdict"] == "PASS"),
                "warn_count": sum(1 for r in ac_reports if r["verdict"] == "WARN"),
                "fail_count": sum(1 for r in ac_reports if r["verdict"] == "FAIL"),
                "files": ac_reports,
            }
        return out_spec

    # -----------------------------------------------------------------------
    # Tool 5: prism_packet
    # -----------------------------------------------------------------------

    @_says_what_it_left_out
    def tool_prism_packet(self, arguments: dict[str, Any], left_out: _LeftOut) -> dict[str, Any]:
        return self._tool_prism_packet_impl(arguments, left_out, _allow_min_search=True)

    def _tool_prism_packet_impl(
        self, arguments: dict[str, Any], left_out: _LeftOut, *, _allow_min_search: bool = True
    ) -> dict[str, Any]:
        arguments = _strip_none_args(arguments)
        raw_paths = _coerce_paths_arg(arguments)
        task = arguments.get("task")
        if task is None:
            for alias in ("query", "prompt", "goal"):
                cand = arguments.get(alias)
                if isinstance(cand, str) and cand.strip():
                    task = cand
                    break
        if not isinstance(task, str) or not task.strip():
            raise ValueError(
                "'task' must be a non-empty string, e.g. {\"paths\": [\"src/app.py\"], \"task\": \"trace dispatch\"}."
            )
        task = task.strip()

        raw_budget = arguments.get("budget_tokens", DEFAULT_PACKET_BUDGET)
        if isinstance(raw_budget, bool) or not isinstance(raw_budget, int):
            raise ValueError("'budget_tokens' must be an integer.")
        if raw_budget < MIN_BUDGET_TOKENS or raw_budget > MAX_BUDGET_TOKENS:
            raise ValueError(f"'budget_tokens' must be between {MIN_BUDGET_TOKENS} and {MAX_BUDGET_TOKENS}.")
        budget_tokens = raw_budget

        raw_keys = arguments.get("sidechain_key_ids", [])
        if isinstance(raw_keys, str) and raw_keys.strip():
            raw_keys = [raw_keys.strip()]
        if not isinstance(raw_keys, list) or not all(isinstance(k, str) for k in raw_keys):
            raise ValueError("'sidechain_key_ids' must be a list of strings.")

        raw_floor = arguments.get("passthrough_below_tokens", DEFAULT_PASSTHROUGH_BELOW_TOKENS)
        if isinstance(raw_floor, bool) or not isinstance(raw_floor, int) or raw_floor < 0:
            raise ValueError("'passthrough_below_tokens' must be an integer >= 0.")
        passthrough_floor = raw_floor

        include_event_ids = arguments.get("include_event_ids", False)
        if not isinstance(include_event_ids, bool):
            raise ValueError("'include_event_ids' must be a boolean.")

        packet_mode = arguments.get("mode", "skeleton")
        if not isinstance(packet_mode, str) or packet_mode not in ("skeleton", "granular", "mid_side", "vocoder", "ambisonic"):
            raise ValueError("'mode' must be one of: skeleton, granular, mid_side, vocoder, ambisonic.")

        window = arguments.get("window", 3)
        if isinstance(window, bool) or not isinstance(window, int) or window < 0 or window > 12:
            raise ValueError("'window' must be an integer between 0 and 12.")

        position_independent = arguments.get("position_independent", False)
        if not isinstance(position_independent, bool):
            raise ValueError("'position_independent' must be a boolean.")

        blind_mode = arguments.get("blind", False)
        if not isinstance(blind_mode, bool):
            raise ValueError("'blind' must be a boolean.")

        raw_branch_guards = arguments.get("branch_guards")
        if raw_branch_guards is None:
            branch_guards_enabled = bool(_BRANCH_GUARD_TASK_RX.search(task))
        elif isinstance(raw_branch_guards, bool):
            branch_guards_enabled = raw_branch_guards
        else:
            raise ValueError("'branch_guards' must be a boolean.")

        raw_focus_top_k = arguments.get("focus_top_k", None)
        if raw_focus_top_k is not None:
            if isinstance(raw_focus_top_k, bool) or not isinstance(raw_focus_top_k, int):
                raise ValueError("'focus_top_k' must be an integer >= 0.")
            if raw_focus_top_k < 0 or raw_focus_top_k > MAX_FILES_PER_CALL:
                raise ValueError(f"'focus_top_k' must be between 0 and {MAX_FILES_PER_CALL}.")

        effective_paths, lambdaphone_meta = self._focus_packet_paths(
            raw_paths,
            task,
            focus_top_k=raw_focus_top_k,
            min_files=2 if packet_mode == "mid_side" else 1,
            left_out=left_out,
        )

        (
            files,
            event_labels,
            sources_by_canonical,
            sources_by_ev,
            events_by_canonical,
            all_events,
            fingerprints,
        ) = self._load_paths_detailed(effective_paths, left_out)

        def _scrub_early_blind(payload: dict[str, Any]) -> dict[str, Any]:
            if not blind_mode:
                return payload
            return _scrub_blind_payload(payload, files=files, event_labels=event_labels, all_events=all_events)

        resolved_meta_pkt = {} if blind_mode else _resolved_path_fields(fingerprints, self.allowed_roots)

        _pkt_retry_ok = (
            (
                lambda cb: bool(
                    self._tool_prism_packet_impl(
                        {**arguments, "budget_tokens": cb}, _LeftOut(), _allow_min_search=False
                    ).get("ok")
                )
            )
            if _allow_min_search
            else None
        )

        # Granular Cloud Synthesis mode: cross-file +/-window micro-grains under budget_tokens
        if packet_mode == "granular":
            gc = granular_cloud(
                sources_by_ev,
                task,
                window=window,
                budget_tokens=budget_tokens,
                blind=blind_mode,
                _include_spans=True,
                _compute_min_req=_allow_min_search,
            )
            out_gc: dict[str, Any] = {
                "ok": True,
                "mode": "granular",
                "task": task,
                "files": files,
                **resolved_meta_pkt,
                "files_hit": gc["files_hit"],
                "raw_tokens": gc["raw_tokens"],
                "packet_tokens": gc["cloud_tokens"],
                "budget_tokens": budget_tokens,
                "compression_ratio": gc["compression_ratio"],
                "savings_pct": gc["savings_pct"],
                "truncated": gc["truncated"],
                "grains_total": gc["grains_total"],
                "grains_included": gc["grains_included"],
                "deduped_grains": gc["deduped_grains"],
                "packet": gc["cloud"],
                "_grain_spans": gc.get("_grain_spans"),
                "_min_required_tokens": gc.get("_min_required_tokens", 0),
            }
            if blind_mode:
                out_gc["blind"] = True
                out_gc["blind_file_map"] = gc.get("blind_file_map", {})
            if lambdaphone_meta is not None:
                out_gc["lambdaphone"] = lambdaphone_meta
            return _scrub_early_blind(
                _enforce_packet_mode_budget(
                    out_gc, budget_tokens, blind=blind_mode, retry_ok_fn=_pkt_retry_ok, is_probe=not _allow_min_search
                )
            )

        # Ch. 9 Mid/Side (M/S) Matrix mode: shared core emitted ONCE (Mid) + unique deltas per file (Side)
        if packet_mode == "mid_side":
            ev_by_ev_lbl = {event_labels[lbl]: events_by_canonical[lbl] for lbl in files}
            ms = mid_side_encode(
                sources_by_ev, ev_by_ev_lbl, task=task, budget_tokens=budget_tokens, blind=blind_mode, _include_internal=True
            )
            out_ms: dict[str, Any] = {
                "ok": True,
                "mode": "mid_side",
                "task": task,
                "files": files,
                **resolved_meta_pkt,
                "budget_tokens": budget_tokens,
                **ms,
            }
            if lambdaphone_meta is not None:
                out_ms["lambdaphone"] = lambdaphone_meta
            return _scrub_early_blind(
                _enforce_packet_mode_budget(
                    out_ms, budget_tokens, blind=blind_mode, retry_ok_fn=_pkt_retry_ok, is_probe=not _allow_min_search
                )
            )

        # Ch. 9 First-Order 3D Ambisonics B-Format (W, X, Y, Z) mode: N-file rotatable sound field
        if packet_mode == "ambisonic":
            ev_by_ev_lbl = {event_labels[lbl]: events_by_canonical[lbl] for lbl in files}
            amb = ambisonic_bformat_encode(
                sources_by_ev, ev_by_ev_lbl, task=task, budget_tokens=budget_tokens, blind=blind_mode, _include_internal=True
            )
            out_amb: dict[str, Any] = {
                "ok": True,
                "mode": "ambisonic",
                "task": task,
                "files": files,
                **resolved_meta_pkt,
                "budget_tokens": budget_tokens,
                **amb,
            }
            if lambdaphone_meta is not None:
                out_amb["lambdaphone"] = lambdaphone_meta
            return _scrub_early_blind(
                _enforce_packet_mode_budget(
                    out_amb, budget_tokens, blind=blind_mode, retry_ok_fn=_pkt_retry_ok, is_probe=not _allow_min_search
                )
            )

        # Ch. 8 Channel Vocoder + Ch. 5 Ring-Mod Diff mode: paths[0] modulates paths[1:] (or task modulates paths[0])
        if packet_mode == "vocoder":
            if len(files) >= 2:
                mod_lbl = files[0]
                mod_ev_lbl = event_labels[mod_lbl]
                mod_txt = sources_by_canonical[mod_lbl]
                mod_evs = events_by_canonical[mod_lbl]
                carr_sources = {event_labels[lbl]: sources_by_canonical[lbl] for lbl in files[1:]}
                carr_evs = [ev for lbl in files[1:] for ev in events_by_canonical[lbl]]
            else:
                mod_ev_lbl = "task_envelope"
                mod_txt = task
                mod_evs = []
                carr_sources = dict(sources_by_ev)
                carr_evs = list(all_events)
            voc = vocoder_cross_synth(
                mod_ev_lbl,
                mod_txt,
                mod_evs,
                carr_sources,
                carr_evs,
                task=task,
                budget_tokens=budget_tokens,
                blind=blind_mode,
                _include_internal=True,
            )
            out_voc: dict[str, Any] = {
                "ok": True,
                "mode": "vocoder",
                "task": task,
                "files": files,
                **resolved_meta_pkt,
                "budget_tokens": budget_tokens,
                **voc,
            }
            if lambdaphone_meta is not None:
                out_voc["lambdaphone"] = lambdaphone_meta
            return _scrub_early_blind(
                _enforce_packet_mode_budget(
                    out_voc, budget_tokens, blind=blind_mode, retry_ok_fn=_pkt_retry_ok, is_probe=not _allow_min_search
                )
            )

        per_file_raw_tok = {lbl: estimate_tokens(sources_by_canonical[lbl]) for lbl in files}
        raw_total = sum(per_file_raw_tok.values())
        display_files = [event_labels[lbl] for lbl in files]
        blind_file_map_pkt = (
            {f"@F{i}": event_labels[lbl] for i, lbl in enumerate(files)} if blind_mode else {}
        )

        focus_hdr = ""
        if lambdaphone_meta is not None and lambdaphone_meta["scanned_files"] > lambdaphone_meta["selected_files"]:
            ch_s = "+".join(lambdaphone_meta["channels"]) or "fallback"
            focus_hdr = (
                f"# focus: N-Lambdaphone {lambdaphone_meta['selected_files']}/"
                f"{lambdaphone_meta['scanned_files']} files ({ch_s})\n"
            )
        if blind_mode:
            blind_hdr_files = ", ".join(
                f"@F{i} ({Path(event_labels[lbl]).suffix.lower() or 'text'})" for i, lbl in enumerate(files)
            )
            header = f"# PRISM PACKET (BLIND)\n{focus_hdr}# files ({len(files)}): {blind_hdr_files}\n"
        else:
            header = f"# PRISM PACKET | task: {task[:200]}\n{focus_hdr}# files ({len(files)}): {', '.join(display_files)}\n"
        # Reserve tokens for packet header + explicit footer
        overhead_reserve = estimate_tokens(header) + 52
        body_budget = max(64, budget_tokens - overhead_reserve)

        # Single small file (<= floor, fits budget) stays dry at unity gain;
        # multi-file batches always engage shared-bus task-sidechain ducking (prism_packet always has a task).
        passthrough_files: list[str] = []
        passthrough_blocks: list[str] = []
        skeleton_files: list[str] = []
        allow_auto_passthrough = (not blind_mode) and (not raw_keys) and (len(files) == 1) and (passthrough_floor > 0)

        if allow_auto_passthrough:
            cand_pt_files: list[str] = []
            cand_pt_blocks: list[str] = []
            for lbl in files:
                text = sources_by_canonical[lbl]
                ev_lbl = event_labels[lbl]
                ftok = per_file_raw_tok[lbl]
                fevs = events_by_canonical[lbl]
                is_small = ftok <= passthrough_floor
                is_truncated_tsx = Path(lbl).suffix.lower() in _JSX_SUFFIXES and _has_truncated_tsx_span(fevs, text)
                if is_small or is_truncated_tsx:
                    why = "tsx truncation guard" if (is_truncated_tsx and not is_small) else f"<= {passthrough_floor:,} floor"
                    cand_pt_files.append(lbl)
                    cand_pt_blocks.append(_format_raw_passthrough(ev_lbl, text, ftok, passthrough_floor, reason=why))
                else:
                    skeleton_files.append(lbl)

            pt_tok = estimate_tokens("\n\n".join(cand_pt_blocks) + "\n") if cand_pt_blocks else 0
            min_skel_room = 96 if skeleton_files else 0
            if cand_pt_files and pt_tok + min_skel_room <= body_budget:
                passthrough_files = cand_pt_files
                passthrough_blocks = cand_pt_blocks
            else:
                skeleton_files = list(files)
        else:
            skeleton_files = list(files)

        skel_events: list[SkeletonEvent] = [ev for lbl in skeleton_files for ev in events_by_canonical[lbl]]
        skel_sources: dict[str, str] = {event_labels[lbl]: sources_by_canonical[lbl] for lbl in skeleton_files}

        def _search_min_pkt_budget(floor_b: int, hi_hint: int) -> int | None:
            """Find minimum passing budget in ``[budget_tokens + 1, MAX_BUDGET_TOKENS]`` against the real pipeline, or ``None``."""
            if not _allow_min_search or _pkt_retry_ok is None or budget_tokens >= MAX_BUDGET_TOKENS:
                return None
            floor_b = min(MAX_BUDGET_TOKENS, max(budget_tokens + 1, floor_b))
            lo_b = max(budget_tokens, floor_b - 1)
            hi_b = min(MAX_BUDGET_TOKENS, max(floor_b, hi_hint))
            if _pkt_retry_ok(floor_b):
                if floor_b <= budget_tokens + 1 or not _pkt_retry_ok(floor_b - 1):
                    return floor_b
                lo_d, hi_d = budget_tokens, floor_b - 1
                while lo_d + 1 < hi_d:
                    mid_d = (lo_d + hi_d) // 2
                    if _pkt_retry_ok(mid_d):
                        hi_d = mid_d
                    else:
                        lo_d = mid_d
                return hi_d
            hi_ok = _pkt_retry_ok(hi_b) if hi_b > floor_b else False
            while not hi_ok and hi_b < MAX_BUDGET_TOKENS:
                lo_b = hi_b
                hi_b = min(MAX_BUDGET_TOKENS, hi_b * 2)
                hi_ok = _pkt_retry_ok(hi_b)
            if hi_ok:
                while lo_b + 1 < hi_b:
                    mid_b = (lo_b + hi_b) // 2
                    if _pkt_retry_ok(mid_b):
                        hi_b = mid_b
                    else:
                        lo_b = mid_b
                return hi_b
            return None

        def _pkt_budget_refusal(what: str, min_need: int | None, tail_hint: str) -> dict[str, Any]:
            if not _allow_min_search:
                return {"ok": False}
            if min_need is not None:
                msg = f"budget_tokens ({budget_tokens:,}) is too small to fit {what} (need >= {min_need:,} tokens). {tail_hint}"
            else:
                msg = (
                    f"budget_tokens ({budget_tokens:,}) is too small to fit {what} "
                    f"(exceeds MAX_BUDGET_TOKENS={MAX_BUDGET_TOKENS:,}). Shorten paths/lines or unpin oversized symbols."
                )
            err_d: dict[str, Any] = {
                "ok": False,
                "error": msg,
                "files": files,
                **resolved_meta_pkt,
                "budget_tokens": budget_tokens,
            }
            if min_need is not None:
                err_d["min_budget_tokens"] = min_need
            return _scrub_early_blind(err_d)

        # Minimum budget check: refuse cleanly if budget_tokens cannot fit even 1 signature per file
        files_with_events = [lbl for lbl in skeleton_files if events_by_canonical[lbl]]
        if files_with_events:
            if blind_mode:
                from prism.blind_prime import _symbol_leaf_name, alpha_normalize_signature

            def _min_stub_key(e: SkeletonEvent) -> tuple[int, str]:
                if blind_mode:
                    bsig = alpha_normalize_signature(
                        e.signature, path=e.path, symbol_name=_symbol_leaf_name(e.event_id), fn_start_index=0
                    )
                    h = (
                        f"[{e.band}:stub]: {bsig}"
                        if position_independent
                        else f"[{e.band}:stub] L{e.start_line}-L{e.end_line}: {bsig}"
                    )
                    return (len(h.encode("utf-8", "replace")), e.event_id)
                cid = _compact_event_id(e)
                h = (
                    f"[{e.band}:stub] {cid}"
                    if position_independent
                    else f"[{e.band}:stub] {cid} (L{e.start_line}-L{e.end_line})"
                )
                if e.signature:
                    h = f"{h}: {e.signature}"
                return (len(h.encode("utf-8", "replace")), e.event_id)

            one_per_file: list[CompressedEvent] = []
            for lbl in files_with_events:
                shortest_ev = min(events_by_canonical[lbl], key=_min_stub_key)
                shortest_tok = event_mode_tokens(shortest_ev, "stub", amortize_paths=not blind_mode)
                one_per_file.append(CompressedEvent(shortest_ev, "stub", shortest_tok, "min_check"))
            min_hdr_tok = sum(header_tokens_by_band(one_per_file, amortize_paths=not blind_mode).values())
            min_comp = CompressedSkeleton(
                events=tuple(one_per_file),
                raw_total_tokens=raw_total,
                compressed_total_tokens=min_hdr_tok + sum(ce.tokens_used for ce in one_per_file),
                compression_ratio=1.0,
                per_band_raw={},
                per_band_compressed={},
                sidechain_active=False,
            )
            min_skel_tok = estimate_tokens(
                render_skeleton(
                    min_comp,
                    skel_sources,
                    position_independent=position_independent,
                    blind=blind_mode,
                    blind_path_order=display_files if blind_mode else None,
                )
            )
            pt_reserve = (estimate_tokens("\n\n".join(passthrough_blocks)) + 4) if passthrough_blocks else 0
            min_budget_needed = estimate_tokens(header) + 40 + pt_reserve + min_skel_tok
            if min_budget_needed > budget_tokens:
                early_floor = max(budget_tokens + 1, min_budget_needed)
                min_budget_found = _search_min_pkt_budget(early_floor, early_floor * 2)
                return _pkt_budget_refusal(
                    f"even 1 signature per file across {len(files_with_events)} files",
                    min_budget_found,
                    "Increase budget_tokens or pass fewer paths.",
                )

        resolved_keys, _, _ = _resolve_event_ids(raw_keys, skel_events) if raw_keys and skel_events else ([], [], {})
        fm_ids, fm_signals = extract_fm_modulator(task, skel_events) if skel_events else ([], [])
        effective_keys = list(dict.fromkeys([*resolved_keys, *fm_ids]))

        omitted_ids: list[str] = []
        truncated = False
        included_ids: list[str] = []
        shared_bus_active = False
        synergy_summary_pkt: dict[str, Any] | None = None
        halo_counts: dict[str, Any] = {"hop0": 0, "hop1": 0, "hop2": 0, "promoted_hop1": 0, "duck_gain": 1.0}
        deess_info: dict[str, Any] = {"deessed_events": 0, "gated_events": 0, "tokens_saved": 0}
        unmask_info: dict[str, Any] = {"notched_events": 0, "colliding_bands": [], "tokens_unmasked": 0}
        aa_info: dict[str, Any] = {"oversampled": 0, "oversampled_ids": [], "nyquist_hotspots": [], "max_slew_rate": 0.0}
        final_rad_receipt: list[dict[str, Any]] = []
        imd_info: dict[str, Any] = {"imd_risk": 0.0, "severity": "none", "non_harmonic_pairs": []}
        gd_meta: dict[str, Any] | None = None
        thermo_meta: dict[str, Any] | None = None
        isomers_meta: dict[str, Any] | None = None
        kinetics_meta: dict[str, Any] | None = None
        stoich_meta: dict[str, Any] | None = None
        psycho_meta: dict[str, Any] | None = None
        sk_info: dict[str, Any] = {"active": False, "gain_reduction_db": 0.0, "demoted_events": 0, "parallel_boosted": 0}
        demand_info: dict[str, Any] | None = None
        gut_info: dict[str, Any] | None = None
        node_delta_info: dict[str, Any] | None = None
        pending_node_ids: tuple[dict[str, Any], tuple[str, ...]] | None = None
        frame_stats: dict[str, Any] | None = None
        token_ledger: dict[str, Any] | None = None
        cost_passthrough_info: dict[str, Any] | None = None
        if len(files) == 1 and events_by_canonical[files[0]]:
            _single_evs = events_by_canonical[files[0]]
            if blind_mode:
                _single_skel_est = sum(ev.stub_tokens for ev in _single_evs)
            else:
                _single_skel_est = (
                    _file_header_tokens(event_labels[files[0]])
                    + sum(amortized_event_tokens(ev, "stub") for ev in _single_evs)
                )
            _prefer_raw, _cost_meta = should_passthrough_cost_based(raw_total, _single_skel_est)
            cost_passthrough_info = {"prefer_raw": _prefer_raw, **_cost_meta}
        req_preset = str(arguments.get("preset", "") or "").strip().upper()
        compact_response = bool(arguments.get("compact", False))
        pkt_cache_key = (
            tuple((fp.label, fp.real_path, fp.sha256) for fp in fingerprints),
            task,
            tuple(raw_keys),
            passthrough_floor,
            include_event_ids,
            position_independent,
            blind_mode,
            branch_guards_enabled,
            req_preset,
            bool(arguments.get("gut_feeling", True)),
            arguments.get("collapse_gaps"),
            compact_response,
            raw_focus_top_k,
            lambdaphone_meta["scanned_files"] if lambdaphone_meta is not None else 0,
        )
        # OpenCV ocl.cpp bounded-slack best-fit packet reuse — strictly gated on hard budget_tokens ceiling
        cache_hit, cached_res, cache_meta = (
            self._packet_cache.get(pkt_cache_key, budget_tokens) if _allow_min_search else (False, None, {})
        )
        if cache_hit and isinstance(cached_res, dict):
            out_cached = {**cached_res, "packet_cache": cache_meta}
            old_budget = cached_res.get("budget_tokens")
            pkt_txt = out_cached.get("packet")
            if isinstance(pkt_txt, str):
                if isinstance(old_budget, int) and old_budget != budget_tokens:
                    out_cached["budget_tokens"] = budget_tokens
                    head_body_c, sep_c, _ = pkt_txt.rpartition("\n# PRISM PACKET FOOTER | ")
                    if sep_c:
                        base_hb_c = head_body_c[:-1] if head_body_c.endswith("\n") else head_body_c
                        settled_c, counted_pt, ratio_c, savings_c = _settle_packet_footer(
                            base_hb_c,
                            raw_total=int(out_cached.get("raw_tokens", raw_total)),
                            budget_tokens=budget_tokens,
                            is_trunc=bool(out_cached.get("truncated", False)),
                            omitted_count=int(out_cached.get("omitted_events", 0)),
                            all_unparsed=out_cached.get("mode") == "unparsed",
                        )
                        out_cached["packet"] = settled_c
                        out_cached["packet_tokens"] = counted_pt
                        out_cached["compression_ratio"] = ratio_c
                        out_cached["savings_pct"] = savings_c
                    else:
                        out_cached["packet_tokens"] = estimate_tokens(pkt_txt)
                if estimate_tokens(out_cached["packet"]) > budget_tokens:
                    cache_hit = False
            if cache_hit:
                if skel_events:
                    curr_nids, _ = compute_node_ids(skel_events, skel_sources)
                    skel_path_prefixes = tuple(f"{p}::" for p in skel_sources)
                    with self._lock:
                        prev_sub = {
                            k: v
                            for k, v in self._last_node_ids.items()
                            if k.startswith(skel_path_prefixes) or k in curr_nids
                        }
                        if prev_sub:
                            nd_cached = diff_node_states(prev_sub, curr_nids).to_dict()
                            if blind_mode:
                                _rev_c = {real_p: alias for alias, real_p in (blind_file_map_pkt or {}).items()}
                                _ev_c = {ev.event_id: ev for ev in skel_events}

                                def _blind_cid(eid: str) -> str:
                                    eo = _ev_c.get(eid)
                                    if eo is not None:
                                        return f"{_rev_c.get(eo.path, '@F?')}:L{eo.start_line}-L{eo.end_line}"
                                    if "::" in eid:
                                        pp, _ = eid.split("::", 1)
                                        return f"{_rev_c.get(pp, '@F?')}:L?"
                                    return _rev_c.get(eid, "@F?")

                                nd_cached = dict(nd_cached)
                                for _nk in ("changed_ids", "added_ids", "removed_ids"):
                                    if isinstance(nd_cached.get(_nk), list):
                                        nd_cached[_nk] = [_blind_cid(str(x)) for x in nd_cached[_nk]]
                            out_cached["node_delta"] = nd_cached
                        else:
                            out_cached.pop("node_delta", None)
                        for k in list(prev_sub):
                            if k not in curr_nids:
                                self._last_node_ids.pop(k, None)
                        self._last_node_ids.update(curr_nids)
                return out_cached

        if req_preset in KNOB_PRESETS:
            preset_name, preset_cfg = req_preset, dict(KNOB_PRESETS[req_preset])
        else:
            preset_name, preset_cfg = select_knob_preset(raw_total)
        pt_text = "\n\n".join(passthrough_blocks) if passthrough_blocks else ""

        if skel_events:
            pt_tok = estimate_tokens(pt_text) + 4 if pt_text else 0
            skel_body_budget = max(64, body_budget - pt_tok)
            multi_file_bus_duck = (len(skeleton_files) > 1) and (len({ev.path for ev in skel_events}) > 1)

            # Precompute intra-slice call graph ONCE (AST-scoped for Python, lexical fallback for non-Python)
            directed_call_edges = _extract_directed_call_edges(skel_events, skel_sources)
            _undir_edges: dict[str, set[str]] = {}
            for _src_id, _dst_ids in directed_call_edges.items():
                _undir_edges.setdefault(_src_id, set()).update(_dst_ids)
                for _dst_id in _dst_ids:
                    _undir_edges.setdefault(_dst_id, set()).add(_src_id)
            shared_call_edges = {k: tuple(sorted(v)) for k, v in _undir_edges.items() if v}

            # [0] Mesa NIR + GEGL + Blender Backward Demand Pass (eliminates dead A<->B mutual cycles)
            demand_res = backward_demand_pass(
                skel_events,
                skel_sources,
                anchor_ids=effective_keys,
                task=task,
                call_edges=shared_call_edges,
            )
            demand_info = demand_res.to_dict()

            # [1] Primary Routing: Shared Bus Multiband + Hermitian Synergy Fuse/Duck (Ch. 12 Fig. 12.13)
            comp = _compress_with_shared_bus(
                skel_events,
                skel_sources,
                explicit_keys=effective_keys,
                task=task,
                enable_bus_task_ducking=multi_file_bus_duck,
                call_edges=shared_call_edges,
                amortize_paths=not blind_mode,
            )
            # Distinguish auto-extracted FM modulators from explicit user-pinned sidechain_key_ids:
            # FM modulators keep top priority (reason="fm_modulator") but can degrade full->stub if
            # giant multi-hundred-line bodies would otherwise starve sibling files into blind gaps.
            if fm_ids:
                explicit_user_set = set(resolved_keys)
                fm_only_set = set(fm_ids) - explicit_user_set
                if fm_only_set:
                    comp = _rebuild_compressed(
                        comp,
                        [
                            CompressedEvent(ce.event, ce.mode, ce.tokens_used, "fm_modulator")
                            if ce.reason == "sidechain_key" and ce.event.event_id in fm_only_set
                            else ce
                            for ce in comp.events
                        ],
                        amortize_paths=not blind_mode,
                    )
            if multi_file_bus_duck:
                comp, synergy_summary_pkt = _apply_synergy_bus(
                    comp,
                    skel_events,
                    skel_sources,
                    task=task,
                    explicit_keys=effective_keys,
                    amortize_paths=not blind_mode,
                )
            anchor_p = synergy_summary_pkt["anchor"] if synergy_summary_pkt else (event_labels[skeleton_files[0]] if skeleton_files else "")
            fused_p = [r["file"] for r in synergy_summary_pkt["fused_primes"]] if synergy_summary_pkt else []

            # [2] Chain C Step 1 — Pre-Compression Gate & Split-Band De-Esser FIRST (Reiss & McPherson Ch. 12 p. 293)
            amort_pkt = not blind_mode
            comp, gated_ids, deess_info = apply_split_band_deesser(
                comp,
                skel_body_budget,
                task=task,
                addr_floor_cap_ratio=float(preset_cfg["addr_floor_cap_ratio"]),
                addr_floor_cap_min=int(preset_cfg["addr_floor_cap_min"]),
                amortize_paths=amort_pkt,
            )

            # [3] Chain C Step 2 — Lookahead Soft-Knee Compressor with S/M/L full-promote cap + OpenMC 5% hysteresis
            if multi_file_bus_duck or comp.compressed_total_tokens > skel_body_budget:
                comp, sk_info = apply_lookahead_soft_knee(
                    comp,
                    skel_body_budget,
                    task=task,
                    full_promote_raw_cap=int(preset_cfg["full_promote_raw_cap"]),
                    hysteresis_margin=0.05,
                    amortize_paths=amort_pkt,
                )

            # [4] Chain C Step 3 — Cross-Adaptive Dynamic Unmasking EQ with S/M/L collision floor
            if multi_file_bus_duck:
                comp, unmask_info = apply_cross_adaptive_unmask(
                    comp,
                    anchor_path=anchor_p,
                    task=task,
                    collision_floor_tokens=int(preset_cfg["collision_floor_tokens"]),
                    amortize_paths=amort_pkt,
                )

            # [5] Chain C Step 4 — Anti-Alias Slew Oversampling AFTER Gate/Soft-Knee/Unmask (protects Nyquist invariants!)
            aa_min_h = int(preset_cfg["aa_min_headroom"])
            aa_headroom = max(aa_min_h, skel_body_budget - comp.compressed_total_tokens) if skel_body_budget >= 320 else 0
            if aa_headroom > 0:
                comp, aa_info = apply_anti_alias_oversample(
                    comp,
                    skel_sources,
                    task=task,
                    headroom_tokens=aa_headroom,
                    amortize_paths=amort_pkt,
                )

            # [5b] Bio Stop-Brake Survival Gate ("Moderna Trap" Guard): pin compact brake-heavy spans within headroom
            stop_brake_info: dict[str, Any] | None = None
            from prism.bio_primitives import apply_stop_brake_pinning

            sb_headroom = max(0, skel_body_budget - comp.compressed_total_tokens)
            comp, stop_brake_info = apply_stop_brake_pinning(
                comp,
                skel_sources,
                max_pins=3,
                max_pin_tokens=200,
                headroom_tokens=sb_headroom,
                amortize_paths=amort_pkt,
                blind=blind_mode,
                strip_blind_fn=_strip_blind_comments_and_docstrings if blind_mode else None,
            )

            shared_bus_active = comp.sidechain_active and multi_file_bus_duck

            # [6] Final Budget Ceiling Limiter — hold back S/M/L reverb reserve so Halo isn't starved to 0!
            pkt_call_edges = directed_call_edges if not blind_mode else None
            pkt_branch_guards = (
                _select_packet_branch_guards(
                    skeleton_files,
                    event_labels,
                    skel_sources,
                    events_by_canonical,
                    skel_events,
                    task=task,
                    effective_keys=effective_keys,
                    directed_call_edges=directed_call_edges,
                    skel_body_budget=skel_body_budget,
                    position_independent=position_independent,
                )
                if (branch_guards_enabled and not blind_mode)
                else None
            )
            ev_by_skel_lbl = {event_labels[lbl]: events_by_canonical[lbl] for lbl in skeleton_files}
            cg_pre_6 = bool(
                arguments.get(
                    "collapse_gaps",
                    (bool(gated_ids) or preset_name in ("M", "L")) and any(ce.mode in ("full", "stub") for ce in comp.events),
                )
            )
            reverb_reserve = int(skel_body_budget * float(preset_cfg["reverb_reserve_ratio"])) if skel_body_budget >= 400 else 0
            limiter_budget = max(64, skel_body_budget - reverb_reserve)
            comp, demote_omitted, demote_trunc = _demote_compressed_to_budget(
                comp,
                skel_sources,
                limiter_budget,
                task=task,
                preserve_per_file=True,
                blind=blind_mode,
                blind_path_order=display_files if blind_mode else None,
                call_edges=pkt_call_edges,
                branch_guards=pkt_branch_guards,
                collapse_gaps=cg_pre_6,
                all_events_by_path=ev_by_skel_lbl,
                position_independent=position_independent,
                amortize_paths=amort_pkt,
            )
            omitted_ids = [*gated_ids, *demote_omitted]
            truncated = bool(gated_ids) or demote_trunc

            # [7] Pure Data `switch~`/`bang` Gut Feeling + Ducked 2-Hop Reverb Halo AT END of chain
            full_ids_now = [ce.event.event_id for ce in comp.events if ce.mode == "full"]
            gut_enabled = bool(arguments.get("gut_feeling", True))
            gut_res = evaluate_gut_feeling(
                skel_events,
                skel_sources,
                full_ids=full_ids_now,
                elided_ids=omitted_ids,
                call_edges=shared_call_edges,
                enabled=gut_enabled,
            )
            gut_info = gut_res.to_dict()
            seed_ids = list(effective_keys) if effective_keys else full_ids_now[:4]
            if not seed_ids:
                seed_ids = [ce.event.event_id for ce in comp.events if ce.mode == "stub"][:4]
            if seed_ids:
                cg_7 = bool(
                    arguments.get(
                        "collapse_gaps",
                        (truncated or preset_name in ("M", "L")) and any(ce.mode in ("full", "stub") for ce in comp.events),
                    )
                )
                direct_tok = estimate_tokens(
                    render_skeleton(
                        comp,
                        skel_sources,
                        collapse_gaps=cg_7,
                        all_events_by_path=ev_by_skel_lbl,
                        position_independent=position_independent,
                        blind=blind_mode,
                        blind_path_order=display_files if blind_mode else None,
                        call_edges=pkt_call_edges,
                        branch_guards=pkt_branch_guards,
                    )
                )
                reverb_headroom = max(0, skel_body_budget - direct_tok)
                direct_level = direct_tok / max(1.0, float(skel_body_budget))
                duck_gain = max(0.0, 1.0 - (direct_level / 0.95) ** 2)
                reverb_cap = int(reverb_headroom * min(1.0, 0.30 + 0.70 * duck_gain)) if reverb_headroom > 0 else 0
                if not blind_mode and directed_call_edges and reverb_headroom >= 160:
                    # Reserve a rendered-token pocket for Stage [7b] compact [BAND:addr] callee closure
                    # and scale `reverb_cap` for stub+edge+guard rendering overhead so halo doesn't starve [7b].
                    if pkt_branch_guards:
                        callee_pocket = min(380, max(260, int(reverb_headroom * 0.72)))
                        reverb_cap = max(0, min(reverb_cap, int((reverb_headroom - callee_pocket) * 0.35)))
                    else:
                        callee_pocket = min(280, max(180, int(reverb_headroom * 0.65)))
                        reverb_cap = max(0, min(reverb_cap, int((reverb_headroom - callee_pocket) * 0.50)))
                comp, halo_counts = apply_reverb_halo(
                    comp,
                    skel_events,
                    skel_sources,
                    seed_ids=seed_ids,
                    max_added_tokens=reverb_cap,
                    duck_gain=duck_gain,
                    call_edges=shared_call_edges,
                    amortize_paths=amort_pkt,
                )

            # [7b] Direct Call-Edge Closure Backfill: promote elided 1-hop callees referenced in
            # rendered `-> ...` call-edge lists (across full/stub/addr callers) into compact 1-line
            # `[BAND:addr]` entries first, then upgrade existing `addr` callees to `stub` if generous
            # headroom remains — strictly bounded inside `skel_body_budget` (zero `[clipped to budget]`).
            if not blind_mode and directed_call_edges and comp.events:
                ev_by_id_all = {ev.event_id: ev for ev in skel_events}
                kind_by_id_all = {ev.event_id: ev.kind for ev in skel_events}
                orig_pos_7b = {ev.event_id: pos for pos, ev in enumerate(skel_events)}
                rel_sym_7b = (
                    dict(zip((ev.event_id for ev in skel_events), score_task_relevance(skel_events, task, include_path_terms=False)))
                    if task.strip()
                    else {}
                )
                _primary_reasons_7b = frozenset(
                    {"sidechain_key", "fm_modulator", "focus", "neighbor_guard", "reverb_1hop", "task", "synergy_fuse"}
                )
                for _round_7b in range(2):
                    has_vis_7b = any(ce.mode in ("full", "stub") for ce in comp.events)
                    cg_7b = bool(arguments.get("collapse_gaps", (truncated or preset_name in ("M", "L")) and has_vis_7b))

                    def _render_tok_7b(cand_comp: CompressedSkeleton) -> int:
                        return estimate_tokens(
                            render_skeleton(
                                cand_comp,
                                skel_sources,
                                collapse_gaps=cg_7b,
                                all_events_by_path=ev_by_skel_lbl,
                                position_independent=position_independent,
                                call_edges=pkt_call_edges,
                                branch_guards=pkt_branch_guards,
                            )
                        )

                    curr_tok_7b = _render_tok_7b(comp)
                    max_tok_7b = skel_body_budget - 16
                    callee_headroom = max_tok_7b - curr_tok_7b
                    if callee_headroom < 14:
                        break
                    comp_idx_by_id = {ce.event.event_id: idx for idx, ce in enumerate(comp.events)}
                    visible_id_set = set(comp_idx_by_id.keys())
                    rendered_edge_hits: Counter[str] = Counter()
                    callee_hits: Counter[str] = Counter()
                    primary_callee_hits: Counter[str] = Counter()
                    caller_rel_sum: dict[str, float] = {}
                    for ce_c in comp.events:
                        cid = ce_c.event.event_id
                        is_pri = ce_c.reason in _primary_reasons_7b
                        c_rel = rel_sym_7b.get(cid, 0.0)
                        all_out = directed_call_edges.get(cid, ())
                        if not all_out:
                            continue
                        shown_out = (
                            set(all_out)
                            if ce_c.mode == "full"
                            else set(_select_call_edge_targets(ce_c.event, directed_call_edges, kind_by_id_all))
                        )
                        for tgt in all_out:
                            if tgt == cid:
                                continue
                            ev_t = ev_by_id_all.get(tgt)
                            if ev_t is None or ev_t.kind not in ("func", "async_func", "method"):
                                continue
                            callee_hits[tgt] += 1
                            if c_rel > 0.0:
                                caller_rel_sum[tgt] = caller_rel_sum.get(tgt, 0.0) + c_rel
                            if tgt in shown_out:
                                rendered_edge_hits[tgt] += 1
                            if is_pri:
                                primary_callee_hits[tgt] += 1
                    # Also include omitted task-relevant cross-file callers of visible hubs
                    # (e.g. a helper in file A that directly calls a visible native/dispatch entry in file B).
                    omitted_set: set[str] = {eid for eid in callee_hits if eid not in visible_id_set}
                    cross_call_hits: Counter[str] = Counter()
                    bridge_hits: Counter[str] = Counter()
                    for src_eid, dsts in directed_call_edges.items():
                        if src_eid in visible_id_set:
                            continue
                        ev_s = ev_by_id_all.get(src_eid)
                        if ev_s is None or ev_s.kind not in ("func", "async_func", "method"):
                            continue
                        vis_dsts = [d for d in dsts if d != src_eid and d in visible_id_set]
                        if not vis_dsts:
                            continue
                        x_cnt = sum(1 for d in vis_dsts if ev_by_id_all[d].path != ev_s.path)
                        if src_eid in omitted_set or (x_cnt > 0 and rel_sym_7b.get(src_eid, 0.0) > 0.0):
                            omitted_set.add(src_eid)
                            bridge_hits[src_eid] = len(vis_dsts)
                            if x_cnt > 0:
                                cross_call_hits[src_eid] = x_cnt
                    omitted_candidates = sorted(omitted_set)
                    items_7b = list(comp.events)
                    rescued_list: list[str] = []
                    added_7b = 0
                    changed_7b = False

                    # Pass A: Rescue omitted 1-hop callees & task-matched cross-file callers as compact `[BAND:addr]`
                    if omitted_candidates:
                        ranked_omitted = sorted(
                            omitted_candidates,
                            key=lambda eid: (
                                -(
                                    1
                                    if (
                                        rendered_edge_hits[eid] > 0
                                        or (cross_call_hits[eid] > 0 and rel_sym_7b.get(eid, 0.0) > 0.0)
                                    )
                                    else 0
                                ),
                                -round(
                                    rel_sym_7b.get(eid, 0.0)
                                    + 0.65 * caller_rel_sum.get(eid, 0.0)
                                    + 3.0 * min(3, rendered_edge_hits[eid])
                                    + 5.0
                                    * min(2, cross_call_hits[eid])
                                    * (1.0 if rel_sym_7b.get(eid, 0.0) > 0.0 else 0.25)
                                    + 1.5 * min(2, bridge_hits[eid])
                                    + 0.5 * math.log2(max(1, ev_by_id_all[eid].raw_tokens // 64)),
                                    4,
                                ),
                                -primary_callee_hits[eid],
                                -callee_hits[eid],
                                event_mode_tokens(ev_by_id_all[eid], "addr", amortize_paths=True),
                                eid,
                            ),
                        )
                        for eid in ranked_omitted:
                            ev_t = ev_by_id_all[eid]
                            edge_extra = 8 if directed_call_edges.get(eid) else 0
                            guard_extra = (
                                estimate_tokens(
                                    _format_branch_guard_suffix(
                                        ev_t, pkt_branch_guards, include_line=not position_independent
                                    )
                                )
                                if pkt_branch_guards
                                else 0
                            )
                            addr_tok_t = event_mode_tokens(ev_t, "addr", amortize_paths=True)
                            addr_need = max(8, addr_tok_t + edge_extra + guard_extra)
                            if added_7b + addr_need > callee_headroom:
                                continue
                            items_7b.append(CompressedEvent(ev_t, "addr", addr_tok_t, "callee_edge"))
                            rescued_list.append(eid)
                            added_7b += addr_need
                            changed_7b = True

                    # Pass B: Only when no omitted rendered-edge callees remain and generous headroom exists,
                    # upgrade existing `addr` callees of `[full]/[stub]` callers to `[stub]`.
                    if not changed_7b and callee_headroom >= 64:
                        stub_caller_targets = [
                            eid
                            for eid in callee_hits
                            if eid in comp_idx_by_id and items_7b[comp_idx_by_id[eid]].mode == "addr"
                        ]
                        stub_caller_targets.sort(
                            key=lambda eid: (
                                -primary_callee_hits[eid],
                                -rendered_edge_hits[eid],
                                -callee_hits[eid],
                                -ev_by_id_all[eid].raw_tokens,
                                eid,
                            )
                        )
                        for eid in stub_caller_targets:
                            ev_t = ev_by_id_all[eid]
                            idx_c = comp_idx_by_id[eid]
                            stub_tok_t = event_mode_tokens(ev_t, "stub", amortize_paths=True)
                            est_need = max(8, stub_tok_t - items_7b[idx_c].tokens_used)
                            if added_7b + est_need > callee_headroom:
                                continue
                            items_7b[idx_c] = CompressedEvent(ev_t, "stub", stub_tok_t, "reverb_1hop")
                            added_7b += est_need
                            changed_7b = True

                    if not changed_7b:
                        break
                    # Restore source order and verify exact rendered tokens fit inside `max_tok_7b`
                    if rescued_list:
                        kept_rescued = list(rescued_list)
                        base_items = list(comp.events)
                        while kept_rescued:
                            trial_items = [
                                *base_items,
                                *(
                                    CompressedEvent(
                                        ev_by_id_all[eid],
                                        "addr",
                                        event_mode_tokens(ev_by_id_all[eid], "addr", amortize_paths=True),
                                        "callee_edge",
                                    )
                                    for eid in kept_rescued
                                ),
                            ]
                            trial_items.sort(key=lambda ce: orig_pos_7b.get(ce.event.event_id, 10**9))
                            trial_comp = _rebuild_compressed(comp, trial_items, amortize_paths=True)
                            if _render_tok_7b(trial_comp) <= max_tok_7b:
                                comp = trial_comp
                                rescued_set = set(kept_rescued)
                                omitted_ids = [oid for oid in omitted_ids if oid not in rescued_set]
                                gated_ids = [gid for gid in gated_ids if gid not in rescued_set]
                                truncated = bool(omitted_ids)
                                break
                            kept_rescued.pop()
                        else:
                            break
                    else:
                        items_7b.sort(key=lambda ce: orig_pos_7b.get(ce.event.event_id, 10**9))
                        trial_comp = _rebuild_compressed(comp, items_7b, amortize_paths=True)
                        if _render_tok_7b(trial_comp) <= max_tok_7b:
                            comp = trial_comp
                        else:
                            break

            # [8] Anti-starvation floor (Blender conservative fallback / NIR assert_not_starved):
            # If the budget limiter demoted every event to `addr`, promote top task-ranked events
            # to `stub`/`full` within budget so we NEVER emit a signature-free all-gap packet!
            if comp.events and not any(ce.mode in ("full", "stub") for ce in comp.events):
                ce_list = list(comp.events)
                rel_scores = score_task_relevance([ce.event for ce in ce_list], task, include_path_terms=True) if task.strip() else [0.0] * len(ce_list)
                order_idx = sorted(
                    range(len(ce_list)),
                    key=lambda idx: (-rel_scores[idx], event_mode_tokens(ce_list[idx].event, "stub", amortize_paths=amort_pkt)),
                )
                used_tok = sum(header_tokens_by_band(ce_list, amortize_paths=amort_pkt).values()) + sum(
                    ce.tokens_used for ce in ce_list
                )
                promoted_n = 0
                for idx in order_idx:
                    ev = ce_list[idx].event
                    full_t = event_mode_tokens(ev, "full", amortize_paths=amort_pkt)
                    stub_t = event_mode_tokens(ev, "stub", amortize_paths=amort_pkt)
                    if promoted_n < 2 and ev.raw_tokens <= int(preset_cfg["full_promote_raw_cap"]) and (used_tok - ce_list[idx].tokens_used + full_t) <= skel_body_budget:
                        used_tok = used_tok - ce_list[idx].tokens_used + full_t
                        ce_list[idx] = CompressedEvent(ev, "full", full_t, "anti_starve_full")
                        promoted_n += 1
                    elif (used_tok - ce_list[idx].tokens_used + stub_t) <= skel_body_budget:
                        used_tok = used_tok - ce_list[idx].tokens_used + stub_t
                        ce_list[idx] = CompressedEvent(ev, "stub", stub_t, "anti_starve_stub")
                        promoted_n += 1
                    if promoted_n >= 8:
                        break
                if promoted_n > 0:
                    comp = _rebuild_compressed(comp, ce_list, amortize_paths=amort_pkt)

            # [8b] Anchor Full-Body Guarantee: on large C/C++ corpora (L preset), ensure at least
            # 1-2 top task-matched functions fit as `full` when headroom permits (eliminates Full=0 blind spots).
            if comp.events and not any(ce.mode == "full" for ce in comp.events) and skel_body_budget >= 400:
                ce_list_f = list(comp.events)
                rel_f = score_task_relevance([ce.event for ce in ce_list_f], task, include_path_terms=True) if task.strip() else [0.0] * len(ce_list_f)
                eff_set = set(effective_keys)
                max_anchor_raw = min(380, max(int(preset_cfg["full_promote_raw_cap"]), skel_body_budget // 4))
                cand_f = [
                    idx for idx, ce in enumerate(ce_list_f)
                    if ce.event.kind in ("func", "method")
                    and ce.event.raw_tokens <= max_anchor_raw
                    and (ce.event.event_id in eff_set or rel_f[idx] > 0.0)
                ]
                cand_f.sort(key=lambda idx: (-(1 if ce_list_f[idx].event.event_id in eff_set else 0), -rel_f[idx], ce_list_f[idx].event.raw_tokens))
                cg_8b = bool(
                    arguments.get(
                        "collapse_gaps",
                        (truncated or preset_name in ("M", "L")) and any(ce.mode in ("full", "stub") for ce in comp.events),
                    )
                )
                used_f = estimate_tokens(
                    render_skeleton(
                        comp,
                        skel_sources,
                        collapse_gaps=cg_8b,
                        all_events_by_path=ev_by_skel_lbl,
                        position_independent=position_independent,
                        blind=blind_mode,
                        blind_path_order=display_files if blind_mode else None,
                        call_edges=pkt_call_edges,
                        branch_guards=pkt_branch_guards,
                    )
                )
                promoted_f = 0
                for idx in cand_f:
                    ev = ce_list_f[idx].event
                    full_t = event_mode_tokens(ev, "full", amortize_paths=amort_pkt)
                    delta_f = max(0, full_t - ce_list_f[idx].tokens_used)
                    if used_f + delta_f <= skel_body_budget:
                        used_f += delta_f
                        ce_list_f[idx] = CompressedEvent(ev, "full", full_t, "anchor_full_floor")
                        promoted_f += 1
                    if promoted_f >= 2:
                        break
                if promoted_f > 0:
                    comp = _rebuild_compressed(comp, ce_list_f, amortize_paths=amort_pkt)

            if not compact_response:
                # Budget cuts and floor promotions can change the anti-alias receipt.
                final_modes = dict.fromkeys(omitted_ids, "omitted")
                final_modes.update((ce.event.event_id, ce.mode) for ce in comp.events)
                emitters = []
                for ev in skel_events:
                    event_mode = final_modes.get(ev.event_id)
                    if event_mode is None or event_mode == "full":
                        continue
                    rad = measure_event_radiation(ev, skel_sources.get(ev.path, ""))
                    if rad.emits_radiation:
                        emitters.append((ev.event_id, event_mode, rad))
                emitters.sort(key=lambda item: (-item[2].gamma, -item[2].beta, item[0]))
                final_rad_receipt = [
                    {"event_id": eid, "mode": event_mode, "tier": rad.tier, "badges": list(rad.badges)}
                    for eid, event_mode, rad in emitters[:8]
                ]

            # [9] Ch. 4 All-Pass Phaser + Tracktion `nodeID` state delta + Audacity `FrameStats`
            comp = phaser_order_events(
                comp,
                anchor_path=anchor_p,
                fused_files=fused_p,
                call_edges=directed_call_edges,
                amortize_paths=amort_pkt,
            )
            gd = measure_group_delay(
                [ce.event.event_id for ce in comp.events],
                directed_call_edges,
                token_weights={ce.event.event_id: ce.tokens_used for ce in comp.events},
            )
            if gd.edge_count > 0:
                gd_meta = {
                    "edges": gd.edge_count,
                    "inversion_rate": gd.inversion_rate,
                    "dispersion": gd.dispersion_score,
                }
            if not compact_response:
                le = measure_landauer_erasure(skel_events, comp.events, skel_sources)
                if le.total_events > 0:
                    thermo_meta = {
                        "retained_bits_pct": le.retained_bits_pct,
                        "erasure_ratio": le.erasure_ratio,
                        "mean_entropy_bits": le.mean_entropy_bits,
                    }
                try:
                    iso_rep = detect_structural_isomers(skel_events, skel_sources, min_ops=6, top_k=6)
                    if (
                        iso_rep.clone_group_count
                        or iso_rep.isomer_group_count
                        or iso_rep.chiral_inversion_count
                    ):
                        isomers_meta = {
                            "clone_groups": iso_rep.clone_group_count,
                            "clone_members": iso_rep.clone_member_count,
                            "isomer_groups": iso_rep.isomer_group_count,
                            "chiral_inversions": iso_rep.chiral_inversion_count,
                        }
                except Exception:
                    isomers_meta = None
                if directed_call_edges and len(directed_call_edges) <= 256:
                    try:
                        kin = analyze_catalysis_and_bottlenecks(directed_call_edges, top_k=4)
                        seed = kin.catalysts[0].node if kin.catalysts else next(iter(directed_call_edges))
                        imp = compute_impulse_response(directed_call_edges, [seed], gain=0.85, steps=24, top_k=4)
                        kinetics_meta = {
                            "bibo_stable": imp.bibo_stable,
                            "peak_gain": imp.peak_gain,
                            "t60_hops": imp.t60_hops,
                            "top_catalyst_betweenness": round(kin.top_catalyst_betweenness, 6),
                        }
                    except Exception:
                        kinetics_meta = None
                if sources_by_canonical and len(sources_by_canonical) <= 64:
                    try:
                        from prism.stoich import audit_resource_stoichiometry

                        st_audit = audit_resource_stoichiometry(sources_by_canonical)
                        if st_audit.functions_with_ops > 0:
                            stoich_meta = {
                                "balance_ratio": st_audit.stoichiometry.balance_ratio,
                                "conserved_moieties": len(st_audit.stoichiometry.conservation_laws),
                                "unbalanced_species": len(st_audit.unbalanced_species),
                                "rank": st_audit.stoichiometry.rank,
                            }
                    except Exception:
                        stoich_meta = None
                if files:
                    try:
                        from prism.psycho import (
                            analyze_loudness_dynamics,
                            analyze_psychoacoustic_masking,
                            compute_fisher_rao_distance,  # noqa: F401  (imported for API parity; scalar fx only)
                        )

                        ps_band_tokens: dict[str, int] = {}
                        for ps_lbl in files:
                            ps_band = infer_se_band(event_labels[ps_lbl])
                            ps_band_tokens[ps_band] = ps_band_tokens.get(ps_band, 0) + estimate_tokens(
                                sources_by_canonical[ps_lbl]
                            )
                        ps_symbol_tokens = {ev.event_id: max(1, int(ev.raw_tokens or 0)) for ev in all_events}
                        mask_rep = analyze_psychoacoustic_masking(ps_band_tokens)
                        if mask_rep.active_band_count > 0:
                            loud_rep = analyze_loudness_dynamics(ps_symbol_tokens)
                            psycho_meta = {
                                "masked_bands": len(mask_rep.masked_bands),
                                "min_smr_db": mask_rep.min_smr_db,
                                "crest_factor_db": loud_rep.crest_factor_db,
                                "regime": loud_rep.regime,
                            }
                    except Exception:
                        psycho_meta = None
            if multi_file_bus_duck:
                active_evs = [ce.event for ce in comp.events if ce.mode in ("full", "stub")]
                imd_info = measure_imd_crosstalk(active_evs, skel_sources)

            # Tracktion `nodeID` delta against previous packet reads in this server (diff+commit atomically once ok=True!)
            if _allow_min_search:
                curr_nids, _ = compute_node_ids(skel_events, skel_sources)
                skel_path_prefixes = tuple(f"{p}::" for p in skel_sources)
                pending_node_ids = (curr_nids, skel_path_prefixes)

            # Render with libembroidery / Audacity `-N` jump-run gap collapse when truncated or M/L corpus
            # AND at least 1 stub/full event survives (never collapse an entire packet into gap markers).
            ev_by_skel_lbl = {event_labels[lbl]: events_by_canonical[lbl] for lbl in skeleton_files}
            has_visible_sig = any(ce.mode in ("full", "stub") for ce in comp.events)
            use_gap_collapse = bool(arguments.get("collapse_gaps", (truncated or preset_name in ("M", "L")) and has_visible_sig))
            skel_body = render_skeleton(
                comp,
                skel_sources,
                collapse_gaps=use_gap_collapse,
                all_events_by_path=ev_by_skel_lbl,
                position_independent=position_independent,
                blind=blind_mode,
                blind_path_order=display_files if blind_mode else None,
                call_edges=pkt_call_edges,
                branch_guards=pkt_branch_guards,
            ).rstrip("\n")
            # Graceful post-reverb/post-phaser budget fit so call_edges/halo never trigger tail-chopping an entire file!
            if estimate_tokens(skel_body) > skel_body_budget and use_gap_collapse and arguments.get("collapse_gaps") is None:
                # Implicit gap markers can exceed a tight budget and cause demotion to spiral to 0 events
                # (dropping an entry adds another gap marker); drop implicit gap markers first when cheaper.
                skel_no_gap = render_skeleton(
                    comp,
                    skel_sources,
                    collapse_gaps=False,
                    all_events_by_path=ev_by_skel_lbl,
                    position_independent=position_independent,
                    blind=blind_mode,
                    blind_path_order=display_files if blind_mode else None,
                    call_edges=pkt_call_edges,
                    branch_guards=pkt_branch_guards,
                ).rstrip("\n")
                if estimate_tokens(skel_no_gap) < estimate_tokens(skel_body):
                    use_gap_collapse = False
                    skel_body = skel_no_gap
            if estimate_tokens(skel_body) > skel_body_budget:
                comp, post_omitted, post_trunc = _demote_compressed_to_budget(
                    comp,
                    skel_sources,
                    skel_body_budget,
                    task=task,
                    preserve_per_file=True,
                    blind=blind_mode,
                    blind_path_order=display_files if blind_mode else None,
                    call_edges=pkt_call_edges,
                    branch_guards=pkt_branch_guards,
                    collapse_gaps=use_gap_collapse,
                    all_events_by_path=ev_by_skel_lbl,
                    position_independent=position_independent,
                    amortize_paths=amort_pkt,
                )
                if post_omitted:
                    omitted_ids = [*omitted_ids, *post_omitted]
                truncated = truncated or post_trunc
                has_visible_sig = any(ce.mode in ("full", "stub") for ce in comp.events)
                use_gap_collapse = (
                    bool(arguments["collapse_gaps"])
                    if "collapse_gaps" in arguments
                    else (use_gap_collapse and (truncated or preset_name in ("M", "L")) and has_visible_sig)
                )
                skel_body = render_skeleton(
                    comp,
                    skel_sources,
                    collapse_gaps=use_gap_collapse,
                    all_events_by_path=ev_by_skel_lbl,
                    position_independent=position_independent,
                    blind=blind_mode,
                    blind_path_order=display_files if blind_mode else None,
                    call_edges=pkt_call_edges,
                    branch_guards=pkt_branch_guards,
                ).rstrip("\n")

            unparsed_tok = sum(
                per_file_raw_tok[lbl]
                for lbl in skeleton_files
                if not events_by_canonical[lbl]
            )
            parsed_ev_labels = [event_labels[lbl] for lbl in skeleton_files if events_by_canonical[lbl]]
            body = f"{skel_body}\n\n{pt_text}" if pt_text else skel_body
            included_ids = [ce.event.event_id for ce in comp.events]
        elif pt_text:
            body = pt_text
            included_ids = [ev.event_id for ev in all_events]
            token_ledger = compute_token_ledger(
                raw_total,
                full_tokens=raw_total,
                stub_tokens=0,
                addr_tokens=0,
                unparsed_tokens=0,
            )
        else:
            body = "(No supported skeleton entries found in the provided files.)"
            # Honest all-unparsed FrameStats & SQL-Ledger: NEVER claim fake 386x on unparsed files!
            empty_comp = CompressedSkeleton(
                events=(),
                raw_total_tokens=raw_total,
                compressed_total_tokens=0,
                compression_ratio=0.0,
                per_band_raw={},
                per_band_compressed={},
                sidechain_active=False,
            )
            frame_stats = compute_frame_stats(
                empty_comp,
                skel_sources,
                gated_count=0,
                unparsed_raw_tokens=raw_total,
                parsed_paths=[],
                anchor_ids=effective_keys,
            )
            token_ledger = compute_token_ledger(
                raw_total,
                full_tokens=0,
                stub_tokens=0,
                addr_tokens=0,
                unparsed_tokens=raw_total,
            )

        all_unparsed = bool(raw_total > 0 and not skel_events and not pt_text)
        # Settle exact packet token count in the explicit truncation/ratio footer and enforce hard UTF-8 budget
        omitted_count = len(omitted_ids)

        def _settle_packet(curr_body: str, is_trunc: bool, omit_n: int | None = None) -> tuple[str, int]:
            om_n = omitted_count if omit_n is None else omit_n
            pkt_s, pt_fin, _, _ = _settle_packet_footer(
                f"{header}\n{curr_body}",
                raw_total=raw_total,
                budget_tokens=budget_tokens,
                is_trunc=is_trunc,
                omitted_count=om_n,
                all_unparsed=all_unparsed,
            )
            return pkt_s, pt_fin

        pre_clip_bytes = len(body.encode("utf-8"))
        was_hard_clipped = False
        orig_comp_pre_clip: CompressedSkeleton | None = comp if skel_events else None
        kept_tagged_final: list[_TaggedLine] = []
        orig_hdr_by_eid: dict[str, str] = {}
        surv_hdr_by_eid: dict[str, tuple[str, bool]] = {}
        surv_body_by_eid: dict[str, dict[int, list[tuple[str, bool]]]] = {}
        packet, pkt_tokens = _settle_packet(body, truncated)
        pre_clip_pkt_tokens = pkt_tokens
        if pkt_tokens > budget_tokens:
            max_pkt_bytes = budget_tokens * 4 + (2 if (budget_tokens % 2 == 0) else 1)
            empty_pkt, empty_tok = _settle_packet("", True)
            orig_omitted_pre_clip = list(omitted_ids)
            tagged_body: list[_TaggedLine] = []
            if skel_events and orig_comp_pre_clip is not None:
                tagged_body = _build_tagged_skeleton_lines(
                    orig_comp_pre_clip,
                    skel_sources,
                    skel_body,
                    collapse_gaps=use_gap_collapse,
                    all_events_by_path=ev_by_skel_lbl,
                    position_independent=position_independent,
                    blind=blind_mode,
                    blind_path_order=display_files if blind_mode else None,
                    call_edges=pkt_call_edges,
                    branch_guards=pkt_branch_guards,
                )
                orig_hdr_by_eid = {owner: txt for txt, kind, owner, _, _ in tagged_body if kind == "event_hdr"}
                if pt_text:
                    tagged_body.append(("", "sep", "", 0, False))
                    tagged_body.extend(_build_tagged_passthrough_lines(passthrough_files, passthrough_blocks, event_labels))
            elif pt_text:
                tagged_body = _build_tagged_passthrough_lines(passthrough_files, passthrough_blocks, event_labels)
            else:
                tagged_body = [(ln, "unparsed", "", 0, False) for ln in split_source_lines(body)]

            def _post_clip_min_budget(floor_b: int) -> int | None:
                return _search_min_pkt_budget(
                    floor_b,
                    min(MAX_BUDGET_TOKENS, max(floor_b, budget_tokens * 2)),
                )

            if empty_tok > budget_tokens:
                min_hdr_need = _post_clip_min_budget(max(budget_tokens + 1, empty_tok))
                return _pkt_budget_refusal(
                    "packet header and footer", min_hdr_need, "Increase budget_tokens or shorten task/paths."
                )
            shell_bytes = len(empty_pkt.encode("utf-8"))
            avail_bytes = max(0, max_pkt_bytes - shell_bytes)
            clip_marker = "\n... [clipped to budget]"

            while True:
                body, kept_tagged_final = _clip_tagged_lines(tagged_body, avail_bytes, clip_marker)
                truncated = True
                was_hard_clipped = True
                if skel_events and orig_comp_pre_clip is not None:
                    surviving, surv_text_by_id, surv_hdr_by_eid, surv_body_by_eid = _surviving_events_from_tagged(
                        orig_comp_pre_clip.events, kept_tagged_final
                    )
                    surv_ids = {ce.event.event_id for ce in surviving}
                    clipped_out = [
                        ce.event.event_id for ce in orig_comp_pre_clip.events if ce.event.event_id not in surv_ids
                    ]
                    omitted_seen = set(orig_omitted_pre_clip)
                    omitted_ids = [
                        *orig_omitted_pre_clip,
                        *(eid for eid in clipped_out if eid not in omitted_seen),
                    ]
                    omitted_count = len(omitted_ids)
                    surviving_capped = [
                        CompressedEvent(
                            ce.event,
                            ce.mode,
                            min(ce.tokens_used, estimate_tokens(surv_text_by_id[ce.event.event_id])),
                            ce.reason,
                        )
                        for ce in surviving
                    ]
                    comp = _rebuild_compressed(orig_comp_pre_clip, surviving_capped, amortize_paths=amort_pkt)
                    included_ids = [ce.event.event_id for ce in comp.events]
                elif pt_text:
                    kept_pt_body = [t for t in kept_tagged_final if t[1] == "passthrough_body"]
                    surv_pt_lns: dict[str, set[int]] = {}
                    for _, _, own_p, oln_p, _ in kept_pt_body:
                        if oln_p > 0:
                            surv_pt_lns.setdefault(own_p, set()).add(oln_p)
                    included_ids = [
                        ev.event_id for ev in all_events if ev.start_line in surv_pt_lns.get(ev.path, ())
                    ]
                    inc_pt_set = set(included_ids)
                    omitted_ids = [ev.event_id for ev in all_events if ev.event_id not in inc_pt_set]
                    omitted_count = len(omitted_ids)
                packet, pkt_tokens = _settle_packet(body, True, omitted_count)
                if pkt_tokens <= budget_tokens:
                    break
                if avail_bytes <= 0:
                    min_av_need = _post_clip_min_budget(max(budget_tokens + 1, pkt_tokens))
                    return _pkt_budget_refusal(
                        "packet header and footer", min_av_need, "Increase budget_tokens or shorten task/paths."
                    )
                avail_bytes = max(0, avail_bytes - 4)
            # Refuse unparsed/empty placeholder if clipping chopped the placeholder itself (e.g. "(No")
            if not skel_events and not pt_text:
                min_unp_need = _post_clip_min_budget(budget_tokens + 1)
                return _pkt_budget_refusal(
                    "unparsed file summary", min_unp_need, "Increase budget_tokens or shorten task/paths."
                )
            # Refuse pure raw passthrough if clipping left zero non-whitespace source lines (only framing/blank lines)
            if not skel_events and pt_text:
                kept_pt_body = [t for t in kept_tagged_final if t[1] == "passthrough_body"]
                if not any(t[0].strip() for t in kept_pt_body):
                    min_pt_need = _post_clip_min_budget(budget_tokens + 1)
                    return _pkt_budget_refusal(
                        "raw passthrough source lines", min_pt_need, "Increase budget_tokens or shorten task/paths."
                    )
                surv_pt_tok = min(raw_total, estimate_tokens("\n".join(t[0] for t in kept_pt_body)))
                hdr_pt_tok = sum(estimate_tokens(t[0]) for t in kept_tagged_final if t[1] == "passthrough_hdr")
                token_ledger = compute_token_ledger(
                    raw_total,
                    full_tokens=surv_pt_tok,
                    stub_tokens=0,
                    addr_tokens=0,
                    unparsed_tokens=0,
                    header_tokens=hdr_pt_tok,
                )
            if thermo_meta is not None and pre_clip_bytes > 0:
                kept_b = len(body.encode("utf-8"))
                clip_frac = min(1.0, max(0.0, kept_b / pre_clip_bytes))
                adj_ret = round(thermo_meta["retained_bits_pct"] * clip_frac, 2)
                thermo_meta = {
                    "retained_bits_pct": adj_ret,
                    "erasure_ratio": round(max(0.0, min(1.0, 1.0 - adj_ret / 100.0)), 4),
                    "mean_entropy_bits": thermo_meta["mean_entropy_bits"],
                }

        # Refuse skeleton packet if demotion or clipping dropped every event and left zero non-whitespace source lines
        if skel_events and not comp.events:
            pt_has_surviving_body = (
                any(t[1] == "passthrough_body" and t[0].strip() for t in kept_tagged_final)
                if was_hard_clipped
                else any(sources_by_canonical[lbl].strip() for lbl in passthrough_files)
            )
            if not pt_has_surviving_body:
                min_skel_need = _search_min_pkt_budget(
                    budget_tokens + 1,
                    min(MAX_BUDGET_TOKENS, max(budget_tokens + 1, budget_tokens * 2)),
                )
                return _pkt_budget_refusal(
                    "any skeleton event", min_skel_need, "Increase budget_tokens or shorten task/paths."
                )

        if skel_events:
            # Exact header & gap token accounting from structured provenance (zero text re-parsing!)
            extra_gap_hdr_tok = 0
            if amort_pkt:
                base_hdr_tok = sum(header_tokens_by_band(comp.events, amortize_paths=True).values())
                if was_hard_clipped:
                    surv_hdr_gap_tok = sum(
                        estimate_tokens(txt)
                        for txt, kind, _, _, _ in kept_tagged_final
                        if kind in ("file_hdr", "gap_marker")
                    )
                    extra_gap_hdr_tok = max(0, surv_hdr_gap_tok - base_hdr_tok)
                elif use_gap_collapse and ev_by_skel_lbl:
                    live_paths_fin = {ce.event.path for ce in comp.events}
                    for gp, g_runs in collapse_elided_gap_runs(comp.events, ev_by_skel_lbl).items():
                        if gp not in live_paths_fin:
                            extra_gap_hdr_tok += _file_header_tokens(gp)
                        for g_run in g_runs:
                            extra_gap_hdr_tok += estimate_tokens(_gap_marker(g_run))

            # Audacity `FrameStats` (excludes unparsed 0-event files; reflects post-clip state & gap/orphan headers!)
            frame_stats = compute_frame_stats(
                comp,
                skel_sources,
                gated_count=len(gated_ids),
                unparsed_raw_tokens=unparsed_tok,
                parsed_paths=parsed_ev_labels,
                anchor_ids=effective_keys,
                amortize_paths=amort_pkt,
                extra_header_tokens=extra_gap_hdr_tok,
            )

            # SQL-Ledger zero-sum token ledger (every raw token accounted for: sum == 0)
            if was_hard_clipped and passthrough_files:
                pt_surv_by_lbl: dict[str, list[str]] = {}
                for txt_p, kind_p, own_p, _, _ in kept_tagged_final:
                    if kind_p == "passthrough_body":
                        pt_surv_by_lbl.setdefault(own_p, []).append(txt_p)
                pt_full_tok = sum(
                    min(per_file_raw_tok[lbl], estimate_tokens("\n".join(pt_surv_by_lbl[event_labels[lbl]])))
                    if event_labels[lbl] in pt_surv_by_lbl
                    else 0
                    for lbl in passthrough_files
                )
            else:
                pt_full_tok = sum(per_file_raw_tok[lbl] for lbl in passthrough_files)
            full_tok_sum = sum(ce.tokens_used for ce in comp.events if ce.mode == "full") + pt_full_tok
            stub_tok_sum = sum(ce.tokens_used for ce in comp.events if ce.mode == "stub")
            addr_tok_sum = sum(ce.tokens_used for ce in comp.events if ce.mode == "addr")
            hdr_tok_sum = sum(header_tokens_by_band(comp.events, amortize_paths=amort_pkt).values()) + extra_gap_hdr_tok
            token_ledger = compute_token_ledger(
                raw_total,
                full_tokens=full_tok_sum,
                stub_tokens=stub_tok_sum,
                addr_tokens=addr_tok_sum,
                unparsed_tokens=unparsed_tok,
                header_tokens=hdr_tok_sum,
            )

            # Recompute stop-brake survival honestly from exact line & segment provenance (immune to blind alpha-renaming & multiline comments!)
            if "stop_brake_info" in locals() and stop_brake_info is not None:
                from prism.bio_primitives import (
                    _CODE_BRAKE_RX,
                    _clean_stub_signature,
                    _match_stub_header_brakes,
                    extract_stop_brakes,
                )

                _sb_lines_c = {p: split_source_lines(src) for p, src in skel_sources.items()}
                _sb_comp_map = {ce.event.event_id: ce for ce in comp.events}
                _sb_raw = 0
                _sb_surv = 0
                _sb_dropped: list[dict[str, Any]] = []

                def _has_live_code_brake(code_s: str) -> bool:
                    st_c = code_s.strip()
                    return bool(st_c and _CODE_BRAKE_RX.search(st_c))

                def _blind_brake_survives(
                    raw_b: Mapping[str, Any],
                    seg_sub_map: Sequence[Mapping[int, Sequence[tuple[int, str]]]],
                    frags_by_ln: Mapping[int, Sequence[tuple[str, bool]]],
                    mid_lex_rem: dict[tuple[int, int], int],
                ) -> bool:
                    ln_no = int(raw_b.get("line", 0))
                    seg_idx = int(raw_b.get("seg", 0))
                    frags = frags_by_ln.get(ln_no)
                    if not frags or ln_no <= 0 or ln_no > len(seg_sub_map):
                        return False
                    entries = seg_sub_map[ln_no - 1].get(seg_idx)
                    if not entries:
                        return False
                    seg_kept_all = " ".join(sc for _, sc in entries)
                    if not _has_live_code_brake(seg_kept_all):
                        return False
                    surv_txts: list[str] = []
                    surv_clean_subs: list[str] = []
                    for r_i, sub_code in entries:
                        if r_i >= len(frags):
                            continue
                        f_txt, f_mid = frags[r_i]
                        if not f_txt.strip():
                            continue
                        if not f_mid:
                            surv_txts.append(f_txt)
                            if bool(f_txt.strip(" \t\r\n\"'(),;\\")):
                                surv_clean_subs.append(sub_code)
                                if _has_live_code_brake(sub_code):
                                    return True
                            if extract_stop_brakes(f_txt, mode="code", dedup=False):
                                return True
                        else:
                            k_mid = (ln_no, r_i)
                            if k_mid not in mid_lex_rem:
                                mid_lex_rem[k_mid] = len(extract_stop_brakes(f_txt, mode="code", dedup=False))
                            if mid_lex_rem[k_mid] > 0:
                                mid_lex_rem[k_mid] -= 1
                                return True
                    if len(surv_clean_subs) > 1 and _has_live_code_brake(" ".join(surv_clean_subs)):
                        return True
                    if surv_txts and re.match(r"^if\b", str(raw_b.get("norm", "")), re.IGNORECASE):
                        return bool(
                            re.search(
                                r"\bif\b.+\b(?:return|raise|throw|continue|break)\b",
                                " ".join(surv_txts),
                                re.IGNORECASE,
                            )
                        )
                    return False

                for _ev in skel_events:
                    if _ev.kind not in ("func", "async_func", "method", "class", "block"):
                        continue
                    _slines = _sb_lines_c.get(_ev.path, ())
                    if not _slines:
                        continue
                    _raw_ev_lns = _slines[max(0, _ev.start_line - 1) : min(len(_slines), _ev.end_line)]
                    _ebody = "\n".join(_raw_ev_lns)
                    _brakes = extract_stop_brakes(_ebody, mode="code", dedup=False)
                    if not _brakes:
                        continue
                    _sb_raw += len(_brakes)
                    _ce = _sb_comp_map.get(_ev.event_id)
                    if _ce is not None and _ce.mode == "full":
                        if not was_hard_clipped:
                            if blind_mode:
                                from prism.blind_prime import _symbol_leaf_name, alpha_normalize_source

                                _leaf_b = _symbol_leaf_name(_ev.event_id)
                                _norm_b = alpha_normalize_source(_ebody, path=_ev.path, defined_names=(_leaf_b,))
                                _bl_lns = split_source_lines(_norm_b.blind_source) if _norm_b.blind_source else ()
                                _bl_map = _map_blind_lines_to_raw(
                                    _raw_ev_lns,
                                    _bl_lns,
                                    path=_ev.path,
                                    leaf=_leaf_b,
                                    fn_idx=0,
                                    full_source=skel_sources.get(_ev.path),
                                    start_line=_ev.start_line,
                                )
                                _bl_by_ln: dict[int, list[tuple[str, bool]]] = {}
                                for bln, oln in zip(_bl_lns, _bl_map):
                                    if oln > 0:
                                        _bl_by_ln.setdefault(oln, []).append((bln, False))
                                _seg_map_b = _blind_line_seg_sub_map(
                                    _raw_ev_lns, _ev.path, full_source=skel_sources.get(_ev.path), start_line=_ev.start_line
                                )
                                _mid_rem_b: dict[tuple[int, int], int] = {}
                                for _b in _brakes:
                                    if _blind_brake_survives(_b, _seg_map_b, _bl_by_ln, _mid_rem_b):
                                        _sb_surv += 1
                                    else:
                                        _sb_dropped.append(
                                            {
                                                "event_id": _ev.event_id,
                                                "line": _ev.start_line + _b["line"] - 1,
                                                "text": _b["text"][:100],
                                            }
                                        )
                            else:
                                _sb_surv += len(_brakes)
                        else:
                            _ev_surv_body = surv_body_by_eid.get(_ev.event_id, {})
                            if blind_mode:
                                _seg_map_c = _blind_line_seg_sub_map(
                                    _raw_ev_lns, _ev.path, full_source=skel_sources.get(_ev.path), start_line=_ev.start_line
                                )
                                _mid_rem_c: dict[tuple[int, int], int] = {}
                                for _b in _brakes:
                                    if _blind_brake_survives(_b, _seg_map_c, _ev_surv_body, _mid_rem_c):
                                        _sb_surv += 1
                                    else:
                                        _sb_dropped.append(
                                            {
                                                "event_id": _ev.event_id,
                                                "line": _ev.start_line + _b["line"] - 1,
                                                "text": _b["text"][:100],
                                            }
                                        )
                            else:
                                _mid_norms_cache: dict[int, Counter[str]] = {}
                                for _b in _brakes:
                                    _b_ln = int(_b["line"])
                                    _frags_nb = _ev_surv_body.get(_b_ln)
                                    if _frags_nb:
                                        _nb_txt = " ".join(t for t, _ in _frags_nb)
                                        _nb_mid = any(mc for _, mc in _frags_nb)
                                        if _nb_txt.strip() and not _nb_mid:
                                            _sb_surv += 1
                                            continue
                                        if _nb_txt.strip() and _nb_mid:
                                            _c_nb = _mid_norms_cache.get(_b_ln)
                                            if _c_nb is None:
                                                _c_nb = Counter(
                                                    sb["norm"].lower()
                                                    for sb in extract_stop_brakes(_nb_txt, mode="code", dedup=False)
                                                )
                                                _mid_norms_cache[_b_ln] = _c_nb
                                            _nk_nb = _b["norm"].lower()
                                            if _c_nb[_nk_nb] > 0:
                                                _c_nb[_nk_nb] -= 1
                                                _sb_surv += 1
                                                continue
                                    _sb_dropped.append(
                                        {
                                            "event_id": _ev.event_id,
                                            "line": _ev.start_line + _b["line"] - 1,
                                            "text": _b["text"][:100],
                                        }
                                    )
                    elif _ce is not None and _ce.mode == "stub":
                        _hdr_info = surv_hdr_by_eid.get(_ev.event_id) if was_hard_clipped else ("", False)

                        def _trim_mid_word_clip(sig_s: str, kept_h: str, orig_h: str) -> str:
                            if (
                                sig_s
                                and kept_h
                                and len(kept_h) < len(orig_h)
                                and (kept_h[-1].isalnum() or kept_h[-1] == "_")
                                and (orig_h[len(kept_h)].isalnum() or orig_h[len(kept_h)] == "_")
                            ):
                                return re.sub(r"\w+$", "", sig_s)
                            return sig_s

                        if blind_mode:
                            if was_hard_clipped and _hdr_info is None:
                                _blind_sig = ""
                            elif was_hard_clipped:
                                _, _sep_s, _blind_sig = _hdr_info[0].partition(": ")
                                if not _sep_s:
                                    _blind_sig = ""
                                elif _hdr_info[1]:
                                    _blind_sig = _trim_mid_word_clip(
                                        _blind_sig, _hdr_info[0], orig_hdr_by_eid.get(_ev.event_id, "")
                                    )
                            elif _ev.signature:
                                from prism.blind_prime import _symbol_leaf_name, alpha_normalize_signature

                                _blind_sig = alpha_normalize_signature(
                                    _ev.signature, path=_ev.path, symbol_name=_symbol_leaf_name(_ev.event_id)
                                )
                            else:
                                _blind_sig = ""
                            _stub_unclipped = (not was_hard_clipped) or (_hdr_info is not None and not _hdr_info[1])
                            _blind_sig_clean = (
                                _clean_stub_signature(_ev, _blind_sig) if (_blind_sig and _stub_unclipped) else _blind_sig
                            )
                            if _stub_unclipped and _ev.signature and bool(_blind_sig_clean.strip(" \t\r\n\"'(),;\\")):
                                _raw_sig_c = _clean_stub_signature(_ev, _ev.signature)
                                _stub_sig_for_match = _strip_blind_comments_and_docstrings([_raw_sig_c], _ev.path)[0]
                                _sig_alpha_renamed = False
                            else:
                                _stub_sig_for_match = _blind_sig_clean
                                _sig_alpha_renamed = True
                            _stub_hits = _match_stub_header_brakes(
                                _ev,
                                _brakes,
                                _raw_ev_lns,
                                _stub_sig_for_match,
                                is_blind=True,
                                sig_is_alpha_renamed=_sig_alpha_renamed,
                                strip_blind_fn=lambda lns, p: _strip_blind_comments_and_docstrings(
                                    lns, p, full_source=skel_sources.get(p), start_line=_ev.start_line
                                ),
                            )
                        else:
                            if was_hard_clipped and _hdr_info is None:
                                _stub_sig_for_match = ""
                            elif not was_hard_clipped or not _hdr_info[1]:
                                _stub_sig_for_match = _clean_stub_signature(_ev, _ev.signature) if _ev.signature else ""
                            else:
                                _kept_h = _hdr_info[0]
                                _orig_h = orig_hdr_by_eid.get(_ev.event_id, "")
                                if _ev.signature:
                                    _sp = _orig_h.rfind(_ev.signature)
                                    _stub_sig_for_match = _kept_h[_sp:] if (_sp >= 0 and len(_kept_h) > _sp) else ""
                                else:
                                    _stub_sig_for_match = ""
                                _stub_sig_for_match = _trim_mid_word_clip(_stub_sig_for_match, _kept_h, _orig_h)
                            _stub_hits = _match_stub_header_brakes(
                                _ev, _brakes, _raw_ev_lns, _stub_sig_for_match, is_blind=False
                            )
                        for _b, _hit in zip(_brakes, _stub_hits):
                            if _hit:
                                _sb_surv += 1
                            else:
                                _sb_dropped.append(
                                    {
                                        "event_id": _ev.event_id,
                                        "line": _ev.start_line + _b["line"] - 1,
                                        "text": _b["text"][:100],
                                    }
                                )
                    else:
                        for _b in _brakes[:2]:
                            _sb_dropped.append(
                                {
                                    "event_id": _ev.event_id,
                                    "line": _ev.start_line + _b["line"] - 1,
                                    "text": _b["text"][:100],
                                }
                            )
                _live_pins = [
                    eid
                    for eid in stop_brake_info.get("pinned_events", [])
                    if eid in _sb_comp_map and _sb_comp_map[eid].mode == "full"
                ]
                stop_brake_info = {
                    "raw_brakes": _sb_raw,
                    "survived_brakes": _sb_surv,
                    "survival_pct": round(100.0 * _sb_surv / max(1, _sb_raw), 1) if _sb_raw else 100.0,
                    "pinned_events": _live_pins,
                    "added_tokens": stop_brake_info.get("added_tokens", 0),
                    "dropped_brake_snippets": _sb_dropped[:8],
                }

        ratio = 0.0 if all_unparsed else (round(raw_total / max(1, pkt_tokens), 2) if raw_total else 1.0)
        savings_pct = 0.0 if all_unparsed else (round(100.0 * (1.0 - pkt_tokens / max(1, raw_total)), 1) if raw_total else 0.0)
        mode = "unparsed" if all_unparsed else ("raw_passthrough" if (passthrough_files and not skeleton_files) else ("mixed" if passthrough_files else "skeleton"))
        result: dict[str, Any] = {
            "ok": True,
            "mode": mode,
            "preset": preset_name,
            "task": task,
            "files": files,
            **resolved_meta_pkt,
            "raw_passthrough_files": passthrough_files,
            "raw_tokens": raw_total,
            "packet_tokens": pkt_tokens,
            "budget_tokens": budget_tokens,
            "compression_ratio": ratio,
            "savings_pct": savings_pct,
            "shared_bus_active": shared_bus_active,
            "truncated": truncated,
            "included_events": len(included_ids),
            "omitted_events": omitted_count,
            "omitted_event_ids": omitted_ids[:50],
            "packet": packet,
        }
        if _allow_min_search and pending_node_ids is not None:
            p_nids, p_prefixes = pending_node_ids
            with self._lock:
                prev_sub = {
                    k: v
                    for k, v in self._last_node_ids.items()
                    if k.startswith(p_prefixes) or k in p_nids
                }
                node_delta_info = diff_node_states(prev_sub, p_nids).to_dict() if prev_sub else None
                for k in list(prev_sub):
                    if k not in p_nids:
                        self._last_node_ids.pop(k, None)
                self._last_node_ids.update(p_nids)
        if compact_response:
            out_cmp: dict[str, Any] = {
                "ok": True,
                "mode": mode,
                **resolved_meta_pkt,
                "raw_tokens": raw_total,
                "packet_tokens": pkt_tokens,
                "budget_tokens": budget_tokens,
                "compression_ratio": ratio,
                "savings_pct": savings_pct,
                "truncated": truncated,
                "omitted_events": omitted_count,
                "packet": packet,
            }
            if blind_mode:
                out_cmp["blind"] = True
                out_cmp["blind_file_map"] = blind_file_map_pkt
            return out_cmp
        if blind_mode:
            result["blind"] = True
            result["blind_file_map"] = blind_file_map_pkt
            # Scrub real file paths and symbol names from all packet metadata in blind mode!
            _rev_blind = {real_p: alias for alias, real_p in (blind_file_map_pkt or {}).items()}
            _ev_by_id = {ev.event_id: ev for ev in skel_events}

            def _blind_eid(eid: str) -> str:
                ev_obj = _ev_by_id.get(eid)
                if ev_obj is not None:
                    alias = _rev_blind.get(ev_obj.path, "@F?")
                    return f"{alias}:L{ev_obj.start_line}-L{ev_obj.end_line}"
                if "::" in eid:
                    p_part, _ = eid.split("::", 1)
                    return f"{_rev_blind.get(p_part, '@F?')}:L?"
                return _rev_blind.get(eid, "@F?")

            result["files"] = [_rev_blind.get(p, "@F?") for p in result["files"]]
            result["omitted_event_ids"] = [_blind_eid(eid) for eid in result["omitted_event_ids"]]
            if synergy_summary_pkt is not None:
                synergy_summary_pkt = dict(synergy_summary_pkt)
                if "anchor" in synergy_summary_pkt:
                    synergy_summary_pkt["anchor"] = _rev_blind.get(str(synergy_summary_pkt["anchor"]), "@F?")
                for _skey in ("fused_primes", "ducked_orthogonal", "neutral"):
                    if isinstance(synergy_summary_pkt.get(_skey), list):
                        synergy_summary_pkt[_skey] = [
                            {**row, "file": _rev_blind.get(str(row["file"]), "@F?")} if isinstance(row, dict) and "file" in row else row
                            for row in synergy_summary_pkt[_skey]
                        ]
            if sk_info and isinstance(sk_info.get("per_file_gr_db"), dict):
                sk_info = dict(sk_info)
                sk_info["per_file_gr_db"] = {
                    _rev_blind.get(str(k), "@F?"): v for k, v in sk_info["per_file_gr_db"].items()
                }
            if final_rad_receipt:
                final_rad_receipt = [
                    {**row, "event_id": _blind_eid(str(row["event_id"]))}
                    for row in final_rad_receipt
                ]
            if aa_info:
                aa_info = dict(aa_info)
                if "oversampled_ids" in aa_info:
                    aa_info["oversampled_ids"] = [_blind_eid(str(x)) for x in aa_info["oversampled_ids"]]
                if "nyquist_hotspots" in aa_info:
                    aa_info["nyquist_hotspots"] = [
                        {**h, "event_id": _blind_eid(str(h["event_id"]))}
                        for h in aa_info["nyquist_hotspots"]
                    ]
                if "radiation_receipt" in aa_info:
                    aa_info["radiation_receipt"] = [
                        {**r, "event_id": _blind_eid(str(r["event_id"]))}
                        for r in aa_info["radiation_receipt"]
                    ]
            if imd_info and imd_info.get("non_harmonic_pairs"):
                imd_info = dict(imd_info)
                imd_info["non_harmonic_pairs"] = [
                    {**p, "a": _blind_eid(str(p["a"])), "b": _blind_eid(str(p["b"]))}
                    for p in imd_info["non_harmonic_pairs"]
                ]
            if gut_info is not None and isinstance(gut_info.get("closure_ids"), list):
                gut_info = dict(gut_info)
                gut_info["closure_ids"] = [_blind_eid(str(x)) for x in gut_info["closure_ids"]]
            if demand_info is not None and isinstance(demand_info.get("missing_anchors"), list):
                demand_info = dict(demand_info)
                demand_info["missing_anchors"] = [_blind_eid(str(x)) for x in demand_info["missing_anchors"]]
            if node_delta_info is not None:
                node_delta_info = dict(node_delta_info)
                for _nk in ("changed_ids", "added_ids", "removed_ids"):
                    if isinstance(node_delta_info.get(_nk), list):
                        node_delta_info[_nk] = [_blind_eid(str(x)) for x in node_delta_info[_nk]]
            if "stop_brake_info" in locals() and stop_brake_info is not None:
                stop_brake_info = dict(stop_brake_info)
                if isinstance(stop_brake_info.get("pinned_events"), list):
                    stop_brake_info["pinned_events"] = [
                        _blind_eid(str(x)) for x in stop_brake_info["pinned_events"]
                    ]
                if isinstance(stop_brake_info.get("dropped_brake_snippets"), list):
                    stop_brake_info["dropped_brake_snippets"] = [
                        {
                            "event_id": _blind_eid(str(row.get("event_id", ""))),
                            "line": row.get("line", 0),
                        }
                        for row in stop_brake_info["dropped_brake_snippets"]
                        if isinstance(row, dict)
                    ]
            if include_event_ids:
                included_ids = [_blind_eid(eid) for eid in included_ids]
            if fm_signals:
                _scrubbed_fm: list[str] = []
                for _fm_eid, _fm_sig in zip(fm_ids, fm_signals):
                    _ba = _blind_eid(_fm_eid)
                    if _fm_sig.startswith("err:"):
                        _scrubbed_fm.append(f"err:{_ba}")
                    elif _fm_sig.startswith("sym-leaf:"):
                        _scrubbed_fm.append(f"sym-leaf:{_ba}")
                    elif _fm_sig.startswith("sym:"):
                        _scrubbed_fm.append(f"sym:{_ba}")
                    elif _fm_sig.startswith("ident:"):
                        _scrubbed_fm.append(f"ident:{_ba}")
                    elif _fm_sig.startswith("fn:"):
                        _scrubbed_fm.append(f"fn:{_ba}")
                    elif "::" in _fm_sig:
                        _scrubbed_fm.append(f"frame:{_ba}")
                    else:
                        _scrubbed_fm.append(f"ref:{_ba}")
                fm_signals = _scrubbed_fm
        if frame_stats is not None:
            result["frame_stats"] = frame_stats
        if token_ledger is not None:
            result["token_ledger"] = token_ledger
        if cost_passthrough_info is not None:
            result["cost_passthrough"] = cost_passthrough_info
        if position_independent:
            result["position_independent"] = True
        if lambdaphone_meta is not None:
            result["lambdaphone"] = lambdaphone_meta
        if demand_info is not None:
            result["demand"] = demand_info
        if gut_info is not None:
            result["gut_feeling"] = gut_info
        if final_rad_receipt:
            result["radiation_receipt"] = final_rad_receipt
        if node_delta_info is not None:
            result["node_delta"] = node_delta_info
        if "stop_brake_info" in locals() and stop_brake_info is not None and stop_brake_info.get("raw_brakes", 0) > 0:
            result["stop_brake_gate"] = stop_brake_info
        if len(omitted_ids) > 50:
            result["omitted_event_ids_truncated"] = True
        if synergy_summary_pkt is not None:
            result["synergy"] = synergy_summary_pkt
        if (
            fm_signals
            or halo_counts["hop1"]
            or halo_counts["hop2"]
            or deess_info["deessed_events"]
            or deess_info["gated_events"]
            or unmask_info["notched_events"]
            or aa_info["oversampled"]
            or aa_info.get("radiation_receipt")
            or imd_info["non_harmonic_pairs"]
            or sk_info["active"]
            or gd_meta is not None
            or (thermo_meta is not None and thermo_meta["erasure_ratio"] > 0.0)
            or isomers_meta is not None
            or (
                kinetics_meta is not None
                and (not kinetics_meta["bibo_stable"] or kinetics_meta["top_catalyst_betweenness"] > 0.0)
            )
            or stoich_meta is not None
            or psycho_meta is not None
        ):
            fx_meta: dict[str, Any] = {
                "fm_signals": fm_signals,
                "reverb_halo": halo_counts,
                "phaser_ordered": True,
            }
            if deess_info["deessed_events"] or deess_info["gated_events"]:
                fx_meta["deesser_gate"] = deess_info
            if unmask_info["notched_events"]:
                fx_meta["unmask"] = unmask_info
            if aa_info["oversampled"] or aa_info["nyquist_hotspots"] or aa_info.get("radiation_receipt"):
                fx_meta["anti_alias"] = aa_info
            if imd_info["non_harmonic_pairs"]:
                fx_meta["imd_crosstalk"] = imd_info
            if sk_info["active"]:
                fx_meta["soft_knee"] = sk_info
            if gd_meta is not None:
                fx_meta["group_delay"] = gd_meta
            if thermo_meta is not None:
                fx_meta["thermo"] = thermo_meta
            if isomers_meta is not None:
                fx_meta["isomers"] = isomers_meta
            if kinetics_meta is not None:
                fx_meta["kinetics"] = kinetics_meta
            if stoich_meta is not None:
                fx_meta["stoich"] = stoich_meta
            if psycho_meta is not None:
                fx_meta["psycho"] = psycho_meta
            result["fx"] = fx_meta
        if include_event_ids:
            result["event_ids"] = included_ids
        if mode != "raw_passthrough":
            safeguard = _jsx_or_low_ratio_note(
                [event_labels[lbl] for lbl in skeleton_files],
                ratio,
                blind_aliases=_rev_blind if blind_mode else None,
            )
            if safeguard:
                result["note"] = safeguard
        if _allow_min_search:
            self._packet_cache.put(pkt_cache_key, budget_tokens, pkt_tokens, dict(result))
        return result

    # -----------------------------------------------------------------------
    # Tool 6: prism_log (Bash / Test-Runner / Compiler / Diff Compressor)
    # -----------------------------------------------------------------------

    def tool_prism_log(self, arguments: dict[str, Any]) -> dict[str, Any]:
        arguments = _strip_none_args(arguments)
        raw_text = arguments.get("text")
        raw_path = _coerce_single_path_arg(arguments)
        if raw_text is not None and raw_path is not None:
            raise ValueError("Provide either 'text' or 'path', not both.")
        if raw_text is None and raw_path is None:
            raise ValueError("Provide either 'text' (raw stdout/stderr) or 'path' (log file in roots).")

        kind = arguments.get("kind", "auto")
        if not isinstance(kind, str) or kind not in ("auto", "pytest", "compiler", "diff", "bash"):
            raise ValueError("'kind' must be one of: auto, pytest, compiler, diff, bash.")

        max_tokens = arguments.get("max_tokens", 1200)
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 64 or max_tokens > MAX_BUDGET_TOKENS:
            raise ValueError(f"'max_tokens' must be an integer between 64 and {MAX_BUDGET_TOKENS}.")

        source_label: str | None = None
        if raw_path is not None:
            label, _, text, _, _ = self._read_safe_file_meta(raw_path)
            source_label = label
        else:
            if not isinstance(raw_text, str):
                raise ValueError("'text' must be a string.")
            if len(raw_text) > MAX_LOG_TEXT_CHARS:
                raise ValueError(f"'text' exceeds max length ({MAX_LOG_TEXT_CHARS:,} chars).")
            text = raw_text

        res = compress_log(text, kind=kind, max_tokens=max_tokens)
        if source_label is not None:
            res["path"] = source_label
        return res

    # -----------------------------------------------------------------------
    # Tool 7: prism_binary (Binary Prism X-Ray: WASM / ARM64 / x86-64)
    # -----------------------------------------------------------------------

    def tool_prism_binary(self, arguments: dict[str, Any]) -> dict[str, Any]:
        arguments = _strip_none_args(arguments)
        raw_path = _coerce_single_path_arg(arguments)
        k = arguments.get("k", 6)
        top_n = arguments.get("top_n", 5)

        if isinstance(k, bool) or not isinstance(k, int) or k < 2 or k > 24:
            raise ValueError("'k' must be an integer between 2 and 24.")
        if isinstance(top_n, bool) or not isinstance(top_n, int) or top_n < 1 or top_n > 20:
            raise ValueError("'top_n' must be an integer between 1 and 20.")

        label, real, _ = self._resolve_allowed_file_with_root(raw_path)
        suf = Path(real).suffix.lower()
        if suf not in _BINARY_XRAY_SUFFIXES:
            raise ValueError(
                f"Unsupported binary extension {suf!r}; allowed: {', '.join(sorted(_BINARY_XRAY_SUFFIXES))}."
            )
        try:
            st = os.stat(real)
        except OSError as exc:
            raise FileNotFoundError(f"Unable to read binary: {label}") from exc
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Path is not a regular file: {label}")
        if st.st_size > MAX_BINARY_BYTES:
            raise ValueError(f"Binary {label!r} exceeds size limit ({MAX_BINARY_BYTES:,} bytes).")

        res = analyze_binary(Path(real), k=k, top_n=top_n)
        res["path"] = label
        return res

    # -----------------------------------------------------------------------
    # Tool 8 (Opt-in): prism_ac (Read-Only Prism .ac Contract Toolchain)
    # -----------------------------------------------------------------------

    def _open_confined_dir_fd(self, raw_path: str, *, arg_name: str = "path") -> tuple[str, str, int | None]:
        """Resolve and pin a root-confined, symlink-free directory via `dir_fd` + `O_NOFOLLOW` (TOCTOU-proof)."""
        if not isinstance(raw_path, str) or not raw_path.strip() or "\x00" in raw_path:
            raise ValueError(f"'{arg_name}' must be a non-empty string without NUL bytes.")
        label, real, matched_root = self._resolve_allowed_file_with_root(raw_path)

        cleaned = _drive_path(raw_path.strip()).rstrip("/\\")
        expanded = os.path.expanduser(cleaned)
        if os.path.isabs(expanded):
            p_obj = Path(expanded)
            parts = list(p_obj.parts)
            matched_idx: int | None = None
            prefix = ""
            for idx, part in enumerate(parts):
                prefix = part if idx == 0 else os.path.join(prefix, part)
                if os.path.realpath(prefix) == matched_root:
                    matched_idx = idx
                    break
            if matched_idx is None:
                raise self._outside_roots_error()
            try:
                st_rm = os.lstat(prefix)
            except OSError as exc:
                raise FileNotFoundError(f"Unable to inspect directory: {label}") from exc
            if stat.S_ISLNK(st_rm.st_mode) or getattr(st_rm, "st_reparse_tag", 0) != 0:
                raise SecurityError(f"Access denied: {arg_name} must not traverse or target a symlink: {label}")
            rel_parts = [p for p in parts[matched_idx + 1 :] if p not in ("", ".")]
        else:
            norm_rel = cleaned.replace("\\", "/")
            if len(self.allowed_roots) > 1:
                alias = self._root_aliases[matched_root]
                if norm_rel.startswith(alias + "/"):
                    alt_rel = norm_rel[len(alias) + 1 :]
                    if os.path.lexists(os.path.join(matched_root, alt_rel)):
                        norm_rel = alt_rel
            rel_parts = [p for p in norm_rel.split("/") if p not in ("", ".")]

        # Block sensitive scan roots directly (including `.ssh`, `.aws`, `.secrets`, `.env`, `.claude/projects`)
        # even when `rel_parts` is empty (`path="."` against a sensitive `allowed_root`).
        for root_cand in (matched_root, real):
            if _matches_deny_list(root_cand) or _matches_deny_list(root_cand + "/_"):
                raise SecurityError(f"Access denied: {arg_name} targets a sensitive path: {label}")

        can_dirfd = (os.open in os.supports_dir_fd) and hasattr(os, "O_DIRECTORY")
        if can_dirfd:
            step_flags = (
                os.O_RDONLY
                | getattr(os, "O_DIRECTORY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_CLOEXEC", 0)
            )
            try:
                root_fd = os.open(matched_root, step_flags)
            except OSError as exc:
                if exc.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)):
                    raise SecurityError(
                        f"Access denied: {arg_name} must not traverse or target a symlink: {label}"
                    ) from exc
                raise FileNotFoundError(f"Unable to inspect directory: {label}") from exc
            fd_stack: list[int] = [root_fd]
            rel_stack: list[str] = []
            root_prefix_posix = Path(matched_root).as_posix().rstrip("/")
            try:
                for part in rel_parts:
                    if part == "..":
                        if len(fd_stack) <= 1:
                            raise self._outside_roots_error()
                        popped = fd_stack.pop()
                        os.close(popped)
                        if rel_stack:
                            rel_stack.pop()
                        continue
                    rel_sub = "/".join([*rel_stack, part])
                    full_probe = f"{root_prefix_posix}/{rel_sub}" if root_prefix_posix else rel_sub
                    if (
                        _matches_deny_list(part)
                        or _matches_deny_list(part + "/_")
                        or _matches_deny_list(rel_sub + "/_")
                        or _matches_deny_list(full_probe)
                        or _matches_deny_list(full_probe + "/_")
                    ):
                        raise SecurityError(f"Access denied: {arg_name} targets a sensitive path: {label}")
                    try:
                        next_fd = os.open(part, step_flags, dir_fd=fd_stack[-1])
                    except OSError as exc:
                        if exc.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)):
                            raise SecurityError(
                                f"Access denied: {arg_name} must not traverse or target a symlink: {label}"
                            ) from exc
                        if exc.errno == errno.ENOTDIR:
                            # On POSIX, O_DIRECTORY|O_NOFOLLOW on a symlink-to-file can raise ELOOP or ENOTDIR;
                            # check lstat(..., dir_fd=...) so symlinks always raise SecurityError cleanly.
                            try:
                                st_chk = os.lstat(part, dir_fd=fd_stack[-1])
                                if stat.S_ISLNK(st_chk.st_mode):
                                    raise SecurityError(
                                        f"Access denied: {arg_name} must not traverse or target a symlink: {label}"
                                    ) from exc
                            except OSError:
                                pass
                            raise ValueError(f"'{arg_name}' must be a directory: {label}") from exc
                        raise FileNotFoundError(f"Unable to inspect directory: {label}") from exc
                    # Push onto fd_stack BEFORE fstat so any OSError closes next_fd cleanly in finally!
                    fd_stack.append(next_fd)
                    st_n = os.fstat(next_fd)
                    if not stat.S_ISDIR(st_n.st_mode):
                        raise ValueError(f"'{arg_name}' must be a directory: {label}")
                    rel_stack.append(part)
                leaf_fd = fd_stack.pop()
            finally:
                for fd in fd_stack:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
            return label, real, leaf_fd

        # Platform fallback when `dir_fd` / `O_DIRECTORY` is unavailable (e.g., Windows):
        # independently lstat matched_root & every descendant, re-verifying realpath confinement and deny-lists!
        try:
            st_mr = os.lstat(matched_root)
        except OSError as exc:
            raise FileNotFoundError(f"Unable to inspect directory: {label}") from exc
        if stat.S_ISLNK(st_mr.st_mode) or getattr(st_mr, "st_reparse_tag", 0) != 0:
            raise SecurityError(f"Access denied: {arg_name} must not traverse or target a symlink: {label}")
        if not stat.S_ISDIR(st_mr.st_mode):
            raise ValueError(f"'{arg_name}' must be a directory: {label}")
        if os.path.realpath(matched_root) != matched_root:
            raise SecurityError(f"Access denied: {arg_name} must not traverse or target a symlink: {label}")

        cur = matched_root
        rel_stack_fb: list[str] = []
        root_prefix_fb = Path(matched_root).as_posix().rstrip("/")
        for part in rel_parts:
            if part == "..":
                cur = os.path.dirname(cur)
                if not _is_within_root(cur, matched_root):
                    raise self._outside_roots_error()
                if rel_stack_fb:
                    rel_stack_fb.pop()
                continue
            rel_sub = "/".join([*rel_stack_fb, part])
            full_probe = f"{root_prefix_fb}/{rel_sub}" if root_prefix_fb else rel_sub
            if (
                _matches_deny_list(part)
                or _matches_deny_list(part + "/_")
                or _matches_deny_list(rel_sub + "/_")
                or _matches_deny_list(full_probe)
                or _matches_deny_list(full_probe + "/_")
            ):
                raise SecurityError(f"Access denied: {arg_name} targets a sensitive path: {label}")
            cur = os.path.join(cur, part)
            try:
                st_c = os.lstat(cur)
            except OSError as exc:
                raise FileNotFoundError(f"Unable to inspect directory: {label}") from exc
            if stat.S_ISLNK(st_c.st_mode) or getattr(st_c, "st_reparse_tag", 0) != 0:
                raise SecurityError(f"Access denied: {arg_name} must not traverse or target a symlink: {label}")
            cur_real = os.path.realpath(cur)
            if not _is_within_root(cur_real, matched_root):
                raise self._outside_roots_error()
            if _matches_deny_list(cur_real) or _matches_deny_list(cur_real + "/_"):
                raise SecurityError(f"Access denied: {arg_name} targets a sensitive path: {label}")
            rel_stack_fb.append(part)

        try:
            st_leaf = os.lstat(cur)
        except OSError as exc:
            raise FileNotFoundError(f"Unable to inspect directory: {label}") from exc
        if stat.S_ISLNK(st_leaf.st_mode) or getattr(st_leaf, "st_reparse_tag", 0) != 0:
            raise SecurityError(f"Access denied: {arg_name} must not traverse or target a symlink: {label}")
        if not stat.S_ISDIR(st_leaf.st_mode):
            raise ValueError(f"'{arg_name}' must be a directory: {label}")
        leaf_real = os.path.realpath(cur)
        if not _is_within_root(leaf_real, matched_root):
            raise self._outside_roots_error()
        if _matches_deny_list(leaf_real) or _matches_deny_list(leaf_real + "/_"):
            raise SecurityError(f"Access denied: {arg_name} targets a sensitive path: {label}")
        return label, leaf_real, None

    def _resolve_confined_dir(self, raw_path: str, *, arg_name: str = "path") -> tuple[str, str]:
        """Resolve a root-confined, symlink-free directory path for read-only MCP use."""
        label, real, dir_fd = self._open_confined_dir_fd(raw_path, arg_name=arg_name)
        if dir_fd is not None:
            try:
                os.close(dir_fd)
            except OSError:
                pass
        return label, real

    def _resolve_confined_ac_ledger(self, raw_path: str) -> tuple[str, str]:
        """Resolve a root-confined, symlink-free regular ledger path for read-only MCP use."""
        if not isinstance(raw_path, str) or not raw_path.strip() or "\x00" in raw_path:
            raise ValueError("'ledger_path' must be a non-empty string without NUL bytes.")
        label, real, matched_root = self._resolve_allowed_file_with_root(raw_path)

        # Reject symlinks / Windows reparse points on EVERY path component from matched_root to leaf
        cleaned = _drive_path(raw_path.strip()).rstrip("/\\")
        expanded = os.path.expanduser(cleaned)
        rel_parts: list[str]
        if os.path.isabs(expanded):
            # Locate the prefix whose realpath equals matched_root (handles macOS /var -> /private/var
            # above matched_root while inspecting EVERY component at or below matched_root).
            p_obj = Path(expanded)
            parts = list(p_obj.parts)
            matched_idx: int | None = None
            prefix = ""
            for idx, part in enumerate(parts):
                prefix = part if idx == 0 else os.path.join(prefix, part)
                if os.path.realpath(prefix) == matched_root:
                    matched_idx = idx
                    break
            if matched_idx is None:
                raise self._outside_roots_error()
            try:
                st_root_match = os.lstat(prefix)
            except OSError as exc:
                raise FileNotFoundError(f"Unable to inspect ledger: {label}") from exc
            if stat.S_ISLNK(st_root_match.st_mode) or getattr(st_root_match, "st_reparse_tag", 0) != 0:
                raise ValueError(f"ledger path must not traverse or target a symlink: {label}")
            rel_parts = [p for p in parts[matched_idx + 1 :] if p not in ("", ".")]
        else:
            norm_rel = cleaned.replace("\\", "/")
            if len(self.allowed_roots) > 1:
                alias = self._root_aliases[matched_root]
                if norm_rel.startswith(alias + "/"):
                    alt_rel = norm_rel[len(alias) + 1 :]
                    if os.path.lexists(os.path.join(matched_root, alt_rel)):
                        norm_rel = alt_rel
            rel_parts = [p for p in norm_rel.split("/") if p not in ("", ".")]

        cur = matched_root
        for part in rel_parts:
            if part == "..":
                cur = os.path.dirname(cur)
                if not _is_within_root(cur, matched_root):
                    raise self._outside_roots_error()
                continue
            cur = os.path.join(cur, part)
            try:
                st_c = os.lstat(cur)
            except OSError as exc:
                raise FileNotFoundError(f"Unable to inspect ledger: {label}") from exc
            if stat.S_ISLNK(st_c.st_mode) or getattr(st_c, "st_reparse_tag", 0) != 0:
                raise ValueError(f"ledger path must not traverse or target a symlink: {label}")

        try:
            st = os.lstat(real)
        except OSError as exc:
            raise FileNotFoundError(f"Unable to inspect ledger: {label}") from exc
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) != 0:
            raise ValueError(f"ledger path must not traverse or target a symlink: {label}")
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"ledger path is not a regular file: {label}")
        return label, real

    def _collect_confined_ac_entries(
        self,
        raw_path: str,
        *,
        max_files: int = 256,
    ) -> tuple[str, list[tuple[str, str]], list[str], bool]:
        """Resolve a root-confined, symlink-free `.ac` file or directory into ``(label, [(rel, text)], unreadable, truncated)``."""
        from prism._safe_io import safe_read_regular_file
        from prism.ac.hindsight import _HARVEST_PACKAGE_DIRS, _HARVEST_SKIP_DIRS

        if not isinstance(raw_path, str) or not raw_path.strip() or "\x00" in raw_path:
            raise ValueError("'path' must be a non-empty string without NUL bytes.")
        label, real, matched_root = self._resolve_allowed_file_with_root(raw_path)

        # Reject symlinks / reparse points on EVERY path component from matched_root to target.
        cleaned = _drive_path(raw_path.strip()).rstrip("/\\")
        expanded = os.path.expanduser(cleaned)
        if os.path.isabs(expanded):
            p_obj = Path(expanded)
            parts = list(p_obj.parts)
            matched_idx: int | None = None
            prefix = ""
            for idx, part in enumerate(parts):
                prefix = part if idx == 0 else os.path.join(prefix, part)
                if os.path.realpath(prefix) == matched_root:
                    matched_idx = idx
                    break
            if matched_idx is None:
                raise self._outside_roots_error()
            try:
                st_rm = os.lstat(prefix)
            except OSError as exc:
                raise FileNotFoundError(f"Unable to inspect path: {label}") from exc
            if stat.S_ISLNK(st_rm.st_mode) or getattr(st_rm, "st_reparse_tag", 0) != 0:
                raise SecurityError(f"Access denied: path must not traverse or target a symlink: {label}")
            rel_parts = [p for p in parts[matched_idx + 1 :] if p not in ("", ".")]
        else:
            norm_rel = cleaned.replace("\\", "/")
            if len(self.allowed_roots) > 1:
                alias = self._root_aliases[matched_root]
                if norm_rel.startswith(alias + "/"):
                    alt_rel = norm_rel[len(alias) + 1 :]
                    if os.path.lexists(os.path.join(matched_root, alt_rel)):
                        norm_rel = alt_rel
            rel_parts = [p for p in norm_rel.split("/") if p not in ("", ".")]

        cur = matched_root
        for part in rel_parts:
            if part == "..":
                cur = os.path.dirname(cur)
                if not _is_within_root(cur, matched_root):
                    raise self._outside_roots_error()
                continue
            cur = os.path.join(cur, part)
            try:
                st_c = os.lstat(cur)
            except OSError as exc:
                raise FileNotFoundError(f"Unable to inspect path: {label}") from exc
            if stat.S_ISLNK(st_c.st_mode) or getattr(st_c, "st_reparse_tag", 0) != 0:
                raise SecurityError(f"Access denied: path must not traverse or target a symlink: {label}")

        try:
            st_leaf = os.lstat(real)
        except OSError as exc:
            raise FileNotFoundError(f"Unable to inspect path: {label}") from exc
        if stat.S_ISLNK(st_leaf.st_mode) or getattr(st_leaf, "st_reparse_tag", 0) != 0:
            raise SecurityError(f"Access denied: path must not traverse or target a symlink: {label}")

        if stat.S_ISREG(st_leaf.st_mode):
            flbl, _, text, byte_len, _ = self._read_safe_file_meta(raw_path)
            if byte_len > MAX_AC_INLINE_CHARS or len(text) > MAX_AC_INLINE_CHARS:
                raise ValueError(f"File {flbl!r} exceeds {MAX_AC_INLINE_CHARS:,}-byte AC limit.")
            norm = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
            return flbl, [(flbl, norm)], [], False

        if not stat.S_ISDIR(st_leaf.st_mode):
            raise ValueError(f"Path is not a regular file or directory: {label}")

        kept: list[tuple[str, str]] = []
        unreadable: list[str] = []
        truncated = False
        pending_dirs: list[str] = [real]
        visited_inodes: set[tuple[int, int]] = set()
        seen_file_inodes: set[tuple[int, int]] = set()
        dirs_visited = 0
        max_dirs = 4096

        while pending_dirs and dirs_visited < max_dirs:
            dpath = pending_dirs.pop(0)
            try:
                st_d = os.lstat(dpath)
            except OSError:
                continue
            if stat.S_ISLNK(st_d.st_mode) or getattr(st_d, "st_reparse_tag", 0) != 0 or not stat.S_ISDIR(st_d.st_mode):
                continue
            if st_d.st_ino:
                dino = (st_d.st_dev, st_d.st_ino)
                if dino in visited_inodes:
                    continue
                visited_inodes.add(dino)
            dirs_visited += 1
            try:
                with os.scandir(dpath) as it:
                    children = sorted(it, key=lambda e: e.name)
            except OSError:
                unreadable.append(self._canonical_label(dpath, matched_root))
                continue

            for entry in children:
                try:
                    if entry.is_symlink():
                        continue
                    st_e = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISLNK(st_e.st_mode) or getattr(st_e, "st_reparse_tag", 0) != 0:
                    continue
                epath = entry.path
                if _matches_deny_list(epath):
                    continue
                if stat.S_ISDIR(st_e.st_mode):
                    nm_low = entry.name.casefold()
                    if entry.name.startswith(".") or nm_low in _HARVEST_SKIP_DIRS or nm_low in _HARVEST_PACKAGE_DIRS:
                        continue
                    if os.path.lexists(os.path.join(epath, "pyvenv.cfg")) or os.path.lexists(os.path.join(epath, "conda-meta")):
                        continue
                    if len(pending_dirs) + dirs_visited < max_dirs:
                        pending_dirs.append(epath)
                    else:
                        truncated = True
                elif stat.S_ISREG(st_e.st_mode) and entry.name.lower().endswith(".ac"):
                    ereal = os.path.realpath(epath)
                    if not _is_within_root(ereal, matched_root) or _matches_deny_list(ereal):
                        continue
                    if len(kept) >= max_files:
                        truncated = True
                        continue
                    body, open_ino, err = safe_read_regular_file(
                        Path(epath),
                        max_bytes=MAX_AC_INLINE_CHARS,
                        follow_symlink=False,
                        strict_utf8=True,
                    )
                    clbl = self._canonical_label(ereal, matched_root)
                    if err is not None or body is None:
                        unreadable.append(clbl)
                        continue
                    if open_ino is not None and open_ino[1]:
                        if open_ino in seen_file_inodes:
                            continue
                        seen_file_inodes.add(open_ino)
                    kept.append((clbl, body.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")))

        kept.sort(key=lambda pair: pair[0])
        return label, kept, sorted(dict.fromkeys(unreadable)), truncated

    def tool_prism_ac(self, arguments: dict[str, Any]) -> dict[str, Any]:
        from dataclasses import asdict
        from prism.ac import (
            advise_ac,
            blueprint_from_python,
            blueprint_from_topology,
            compile_release,
            diagnose_ac,
            diff_releases,
            explain_term,
            format_advise_spotlight,
            format_doctor_report,
            format_doctor_spotlight,
            format_explain,
            format_map_report,
            formula,
            map_ac,
            output_invariants,
            parse,
            parse_domains,
            probe_empty_space,
            rule_compression,
            serial,
        )
        from prism.ac.blueprint import _TOPOLOGY_SPEC

        allowed_keys = frozenset({
            "op",
            "path",
            "source",
            "revised_path",
            "revised_source",
            "domain",
            "topology",
            "symbol",
            "axes",
            "strict",
            "emit_stubs",
            "limit",
            "max_tokens",
            "ledger_path",
            "bin",
            "expand",
            "term",
            "topic",
            "spotlight",
            "text",
            "question",
            "basis_answer",
            "ac_path",
            "ac_source",
            "task",
            "focus_ids",
            "max_chars",
            "scope",
            "membrane_repo",
            "include_boundary_probes",
            "modulated_bands",
        })
        if not isinstance(arguments, dict):
            raise ValueError("'arguments' must be a JSON object.")
        extra = sorted(set(arguments) - allowed_keys)
        if extra:
            raise ValueError(f"Unknown prism_ac argument(s): {', '.join(extra)}.")

        op = arguments.get("op")
        valid_ops = (
            "advise", "doctor", "audit", "probe", "diff", "init",
            "map", "explain", "stamp", "membrane", "modulate_prompt",
        )
        if not isinstance(op, str) or op not in valid_ops:
            raise ValueError(f"'op' must be one of: {', '.join(valid_ops)}.")

        op_allowed_keys: dict[str, frozenset[str]] = {
            "advise": frozenset({"op", "path", "source", "domain", "topology", "limit", "max_tokens", "ledger_path", "spotlight"}),
            "doctor": frozenset({"op", "path", "source", "domain", "strict", "emit_stubs", "limit", "spotlight"}),
            "audit": frozenset({"op", "path", "source", "domain", "limit"}),
            "probe": frozenset({"op", "path", "source", "domain", "limit"}),
            "diff": frozenset({"op", "path", "source", "revised_path", "revised_source", "domain", "limit"}),
            "init": frozenset({"op", "path", "source", "domain", "topology", "symbol", "axes", "ledger_path"}),
            "map": frozenset({"op", "path", "source", "bin", "expand", "spotlight", "limit", "max_tokens"}),
            "explain": frozenset({"op", "term", "topic"}),
            "stamp": frozenset({"op", "text", "path"}),
            "membrane": frozenset({"op", "path", "task", "focus_ids", "max_chars", "scope"}),
            "modulate_prompt": frozenset({
                "op", "question", "basis_answer", "ac_path", "ac_source",
                "scope", "membrane_repo", "include_boundary_probes", "modulated_bands",
            }),
        }
        bad_for_op = sorted(set(arguments) - op_allowed_keys[op])
        if bad_for_op:
            raise ValueError(f"Unsupported argument(s) for prism_ac op={op!r}: {', '.join(bad_for_op)}.")

        domain: str | None = None
        if "domain" in arguments:
            raw_dom = arguments["domain"]
            if type(raw_dom) is not str or not raw_dom.strip():
                raise ValueError("'domain' must be a non-empty string.")
            domain = raw_dom

        topology: str | None = None
        if "topology" in arguments:
            raw_topo = arguments["topology"]
            if type(raw_topo) is not str or not raw_topo.strip():
                raise ValueError("'topology' must be a non-empty string.")
            topology = raw_topo

        symbol: str | None = None
        if "symbol" in arguments:
            raw_sym = arguments["symbol"]
            if type(raw_sym) is not str or not raw_sym.strip():
                raise ValueError("'symbol' must be a non-empty string.")
            symbol = raw_sym

        strict = False
        if "strict" in arguments:
            raw_strict = arguments["strict"]
            if type(raw_strict) is not bool:
                raise ValueError("'strict' must be a boolean.")
            strict = raw_strict

        emit_stubs = False
        if "emit_stubs" in arguments:
            raw_stubs = arguments["emit_stubs"]
            if type(raw_stubs) is not bool:
                raise ValueError("'emit_stubs' must be a boolean.")
            emit_stubs = raw_stubs

        raw_limit: int | None = None
        if "limit" in arguments:
            val_lim = arguments["limit"]
            if type(val_lim) is not int or not (1 <= val_lim <= 64):
                raise ValueError("'limit' must be an integer between 1 and 64.")
            raw_limit = val_lim

        raw_max_tokens: int | None = None
        if "max_tokens" in arguments:
            val_mt = arguments["max_tokens"]
            if type(val_mt) is not int or not (64 <= val_mt <= 8192):
                raise ValueError("'max_tokens' must be an integer between 64 and 8192.")
            raw_max_tokens = val_mt

        raw_axes: list[str] | None = None
        if "axes" in arguments:
            val_axes = arguments["axes"]
            if not isinstance(val_axes, list) or not all(type(a) is str for a in val_axes):
                raise ValueError("'axes' must be a list of strings.")
            raw_axes = val_axes

        def _read_text_arg(path_key: str, source_key: str, *, required: bool) -> tuple[str | None, str | None]:
            has_p = path_key in arguments
            has_s = source_key in arguments
            if has_p and has_s:
                raise ValueError(f"Specify only one of '{path_key}' or '{source_key}'.")
            if has_p:
                raw_p = arguments[path_key]
                if not isinstance(raw_p, str) or not raw_p.strip():
                    raise ValueError(f"'{path_key}' must be a non-empty string.")
                lbl, _, text, byte_len, _ = self._read_safe_file_meta(raw_p)
                if byte_len > MAX_AC_INLINE_CHARS or len(text) > MAX_AC_INLINE_CHARS:
                    raise ValueError(f"File {lbl!r} exceeds {MAX_AC_INLINE_CHARS:,}-byte AC limit.")
                norm = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
                return norm, lbl
            if has_s:
                raw_s = arguments[source_key]
                if type(raw_s) is not str or not raw_s.strip() or "\x00" in raw_s:
                    raise ValueError(f"'{source_key}' must be a non-empty string without NUL bytes.")
                if len(raw_s) > MAX_AC_INLINE_CHARS:
                    raise ValueError(f"'{source_key}' exceeds {MAX_AC_INLINE_CHARS:,}-char AC limit.")
                norm = raw_s.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
                return norm, None
            if required:
                raise ValueError(f"'{op}' requires either '{path_key}' or '{source_key}'.")
            return None, None

        def _json_safe(obj: Any) -> Any:
            return json.loads(json.dumps(obj, default=serial, allow_nan=False))

        ledger_label: str | None = None
        ledger_real: str | None = None
        if "ledger_path" in arguments:
            ledger_label, ledger_real = self._resolve_confined_ac_ledger(arguments["ledger_path"])

        def _scrub_host_path(exc: Exception) -> ValueError:
            msg = str(exc)
            if ledger_real and ledger_label and ledger_real in msg:
                msg = msg.replace(ledger_real, ledger_label)
            for root in self.allowed_roots:
                if root and root in msg:
                    msg = msg.replace(root, self._root_aliases.get(root, "<root>"))
            return ValueError(msg)

        if op == "advise":
            spotlight_flag = False
            if "spotlight" in arguments:
                raw_sp = arguments["spotlight"]
                if type(raw_sp) is not bool:
                    raise ValueError("'spotlight' must be a boolean for op='advise'.")
                spotlight_flag = raw_sp
            src_text, lbl = _read_text_arg("path", "source", required=False)
            if domain is not None and src_text is None:
                raise ValueError("'domain' requires 'path' or 'source'.")
            adv_topology = "all"
            if topology is not None:
                spec = _TOPOLOGY_SPEC.get(topology.strip().lower())
                adv_topology = spec[1] if spec is not None else topology
            try:
                rep = advise_ac(
                    topology=adv_topology,
                    text=src_text,
                    domain=domain,
                    ledger_path=ledger_real,
                    limit=raw_limit if raw_limit is not None else 7,
                    max_tokens=raw_max_tokens if raw_max_tokens is not None else 450,
                )
            except (ValueError, ArithmeticError, RecursionError) as exc:
                raise _scrub_host_path(exc) from exc
            if spotlight_flag:
                out = {
                    "ok": True,
                    "op": "advise",
                    "spotlight": True,
                    "topology": rep.get("topology", adv_topology),
                    "spotlight_text": format_advise_spotlight(rep),
                }
            else:
                out = {"ok": True, "op": "advise", **rep}
            if lbl is not None:
                out["path"] = lbl
            if ledger_label is not None:
                out["ledger_path"] = ledger_label
            return out

        if op == "doctor":
            spotlight_flag = False
            if "spotlight" in arguments:
                raw_sp = arguments["spotlight"]
                if type(raw_sp) is not bool:
                    raise ValueError("'spotlight' must be a boolean for op='doctor'.")
                spotlight_flag = raw_sp
            src_text, lbl = _read_text_arg("path", "source", required=True)
            assert src_text is not None
            try:
                rep = diagnose_ac(
                    src_text,
                    domain=domain,
                    probe_limit=raw_limit if raw_limit is not None else 12,
                )
                rep_safe = _json_safe(rep)
            except (ValueError, ArithmeticError, RecursionError) as exc:
                raise _scrub_host_path(exc) from exc
            passed = rep_safe["verdict"] == "PASS" or (not strict and rep_safe["verdict"] != "FAIL")
            if spotlight_flag:
                out = {
                    "ok": True,
                    "op": "doctor",
                    "passed": passed,
                    "strict": strict,
                    "spotlight": True,
                    "verdict": rep_safe["verdict"],
                    "summary": rep_safe["summary"],
                    "spotlight_text": format_doctor_spotlight(rep, source_label=lbl or "<inline>"),
                }
            else:
                report_text = format_doctor_report(rep, emit_stubs=emit_stubs)
                out = {
                    "ok": True,
                    "op": "doctor",
                    "passed": passed,
                    "strict": strict,
                    **rep_safe,
                    "report_text": report_text,
                }
            if lbl is not None:
                out["path"] = lbl
            return out

        if op == "map":
            bin_arg: str | None = None
            if "bin" in arguments:
                raw_b = arguments["bin"]
                if type(raw_b) is not str or not raw_b.strip():
                    raise ValueError("'bin' must be a non-empty string.")
                bin_arg = raw_b
            expand_arg: str | None = None
            if "expand" in arguments:
                raw_e = arguments["expand"]
                if type(raw_e) is not str or not raw_e.strip():
                    raise ValueError("'expand' must be a non-empty string.")
                expand_arg = raw_e
            spot_arg: str | None = None
            if "spotlight" in arguments:
                raw_sp = arguments["spotlight"]
                if type(raw_sp) is not str or not raw_sp.strip():
                    raise ValueError("'spotlight' must be a non-empty string for op='map'.")
                spot_arg = raw_sp
            has_p = "path" in arguments
            has_s = "source" in arguments
            if has_p and has_s:
                raise ValueError("Specify only one of 'path' or 'source'.")
            if not has_p and not has_s:
                raise ValueError("'map' requires either 'path' or 'source'.")
            lim = raw_limit if raw_limit is not None else 12
            mtok = raw_max_tokens if raw_max_tokens is not None else 350
            if has_s:
                src_text, _ = _read_text_arg("path", "source", required=True)
                assert src_text is not None
                lbl = None
                confined_entries = None
                unreadable = []
                truncated = False
            else:
                src_text = None
                lbl, confined_entries, unreadable, truncated = self._collect_confined_ac_entries(arguments["path"])
            try:
                if src_text is not None:
                    rep = map_ac(
                        text=src_text,
                        source_label="<inline>",
                        bin_name=bin_arg,
                        expand=expand_arg,
                        spotlight=spot_arg,
                        limit=lim,
                        max_tokens=mtok,
                    )
                else:
                    assert confined_entries is not None and lbl is not None
                    rep = map_ac(
                        entries=confined_entries,
                        source_label=lbl,
                        bin_name=bin_arg,
                        expand=expand_arg,
                        spotlight=spot_arg,
                        limit=lim,
                        max_tokens=mtok,
                    )
                    rep["unreadable"] = unreadable
                    rep["truncated"] = truncated
                map_text = format_map_report(rep, max_tokens=mtok)
            except SecurityError:
                raise
            except (ValueError, ArithmeticError, RecursionError) as exc:
                raise _scrub_host_path(exc) from exc
            out = {"ok": True, "op": "map", **rep, "map_text": map_text}
            if lbl is not None:
                out["path"] = lbl
            return out

        if op == "explain":
            has_term = "term" in arguments
            has_topic = "topic" in arguments
            if has_term and has_topic:
                raise ValueError("Specify at most one of 'term' or 'topic'.")
            raw_q = arguments["term"] if has_term else (arguments["topic"] if has_topic else None)
            if raw_q is not None and type(raw_q) is not str:
                raise ValueError("'term'/'topic' must be a string.")
            rep = explain_term(raw_q)
            return {**rep, "op": "explain", "explain_text": format_explain(rep)}

        if op == "stamp":
            from prism.spectrum_mod import format_stamp_card, stamp_text

            body_text, lbl = _read_text_arg("path", "text", required=True)
            assert body_text is not None
            fp = stamp_text(body_text)
            out = {
                "ok": True,
                "op": "stamp",
                "stamp": asdict(fp),
                "card_text": format_stamp_card(fp),
            }
            if lbl is not None:
                out["path"] = lbl
            return out

        if op == "membrane":
            from prism.membrane import (
                SCOPE_CHOICES,
                extract_membrane_from_repo,
                recommend_scope,
            )

            raw_dir = arguments.get("path")
            if raw_dir is None:
                raise ValueError("'membrane' requires 'path' pointing to a confined repository directory.")

            task_str = ""
            if "task" in arguments:
                raw_t = arguments["task"]
                if type(raw_t) is not str or "\x00" in raw_t:
                    raise ValueError("'task' must be a string without NUL bytes.")
                if len(raw_t) > MAX_AC_INLINE_CHARS:
                    raise ValueError(f"'task' exceeds {MAX_AC_INLINE_CHARS:,}-char limit.")
                task_str = raw_t

            focus_ids_arg: list[str] | None = None
            if "focus_ids" in arguments:
                raw_fids = arguments["focus_ids"]
                if (
                    not isinstance(raw_fids, list)
                    or len(raw_fids) > 32
                    or not all(type(x) is str and "\x00" not in x for x in raw_fids)
                ):
                    raise ValueError("'focus_ids' must be a list of <= 32 strings without NUL bytes.")
                focus_ids_arg = raw_fids

            max_chars_val = 4200
            if "max_chars" in arguments:
                raw_mc = arguments["max_chars"]
                if type(raw_mc) is not int or not (256 <= raw_mc <= 16384):
                    raise ValueError("'max_chars' must be an integer between 256 and 16384.")
                max_chars_val = raw_mc

            req_scope = "auto"
            if "scope" in arguments:
                raw_sc = arguments["scope"]
                if type(raw_sc) is not str or raw_sc.strip().lower() not in SCOPE_CHOICES:
                    raise ValueError(f"'scope' must be one of {SCOPE_CHOICES}.")
                req_scope = raw_sc.strip().lower()

            dir_lbl, real_dir, dir_fd = self._open_confined_dir_fd(raw_dir, arg_name="path")
            try:
                mem = extract_membrane_from_repo(
                    real_dir,
                    focus_ids=focus_ids_arg,
                    task=task_str,
                    max_files=min(400, MAX_FOCUS_SCAN_FILES),
                    max_chars=max_chars_val,
                    max_file_bytes=MAX_FILE_BYTES,
                    max_total_bytes=MAX_FOCUS_SCAN_BYTES,
                    dir_fd=dir_fd,
                    skip_path_fn=_matches_deny_list,
                    root_context_path=real_dir,
                )
                mem["repo_root"] = dir_lbl
                scope_info = recommend_scope(task_str, membrane=mem, requested_scope=req_scope)
            except SecurityError:
                raise
            except (ValueError, FileNotFoundError, ArithmeticError, RecursionError) as exc:
                raise _scrub_host_path(exc) from exc
            finally:
                if dir_fd is not None:
                    try:
                        os.close(dir_fd)
                    except OSError:
                        pass

            return {
                "ok": True,
                "op": "membrane",
                "path": dir_lbl,
                "membrane": mem,
                "scope": scope_info,
            }

        if op == "modulate_prompt":
            from prism.membrane import (
                SCOPE_CHOICES,
                extract_membrane_from_repo,
                recommend_scope,
            )
            from prism.spectrum_mod import (
                _json_safe_result,
                audit_modulated_spectrum,
                build_modulation_prompt,
                extract_ac_skeleton,
                extract_implicit_skeleton,
                format_modulation_report,
                stamp_text,
            )

            raw_q = arguments.get("question")
            if type(raw_q) is not str or not raw_q.strip() or "\x00" in raw_q:
                raise ValueError("'question' must be a non-empty string without NUL bytes.")
            if len(raw_q) > MAX_AC_INLINE_CHARS:
                raise ValueError(f"'question' exceeds {MAX_AC_INLINE_CHARS:,}-char limit.")
            raw_b = arguments.get("basis_answer")
            if type(raw_b) is not str or not raw_b.strip() or "\x00" in raw_b:
                raise ValueError("'basis_answer' must be a non-empty string without NUL bytes.")
            if len(raw_b) > MAX_AC_INLINE_CHARS:
                raise ValueError(f"'basis_answer' exceeds {MAX_AC_INLINE_CHARS:,}-char limit.")

            req_scope = "auto"
            if "scope" in arguments:
                raw_sc = arguments["scope"]
                if type(raw_sc) is not str or raw_sc.strip().lower() not in SCOPE_CHOICES:
                    raise ValueError(f"'scope' must be one of {SCOPE_CHOICES}.")
                req_scope = raw_sc.strip().lower()

            inc_probes: bool | None = None
            if "include_boundary_probes" in arguments:
                raw_ip = arguments["include_boundary_probes"]
                if type(raw_ip) is not bool:
                    raise ValueError("'include_boundary_probes' must be a boolean.")
                inc_probes = raw_ip

            mem_obj: dict[str, Any] | None = None
            mem_repo_lbl: str | None = None
            if "membrane_repo" in arguments:
                mem_repo_lbl, real_mem_dir, mem_dir_fd = self._open_confined_dir_fd(
                    arguments["membrane_repo"], arg_name="membrane_repo"
                )
                try:
                    mem_obj = extract_membrane_from_repo(
                        real_mem_dir,
                        task=raw_q,
                        max_files=min(400, MAX_FOCUS_SCAN_FILES),
                        max_file_bytes=MAX_FILE_BYTES,
                        max_total_bytes=MAX_FOCUS_SCAN_BYTES,
                        dir_fd=mem_dir_fd,
                        skip_path_fn=_matches_deny_list,
                        root_context_path=real_mem_dir,
                    )
                    mem_obj["repo_root"] = mem_repo_lbl
                except SecurityError:
                    raise
                except (ValueError, FileNotFoundError, ArithmeticError, RecursionError) as exc:
                    raise _scrub_host_path(exc) from exc
                finally:
                    if mem_dir_fd is not None:
                        try:
                            os.close(mem_dir_fd)
                        except OSError:
                            pass

            ac_txt, ac_lbl = _read_text_arg("ac_path", "ac_source", required=False)
            basis_fp = stamp_text(raw_b)
            scope_info = recommend_scope(raw_q, membrane=mem_obj, requested_scope=req_scope)
            try:
                if ac_txt is not None:
                    skel = extract_ac_skeleton(
                        ac_txt,
                        basis_answer=raw_b,
                        allow_file_read=False,
                        source_name=ac_lbl,
                    )
                    if ac_lbl is not None:
                        skel["source"] = ac_lbl
                else:
                    skel = extract_implicit_skeleton(raw_q, basis_answer=raw_b)
                prompt_text, missing_lenses = build_modulation_prompt(
                    raw_q,
                    raw_b,
                    basis_fp,
                    skel,
                    membrane=mem_obj,
                    scope=req_scope,
                    include_boundary_probes=inc_probes,
                )
            except (ValueError, ArithmeticError, RecursionError) as exc:
                raise _scrub_host_path(exc) from exc

            out = {
                "ok": True,
                "op": "modulate_prompt",
                "mode": skel["mode"],
                "basis_stamp": asdict(basis_fp),
                "missing_lenses": missing_lenses,
                "skeleton": skel,
                "scope": scope_info,
                "prompt": prompt_text,
            }
            if ac_lbl is not None:
                out["ac_path"] = ac_lbl
            if mem_obj is not None:
                out["membrane"] = mem_obj
                out["membrane_repo"] = mem_repo_lbl

            if "modulated_bands" in arguments:
                raw_bands = arguments["modulated_bands"]
                allowed_str_keys = frozenset({
                    "science", "craft", "law", "art", "inferred_ac", "white_light", "membrane_partition",
                })
                if not isinstance(raw_bands, dict):
                    raise ValueError(
                        "'modulated_bands' must be an object mapping lens/white_light/inferred_ac/membrane_partition/boundary_probes keys."
                    )
                total_band_chars = 0
                for k, v in raw_bands.items():
                    if type(k) is not str:
                        raise ValueError("'modulated_bands' keys must be strings.")
                    if k in allowed_str_keys:
                        if type(v) is not str or "\x00" in v:
                            raise ValueError(f"'modulated_bands[{k!r}]' must be a string without NUL bytes.")
                        total_band_chars += len(v)
                    elif k == "boundary_probes":
                        if type(v) is str and "\x00" not in v:
                            total_band_chars += len(v)
                        elif isinstance(v, list) and all(type(x) is str and "\x00" not in x for x in v):
                            total_band_chars += sum(len(x) for x in v)
                        else:
                            raise ValueError("'modulated_bands.boundary_probes' must be a string or list of strings.")
                    else:
                        raise ValueError(f"Unsupported key in 'modulated_bands': {k!r}")
                if total_band_chars > MAX_AC_INLINE_CHARS:
                    raise ValueError(f"'modulated_bands' total length exceeds {MAX_AC_INLINE_CHARS:,}-char limit.")
                aud = audit_modulated_spectrum(
                    raw_q,
                    raw_b,
                    basis_fp,
                    skel,
                    raw_bands,
                    membrane=mem_obj,
                    scope_info=scope_info,
                )
                out["audit"] = _json_safe_result(aud)
                out["alignment"] = aud["alignment"]
                out["report_text"] = format_modulation_report(aud)
            return out

        if op == "audit":
            src_text, lbl = _read_text_arg("path", "source", required=True)
            assert src_text is not None
            try:
                doms = parse_domains(src_text)
                if domain is not None:
                    if domain not in doms:
                        raise ValueError(f"unknown domain {domain!r} (available: {', '.join(doms)})")
                    selected_doms = {domain: doms[domain]}
                else:
                    selected_doms = doms
                probe_lim = raw_limit if raw_limit is not None else 12
                per_dom: dict[str, Any] = {}
                for dname, dsrc in selected_doms.items():
                    _, laws = parse(dsrc)
                    prog = compile_release(laws)
                    comp = rule_compression(prog, laws)
                    invs = output_invariants(prog, laws)
                    probes = probe_empty_space(prog, laws, limit=probe_lim)
                    per_dom[dname] = _json_safe({
                        "domain": dname,
                        "laws": len(laws),
                        "records": comp["total_records"],
                        "formulas": {k: formula(r) for k, r in sorted(prog["outputs"].items())},
                        "compression": comp,
                        "invariants": invs,
                        "probes": probes,
                    })
            except (ValueError, ArithmeticError, RecursionError) as exc:
                raise _scrub_host_path(exc) from exc
            out = {
                "ok": True,
                "op": "audit",
                "multi_domain": len(per_dom) > 1,
                "domains": per_dom,
            }
            if lbl is not None:
                out["path"] = lbl
            return out

        if op == "probe":
            src_text, lbl = _read_text_arg("path", "source", required=True)
            assert src_text is not None
            try:
                doms = parse_domains(src_text)
                if domain is not None:
                    if domain not in doms:
                        raise ValueError(f"unknown domain {domain!r} (available: {', '.join(doms)})")
                    selected_doms = {domain: doms[domain]}
                else:
                    selected_doms = doms
                probe_lim = raw_limit if raw_limit is not None else 12
                per_dom_probes: dict[str, Any] = {}
                total_probes = 0
                for dname, dsrc in selected_doms.items():
                    _, laws = parse(dsrc)
                    prog = compile_release(laws)
                    probes = _json_safe(probe_empty_space(prog, laws, limit=probe_lim))
                    per_dom_probes[dname] = probes
                    total_probes += len(probes)
            except (ValueError, ArithmeticError, RecursionError) as exc:
                raise _scrub_host_path(exc) from exc
            out = {
                "ok": True,
                "op": "probe",
                "total_probes": total_probes,
                "domains": per_dom_probes,
            }
            if lbl is not None:
                out["path"] = lbl
            return out

        if op == "diff":
            old_text, old_lbl = _read_text_arg("path", "source", required=True)
            new_text, new_lbl = _read_text_arg("revised_path", "revised_source", required=True)
            assert old_text is not None and new_text is not None
            try:
                old_doms = parse_domains(old_text)
                new_doms = parse_domains(new_text)
                probe_lim = raw_limit if raw_limit is not None else 12
                if domain is not None:
                    if domain not in old_doms and domain not in new_doms:
                        avail = sorted(set(old_doms) | set(new_doms))
                        raise ValueError(f"unknown domain {domain!r} (available: {', '.join(avail)})")
                    if domain not in old_doms:
                        _, nlaws = parse(new_doms[domain])
                        nprog = compile_release(nlaws)
                        diff_payload: dict[str, Any] = {
                            "domain": domain,
                            "status": "added",
                            "laws": len(nlaws),
                            "records": rule_compression(nprog, nlaws)["total_records"],
                        }
                    elif domain not in new_doms:
                        _, olaws = parse(old_doms[domain])
                        oprog = compile_release(olaws)
                        diff_payload = {
                            "domain": domain,
                            "status": "removed",
                            "laws": len(olaws),
                            "records": rule_compression(oprog, olaws)["total_records"],
                        }
                    else:
                        _, olaws = parse(old_doms[domain])
                        _, nlaws = parse(new_doms[domain])
                        diff_payload = _json_safe(
                            diff_releases(compile_release(olaws), olaws, compile_release(nlaws), nlaws, limit=probe_lim)
                        )
                        diff_payload["domain"] = domain
                        diff_payload["status"] = "shared"
                    out = {"ok": True, "op": "diff", "multi_domain": False, **diff_payload}
                else:
                    shared_names = [d for d in old_doms if d in new_doms]
                    added_names = [d for d in new_doms if d not in old_doms]
                    removed_names = [d for d in old_doms if d not in new_doms]
                    shared_diffs: dict[str, Any] = {}
                    for dname in shared_names:
                        _, olaws = parse(old_doms[dname])
                        _, nlaws = parse(new_doms[dname])
                        shared_diffs[dname] = _json_safe(
                            diff_releases(compile_release(olaws), olaws, compile_release(nlaws), nlaws, limit=probe_lim)
                        )
                    for dname in added_names:
                        _, nlaws = parse(new_doms[dname])
                        compile_release(nlaws)
                    for dname in removed_names:
                        _, olaws = parse(old_doms[dname])
                        compile_release(olaws)
                    out = {
                        "ok": True,
                        "op": "diff",
                        "multi_domain": len(shared_names) + len(added_names) + len(removed_names) > 1,
                        "shared": shared_diffs,
                        "added": added_names,
                        "removed": removed_names,
                    }
            except (ValueError, ArithmeticError, RecursionError) as exc:
                raise _scrub_host_path(exc) from exc
            if old_lbl is not None:
                out["path"] = old_lbl
            if new_lbl is not None:
                out["revised_path"] = new_lbl
            return out

        # op == "init" (strictly read-only in MCP: returns blueprint text + metadata, never writes files)
        py_src, py_lbl = _read_text_arg("path", "source", required=False)
        if topology is not None and py_src is not None:
            raise ValueError("'init' accepts either 'topology' or Python 'path'/'source', not both.")
        if topology is None and py_src is None:
            raise ValueError("'init' requires either 'topology' or Python 'path'/'source'.")
        try:
            if topology is not None:
                if symbol is not None:
                    raise ValueError("'symbol' is only valid when scaffolding from Python 'path'/'source'.")
                rep = blueprint_from_topology(
                    topology,
                    domain=domain if domain is not None else "contract_check",
                    axes=raw_axes if raw_axes is not None else (),
                    ledger_path=ledger_real,
                )
            else:
                assert py_src is not None
                if raw_axes is not None:
                    raise ValueError("'axes' is only valid when scaffolding from 'topology'.")
                rep = blueprint_from_python(
                    py_src,
                    symbol=symbol,
                    domain=domain,
                    ledger_path=ledger_real,
                )
        except (ValueError, ArithmeticError, RecursionError) as exc:
            raise _scrub_host_path(exc) from exc
        out = {"ok": True, "op": "init", **rep}
        if py_lbl is not None:
            out["path"] = py_lbl
        if ledger_label is not None:
            out["ledger_path"] = ledger_label
        return out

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
            client_info = params_dict.get("clientInfo")
            if self._audit_ledger is not None and isinstance(client_info, dict):
                self._audit_ledger.set_client_info(
                    name=str(client_info.get("name") or ""),
                    version=str(client_info.get("version") or ""),
                )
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
            tools = [*TOOL_DEFINITIONS, AC_TOOL_DEFINITION] if self.enable_ac_tool else TOOL_DEFINITIONS
            return _jsonrpc_result(req_id, {"tools": tools})

        if method == "tools/call":
            t0 = time.perf_counter()
            tool_name = params_dict.get("name")
            raw_args = params_dict.get("arguments", {})

            if not isinstance(tool_name, str) or tool_name not in self._tool_handlers:
                err_payload = {
                    "ok": False,
                    "error": f"Unknown tool: {tool_name!r}",
                    "available_tools": sorted(self._tool_handlers.keys()),
                }
                self._record_audit_call(
                    str(tool_name or ""),
                    raw_args if isinstance(raw_args, dict) else None,
                    err_payload,
                    is_error=True,
                    error_text=err_payload["error"],
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                )
                return _jsonrpc_result(
                    req_id,
                    _tool_text_response(err_payload, is_error=True),
                )

            if raw_args is None:
                raw_args = {}
            if not isinstance(raw_args, dict):
                err_payload = {"ok": False, "error": "'arguments' must be a JSON object"}
                self._record_audit_call(
                    tool_name,
                    None,
                    err_payload,
                    is_error=True,
                    error_text=err_payload["error"],
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                )
                return _jsonrpc_result(
                    req_id,
                    _tool_text_response(err_payload, is_error=True),
                )

            try:
                output = self._tool_handlers[tool_name](raw_args)
            except (SecurityError, ValueError, FileNotFoundError, TypeError) as exc:
                self._log(f"tool {tool_name} rejected: {exc}")
                err_payload = {"ok": False, "tool": tool_name, "error": str(exc)}
                self._record_audit_call(
                    tool_name,
                    raw_args,
                    err_payload,
                    is_error=True,
                    error_text=f"{type(exc).__name__}: {exc}",
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                )
                return _jsonrpc_result(
                    req_id,
                    _tool_text_response(err_payload, is_error=True),
                )
            except OSError:
                self._log(f"tool {tool_name} I/O error")
                err_payload = {"ok": False, "tool": tool_name, "error": "I/O error reading allowed file."}
                self._record_audit_call(
                    tool_name,
                    raw_args,
                    err_payload,
                    is_error=True,
                    error_text=err_payload["error"],
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                )
                return _jsonrpc_result(
                    req_id,
                    _tool_text_response(err_payload, is_error=True),
                )
            except Exception as exc:
                frames = traceback.extract_tb(exc.__traceback__)
                where = f" ({os.path.basename(frames[-1].filename)}:{frames[-1].lineno})" if frames else ""
                try:
                    detail = str(exc)
                except Exception:
                    detail = "<unprintable>"
                self._log(f"tool {tool_name} internal error: {type(exc).__name__}: {detail}{where}", always=True)
                error = "Internal tool error."
                now = _own_files() if self._files_at_start is not None else None
                if now is not None and now != self._files_at_start:  # what it loads from now on need not fit what it has loaded
                    error = "Prism was updated while this server was running. Restart the server, for example by restarting your editor."
                err_payload = {"ok": False, "tool": tool_name, "error": error}
                self._record_audit_call(
                    tool_name,
                    raw_args,
                    err_payload,
                    is_error=True,
                    error_text=f"{type(exc).__name__}: {detail}",
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                )
                return _jsonrpc_result(
                    req_id,
                    _tool_text_response(err_payload, is_error=True),
                )

            is_err = isinstance(output, dict) and output.get("ok") is False
            self._record_audit_call(
                tool_name,
                raw_args,
                output if isinstance(output, dict) else None,
                is_error=is_err,
                error_text=str(output.get("error") or "") if (is_err and isinstance(output, dict)) else "",
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
            )
            return _jsonrpc_result(req_id, _tool_text_response(output, is_error=is_err))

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
        "description": "Map paths to outlines.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}},
                "pack": {"type": "string", "enum": ["fast", "dense", "lossless"]},
                "task": {"type": "string"},
                "sidechain_key_ids": {"type": "array", "items": {"type": "string"}},
                "band_gains": {"type": "object", "additionalProperties": {"type": "number"}},
                "max_tokens": {"type": "integer", "minimum": MIN_MAX_TOKENS},
                "passthrough_below_tokens": {"type": "integer"},
                "blind": {"type": "boolean"},
            },
            "required": ["paths"],
            "additionalProperties": False,
        },
        "annotations": _RO_ANNOTATIONS,
    },
    {
        "name": "prism_hydrate",
        "description": "Read source by event_ids or lines=['10-45'].",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "event_ids": {"type": "array", "items": {"type": "string"}},
                "packed_ids": {"type": "string"},
                "lines": {"type": "array", "items": {"type": "string"}},
                "include_constants": {"type": "boolean"},
                "allow_large": {"type": "boolean"},
                "line_numbers": {"type": "boolean"},
                "expand_symbol": {"type": "boolean"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "annotations": _RO_ANNOTATIONS,
    },
    {
        "name": "prism_session",
        "description": "Manage frozen KV-cache sessions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["start", "delta", "status", "close"]},
                "session_id": {"type": "string"},
                "paths": {"type": "array", "items": {"type": "string"}},
                "task": {"type": "string"},
                "hydrate_ids": {"type": "array", "items": {"type": "string"}},
                "focus_cue_ids": {"type": "array", "items": {"type": "string"}},
                "note": {"type": "string"},
                "include_full_prompt": {"type": "boolean"},
            },
            "required": ["op"],
            "additionalProperties": False,
        },
        "annotations": _SESSION_ANNOTATIONS,
    },
    {
        "name": "prism_spectrum",
        "description": "Measure tokens, risk R, or audit.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}},
                "depth": {"type": "integer", "minimum": 1, "maximum": 2},
                "closure": {"type": "boolean"},
                "audit": {"type": "string", "enum": ["xray", "llm", "phase_delta", "ac"]},
            },
            "required": ["paths"],
            "additionalProperties": False,
        },
        "annotations": _RO_ANNOTATIONS,
    },
    {
        "name": "prism_packet",
        "description": "Build budgeted task packet.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}},
                "task": {"type": "string"},
                "budget_tokens": {"type": "integer", "minimum": MIN_BUDGET_TOKENS},
                "mode": {"type": "string", "enum": ["skeleton", "granular", "mid_side", "vocoder", "ambisonic"]},
                "sidechain_key_ids": {"type": "array", "items": {"type": "string"}},
                "passthrough_below_tokens": {"type": "integer"},
                "position_independent": {"type": "boolean"},
                "focus_top_k": {"type": "integer"},
                "blind": {"type": "boolean"},
                "branch_guards": {"type": "boolean"},
            },
            "required": ["paths", "task"],
            "additionalProperties": False,
        },
        "annotations": _RO_ANNOTATIONS,
    },
    {
        "name": "prism_log",
        "description": "Compress logs keeping errors.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "path": {"type": "string"},
                "kind": {"type": "string", "enum": ["auto", "pytest", "compiler", "diff", "bash"]},
                "max_tokens": {"type": "integer", "minimum": 64},
            },
            "additionalProperties": False,
        },
        "annotations": _RO_ANNOTATIONS,
    },
    {
        "name": "prism_binary",
        "description": "Inspect .wasm/.dylib/.so/.o binaries.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "k": {"type": "integer", "minimum": 2, "maximum": 24},
                "top_n": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "annotations": _RO_ANNOTATIONS,
    },
]

# Opt-in 8th tool (gated behind enable_ac_tool=True / --with-ac / PRISM_MCP_ENABLE_AC=1
# so default 7-tool tools/list stays strictly under the 1,000-token CLM-02 wire budget).
AC_TOOL_DEFINITION: dict[str, Any] = {
    "name": "prism_ac",
    "description": "Read-only .ac map, explain, advise, doctor, audit, probe, diff, init, stamp, membrane, modulate_prompt.",
    "inputSchema": {
        "type": "object",
        "properties": {
            "op": {
                "type": "string",
                "enum": [
                    "advise",
                    "doctor",
                    "audit",
                    "probe",
                    "diff",
                    "init",
                    "map",
                    "explain",
                    "stamp",
                    "membrane",
                    "modulate_prompt",
                ],
            },
            "path": {"type": "string"},
            "source": {"type": "string"},
            "revised_path": {"type": "string"},
            "revised_source": {"type": "string"},
            "domain": {"type": "string"},
            "topology": {"type": "string"},
            "symbol": {"type": "string"},
            "axes": {"type": "array", "items": {"type": "string"}},
            "strict": {"type": "boolean"},
            "emit_stubs": {"type": "boolean"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 64},
            "max_tokens": {"type": "integer", "minimum": 64, "maximum": 8192},
            "ledger_path": {"type": "string"},
            "bin": {"type": "string"},
            "expand": {"type": "string"},
            "term": {"type": "string"},
            "topic": {"type": "string"},
            "spotlight": {"anyOf": [{"type": "boolean"}, {"type": "string"}]},
            "text": {"type": "string"},
            "question": {"type": "string"},
            "basis_answer": {"type": "string"},
            "ac_path": {"type": "string"},
            "ac_source": {"type": "string"},
            "task": {"type": "string"},
            "focus_ids": {"type": "array", "items": {"type": "string"}},
            "max_chars": {"type": "integer", "minimum": 256, "maximum": 16384},
            "scope": {"type": "string", "enum": ["auto", "surgical", "wide"]},
            "membrane_repo": {"type": "string"},
            "include_boundary_probes": {"type": "boolean"},
            "modulated_bands": {
                "type": "object",
                "additionalProperties": {
                    "anyOf": [
                        {"type": "string"},
                        {"type": "array", "items": {"type": "string"}},
                    ]
                },
            },
        },
        "required": ["op"],
        "additionalProperties": False,
    },
    "annotations": _RO_ANNOTATIONS,
}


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


MAX_STDIO_LINE_BYTES = 4_000_000


def serve_stdio(
    server: PrismMCPServer | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> int:
    """Run the newline-delimited JSON-RPC 2.0 MCP server loop over stdio until EOF."""
    srv = server if server is not None else PrismMCPServer()
    # Decode invalid UTF-8 bytes via surrogateescape so malformed frames (even inside JSON strings)
    # are rejected with -32700 without stalling the stream or silently substituting U+FFFD.
    in_stream = stdin if stdin is not None else _utf8_stdio(sys.stdin, "surrogateescape")
    out_stream = stdout if stdout is not None else _utf8_stdio(sys.stdout, "strict")
    _out_enc = (getattr(out_stream, "encoding", None) or "utf-8").lower().replace("_", "-")
    _out_is_utf8 = _out_enc in ("utf-8", "utf8", "utf-8-sig")

    def _emit(payload: dict[str, Any]) -> bool:
        try:
            text = json.dumps(payload, separators=(",", ":"), ensure_ascii=not _out_is_utf8) + "\n"
            if _out_is_utf8:
                try:
                    text.encode("utf-8")
                except UnicodeEncodeError:
                    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=True) + "\n"
            try:
                out_stream.write(text)
            except UnicodeEncodeError:
                out_stream.write(json.dumps(payload, separators=(",", ":"), ensure_ascii=True) + "\n")
            out_stream.flush()
            return True
        except BrokenPipeError:
            return False

    while True:
        raw_line = in_stream.readline(MAX_STDIO_LINE_BYTES + 1)
        if not raw_line:
            break
        if len(raw_line) > MAX_STDIO_LINE_BYTES and not raw_line.endswith("\n"):
            # Drain remainder of oversized line safely and return JSON-RPC error
            while True:
                chunk = in_stream.readline(65536)
                if not chunk or chunk.endswith("\n"):
                    break
            if not _emit(_jsonrpc_error(None, -32600, "Invalid Request: frame exceeds max line size")):
                break
            continue

        line = raw_line.strip()
        if not line:
            continue

        # Reject invalid raw UTF-8 wire bytes (decoded as surrogates by surrogateescape)
        # before json.loads() so bad bytes inside JSON strings cannot be silently mutated.
        try:
            line.encode("utf-8")
        except UnicodeEncodeError:
            if not _emit(_jsonrpc_error(None, -32700, "Parse error: invalid UTF-8")):
                break
            continue

        # Guard deeply nested JSON frames before json.loads() so iterative decoders (Python 3.15+)
        # cannot allocate tens of thousands of nested containers on a single frame.
        _depth = 0
        _in_str = False
        _esc = False
        _too_deep = False
        for _ch in line:
            if _in_str:
                if _esc:
                    _esc = False
                elif _ch == "\\":
                    _esc = True
                elif _ch == '"':
                    _in_str = False
            elif _ch == '"':
                _in_str = True
            elif _ch == "{" or _ch == "[":
                _depth += 1
                if _depth > 256:
                    _too_deep = True
                    break
            elif _ch == "}" or _ch == "]":
                _depth -= 1
        if _too_deep:
            if not _emit(_jsonrpc_error(None, -32700, "Parse error: JSON nesting depth exceeded")):
                break
            continue

        try:
            decoded = json.loads(line)
        except (json.JSONDecodeError, RecursionError, ValueError) as exc:
            msg = exc.msg if isinstance(exc, json.JSONDecodeError) else type(exc).__name__
            if not _emit(_jsonrpc_error(None, -32700, f"Parse error: {msg}")):
                break
            continue

        if not isinstance(decoded, dict):
            if not _emit(_jsonrpc_error(None, -32600, "Invalid Request: expected JSON object")):
                break
            continue

        try:
            response = srv.handle_message(decoded)
        except Exception:
            req_id = decoded.get("id") if "id" in decoded else None
            response = _jsonrpc_error(req_id, -32603, "Internal server error") if req_id is not None else None
        if response is not None:
            if not _emit(response):
                break

    return 0


@ends_quietly
def main(argv: Sequence[str] | None = None) -> int:
    _utf8_output()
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
    parser.add_argument(
        "--audit-log",
        default=None,
        help="Append-only SHA-256 hash-chained JSONL audit ledger path (overrides PRISM_AUDIT_LOG).",
    )
    parser.add_argument(
        "--audit-model",
        default="",
        help="Optional model label attached to audit entries (overrides PRISM_AUDIT_MODEL).",
    )
    parser.add_argument(
        "--audit-agent",
        default="",
        help="Optional agent harness label attached to audit entries (overrides PRISM_AUDIT_AGENT).",
    )
    parser.add_argument(
        "--audit-session",
        default="",
        help="Optional session/run id attached to audit entries (overrides PRISM_AUDIT_SESSION).",
    )
    parser.add_argument(
        "--with-ac",
        action="store_true",
        help="Expose opt-in read-only prism_ac tool (or set PRISM_MCP_ENABLE_AC=1).",
    )
    args = parser.parse_args(argv)
    debug = bool(args.debug or os.environ.get("PRISM_MCP_DEBUG", "").strip() in ("1", "true", "yes"))

    try:
        server = PrismMCPServer(
            allowed_roots=args.root,
            debug=debug,
            audit_log=args.audit_log,
            audit_model=args.audit_model,
            audit_agent=args.audit_agent,
            audit_session=args.audit_session,
            enable_ac_tool=True if args.with_ac else None,
        )
    except ValueError as exc:
        sys.stderr.write(f"prism-mcp configuration error: {exc}\n")
        return 2

    return serve_stdio(server)


if __name__ == "__main__":
    raise SystemExit(main())
