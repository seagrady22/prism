"""Prism Agent Knob Deck, Telemetry Ledger & Optimization Pattern Analyzer.

Gives LLM agents (Claude Opus/Sonnet, Antigravity/Gemini) and human visual cues
direct, bounded access to Prism's compression knobs — while recording every move
to an append-only JSONL telemetry ledger (metadata only, zero raw code/PII):

1. Live Knobs (`KnobState`, `KnobSession`):
   - `set_eq(band, gain)` / `mute_band(band)` / `boost_band(band)` over the 12 SE bands
   - `set_phase("attack" | "decay" | "sustain" | "release")` (ADSR lifetime sweep)
   - `sidechain_duck(key_ids)` / `clear_sidechain()`
   - `hydrate(event_ids)` (lossless span pull — also records band over-compression misses!)
   - `visual_cue(source_bins, event_ids)` (bias-free positional attention pointer)
   - `record_outcome(status)` (`done` | `error` | `waiting_input`)

2. Pattern Analyzer (`analyze_knob_telemetry`, `render_optimization_report`):
   - Per-band optimization profile: average gain, mute frequency, hydration-miss rate,
     net tokens saved, and automatic tuning recommendation (`tighten_default`,
     `loosen_default`, `keep_default`).
   - Winning trajectory mining: recurring 2-step and 3-step knob sequences correlated
     with clean completions vs. errors/stalls.
   - Cross-harness breakdown (`claude` vs `ag` vs `human`).

CLI usage:
    python3 -m lab.knobs turn --session N1 --agent claude --files a.py b.py \\
        --eq DEVOPS=0.0 UI=0.3 --phase attack --duck a.py::fn
    python3 -m lab.knobs hydrate --session N1 --agent claude --files a.py b.py --ids a.py::helper
    python3 -m lab.knobs outcome --session N1 --agent claude --status done
    python3 -m lab.knobs analyze --log .prism_hub/telemetry/knobs.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from lab.envelope import PRESET_ENVELOPES, evaluate_lifetime_envelope
from lab.spectrum import ReworkRiskReport, assess_slice_rework_risk
from prism.bands import DEFAULT_MULTIBAND_RACK, SE_BIN_KEYS, BandCompressorSpec
from prism.skeleton import (
    MAX_SOURCE_BYTES,
    SUPPORTED_SKELETON_SUFFIXES,
    CompressedSkeleton,
    HydratedSpan,
    SkeletonEvent,
    _is_sensitive_file,
    compress_skeleton,
    extract_call_edges,
    extract_file_skeleton,
    hydrate_spans,
    render_skeleton,
)

__all__ = [
    "VALID_PHASES",
    "VALID_TIERS",
    "VALID_SORT_KEYS",
    "PHASE_T",
    "TIER_WEIGHTS",
    "PHASE_EXPERT_DEFAULTS",
    "SMALL_SLICE_TOKEN_THRESHOLD",
    "REWORK_KNOB_PRESETS",
    "ReworkKnobPreset",
    "StrategyCostEstimate",
    "ReworkStrategyComparison",
    "ExpertRecommendation",
    "KnobState",
    "KnobEvent",
    "BandKnobStats",
    "TrajectoryPattern",
    "HarnessKnobStats",
    "StrategyStats",
    "SessionSummary",
    "OptimizationReport",
    "KnobSession",
    "recommend_expert",
    "compare_rework_knob_strategies",
    "render_rework_strategy_report",
    "load_telemetry",
    "append_telemetry",
    "summarize_sessions",
    "sort_sessions",
    "analyze_knob_telemetry",
    "render_session_leaderboard",
    "render_optimization_report",
    "main",
]

VALID_PHASES: tuple[str, ...] = ("attack", "decay", "sustain", "release")
VALID_TIERS: tuple[str, ...] = ("high", "mid", "fast")
VALID_SORT_KEYS: tuple[str, ...] = ("saved", "ratio", "compute", "intuition", "hydrations", "moves", "recent")
PHASE_T: Mapping[str, float] = {
    "attack": 0.12,
    "decay": 0.28,
    "sustain": 0.58,
    "release": 0.92,
}
#: Relative inference compute weight per token (high=1.0 baseline, mid=0.35x, fast=0.10x).
TIER_WEIGHTS: Mapping[str, float] = {
    "high": 1.0,
    "mid": 0.35,
    "fast": 0.10,
}
#: U-shaped expert envelope: reason high (define) -> work simple (implement) -> reason high cross-family (accept).
PHASE_EXPERT_DEFAULTS: Mapping[str, Mapping[str, Any]] = {
    "attack":  {"tier": "high", "role": "architect", "cross_family": False},
    "decay":   {"tier": "mid",  "role": "refiner",   "cross_family": False},
    "sustain": {"tier": "fast", "role": "builder",   "cross_family": False},
    "release": {"tier": "high", "role": "skeptic",   "cross_family": True},
}
#: Slices below this raw token size stay single-pass rather than paying multi-model handoff overhead.
SMALL_SLICE_TOKEN_THRESHOLD = 5_000
#: Protected verification bands that cannot be muted to zero during `release` (anti-reward-hacking floor).
_RELEASE_FLOOR_BANDS = frozenset({"UNIT", "CONTRACT"})
_RELEASE_MIN_GAIN = 0.2


@dataclass(frozen=True)
class ReworkKnobPreset:
    """Explicit, testable 12-band EQ + compression + tier configuration for rework-risk control."""

    name: str
    philosophy: str                 # "compress_hard" | "asymmetric_seam" | "compress_less" | "compress_more_focused"
    summary: str
    eq_gains: Mapping[str, float]
    sustain_tier: str               # "fast" | "mid" | "high"
    use_sidechain: bool
    rework_prob_multiplier: float   # prior factor on baseline rework prob (to be calibrated from knobs.jsonl)


#: Four explicit knob strategies to prevent 4x compression from turning into 8x rework loops.
REWORK_KNOB_PRESETS: dict[str, ReworkKnobPreset] = {
    "lean_pocket": ReworkKnobPreset(
        name="lean_pocket",
        philosophy="compress_hard",
        summary="Low-risk strong-BND slice: compress aggressively (4x-8x), fast tier in Sustain.",
        eq_gains={
            "MODEL": 0.9, "TYPES": 0.85, "CONTROLLER": 0.9, "CONTRACT": 0.85,
            "VIEW": 0.8, "INTERACTION": 0.2, "INTEGRATION": 0.2, "UNIT": 0.85,
            "DOMAIN": 0.5, "ARCH": 0.15, "PROCESS": 0.05, "DEVOPS": 0.1,
        },
        sustain_tier="fast",
        use_sidechain=False,
        rework_prob_multiplier=1.0,
    ),
    "seam_shield": ReworkKnobPreset(
        name="seam_shield",
        philosophy="asymmetric_seam",
        summary="Asymmetric: LOOSEN TYPES/CONTRACT/UNIT (1.6x, supply BND+MAG+TRU) while compressing PROCESS/ARCH/DEVOPS harder + mid tier.",
        eq_gains={
            "MODEL": 1.15, "TYPES": 1.6, "CONTROLLER": 1.15, "CONTRACT": 1.6,
            "VIEW": 1.0, "INTERACTION": 0.2, "INTEGRATION": 0.55, "UNIT": 1.6,
            "DOMAIN": 0.9, "ARCH": 0.2, "PROCESS": 0.05, "DEVOPS": 0.15,
        },
        sustain_tier="mid",
        use_sidechain=False,
        rework_prob_multiplier=0.52,
    ),
    "decompressed_focus": ReworkKnobPreset(
        name="decompressed_focus",
        philosophy="compress_less",
        summary="Compress LESS on high-risk monoliths: open active MODEL + seams (1.7x) to avoid 8x rework blowup.",
        eq_gains={
            "MODEL": 1.7, "TYPES": 1.7, "CONTROLLER": 1.6, "CONTRACT": 1.7,
            "VIEW": 1.4, "INTERACTION": 0.4, "INTEGRATION": 0.9, "UNIT": 1.7,
            "DOMAIN": 1.3, "ARCH": 0.6, "PROCESS": 0.15, "DEVOPS": 0.25,
        },
        sustain_tier="mid",
        use_sidechain=False,
        rework_prob_multiplier=0.38,
    ),
    "surgical_duck": ReworkKnobPreset(
        name="surgical_duck",
        philosophy="compress_more_focused",
        summary="Compress MORE via laser sidechain duck onto exact key symbol + 1-hop callers + high tier (anti-ringing).",
        eq_gains={
            "MODEL": 0.85, "TYPES": 1.4, "CONTROLLER": 0.85, "CONTRACT": 1.4,
            "VIEW": 0.6, "INTERACTION": 0.1, "INTEGRATION": 0.3, "UNIT": 1.5,
            "DOMAIN": 0.4, "ARCH": 0.1, "PROCESS": 0.05, "DEVOPS": 0.1,
        },
        sustain_tier="high",
        use_sidechain=True,
        rework_prob_multiplier=0.42,
    ),
}
CACHE_READ_WEIGHT = 0.10
CACHE_WRITE_WEIGHT = 1.25
DEFAULT_LOG_REL = Path(".prism_hub") / "telemetry" / "knobs.jsonl"
_SUPPORTED_SUFFIXES = SUPPORTED_SKELETON_SUFFIXES
_SESSION_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
DEFAULT_GATE_TIMEOUT = 300.0


def _validate_session_id(session_id: str) -> str:
    if not isinstance(session_id, str) or not _SESSION_ID_RE.fullmatch(session_id):
        raise ValueError(
            f"session_id {session_id!r}: use 1-64 letters, digits, '-' or '_', starting with a letter or digit"
        )
    return session_id


def _confined_repo_file(repo_root: Path, rel: str) -> tuple[str, Path]:
    """Resolve `rel` strictly inside `repo_root` (refusing `..`, absolute escapes, and escaping symlinks)."""
    root = repo_root.resolve()
    path = (root / str(rel).replace("\\", "/")).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"{rel!r} is outside the repo")
    return path.relative_to(root).as_posix(), path


def _validate_tier(tier: str) -> str:
    t = tier.strip().lower()
    if t not in VALID_TIERS:
        raise ValueError(f"Unknown expert tier {tier!r}. Valid tiers: {', '.join(VALID_TIERS)}")
    return t


def _cross_family_agent(primary_agent: str) -> str:
    """Rotate to an independent model family for Release/Skeptic review (`claude` <-> `ag`)."""
    a = primary_agent.strip().lower()
    if a == "claude":
        return "ag"
    if a in ("ag", "ag-sdk"):
        return "claude"
    return primary_agent


@dataclass(frozen=True)
class ExpertRecommendation:
    """Recommended expert tier & harness for one Prism ADSR phase."""

    phase: str
    tier: str                     # "high" | "mid" | "fast"
    agent: str                    # e.g. "claude" | "ag"
    role: str                     # "architect" | "refiner" | "builder" | "skeptic" | "single_pass"
    cross_family: bool
    single_pass: bool
    reason: str


def recommend_expert(
    phase: str,
    *,
    raw_tokens: int,
    primary_agent: str = "claude",
    consecutive_failures: int = 0,
    high_risk: bool = False,
) -> ExpertRecommendation:
    """Compute U-shaped expert routing (`high -> fast -> high` cross-family) with cascade escalation."""
    ph = phase.strip().lower()
    if ph not in VALID_PHASES:
        raise ValueError(f"Unknown phase {phase!r}. Valid phases: {', '.join(VALID_PHASES)}")

    if raw_tokens < SMALL_SLICE_TOKEN_THRESHOLD and not high_risk and consecutive_failures == 0:
        return ExpertRecommendation(
            phase=ph,
            tier="mid",
            agent=primary_agent,
            role="single_pass",
            cross_family=False,
            single_pass=True,
            reason=f"small slice ({raw_tokens} < {SMALL_SLICE_TOKEN_THRESHOLD} tok): single-pass beats 3-tier handoff",
        )

    spec = PHASE_EXPERT_DEFAULTS[ph]
    tier = str(spec["tier"])
    role = str(spec["role"])
    cross = bool(spec["cross_family"])
    agent = _cross_family_agent(primary_agent) if cross else primary_agent
    reason = f"u-curve {ph} ({role})"

    if high_risk and ph == "sustain" and tier == "fast":
        tier = "mid"
        reason = "high-risk slice: sustain floor raised fast -> mid"

    if consecutive_failures >= 2 and tier != "high":
        tier = "high"
        role = "escalated_debugger"
        reason = f"FrugalGPT cascade: {consecutive_failures} consecutive failures -> escalate to high"
    elif consecutive_failures == 1 and tier == "fast":
        tier = "mid"
        reason = "1 failure on fast worker -> escalate fast -> mid"

    return ExpertRecommendation(
        phase=ph,
        tier=tier,
        agent=agent,
        role=role,
        cross_family=cross,
        single_pass=False,
        reason=reason,
    )


def _validate_band(band: str) -> str:
    key = band.strip().upper()
    if key not in SE_BIN_KEYS:
        raise ValueError(f"Unknown SE band {band!r}. Valid 12 bands: {', '.join(SE_BIN_KEYS)}")
    return key


def _clamp_gain(gain: float) -> float:
    return round(max(0.0, min(2.0, float(gain))), 3)


def _estimate_tokens(text: str) -> int:
    return max(1, round(len(text.encode("utf-8")) / 4.0)) if text else 0


@dataclass
class KnobState:
    """Mutable live knob deck for one node/session."""

    eq_gains: dict[str, float] = field(default_factory=lambda: {b: 1.0 for b in SE_BIN_KEYS})
    sidechain_keys: tuple[str, ...] = ()
    focus_ids: tuple[str, ...] = ()
    hydrated_ids: tuple[str, ...] = ()
    phase: str = "sustain"
    tier: str = "fast"

    def build_rack(
        self,
        base_rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
    ) -> dict[str, BandCompressorSpec]:
        """Compile current 12-band EQ gains into a multiband compressor rack for `compress_skeleton`."""
        out: dict[str, BandCompressorSpec] = {}
        for band in SE_BIN_KEYS:
            base = base_rack.get(band, BandCompressorSpec(4_000, 3.0, 12_000))
            gain = _clamp_gain(self.eq_gains.get(band, 1.0))
            if gain <= 0.05:
                # Muted band: hard-limit to address-only ceiling
                out[band] = BandCompressorSpec(
                    threshold_tokens=1,
                    ratio=16.0,
                    ceiling_tokens=1,
                )
            else:
                # Scale threshold & ceiling by gain; boosting >= 1.5 relaxes ratio <= 1.10 so mid/low tiers open full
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "eq_gains": dict(self.eq_gains),
            "sidechain_keys": list(self.sidechain_keys),
            "focus_ids": list(self.focus_ids),
            "hydrated_ids": list(self.hydrated_ids),
            "phase": self.phase,
            "tier": self.tier,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "KnobState":
        gains = {b: 1.0 for b in SE_BIN_KEYS}
        for k, v in dict(data.get("eq_gains", {})).items():
            if k in gains:
                gains[k] = _clamp_gain(float(v))
        phase = str(data.get("phase", "sustain"))
        if phase not in VALID_PHASES:
            phase = "sustain"
        tier = str(data.get("tier", PHASE_EXPERT_DEFAULTS[phase]["tier"]))
        if tier not in VALID_TIERS:
            tier = "fast"
        return cls(
            eq_gains=gains,
            sidechain_keys=tuple(data.get("sidechain_keys", ())),
            focus_ids=tuple(data.get("focus_ids", ())),
            hydrated_ids=tuple(data.get("hydrated_ids", ())),
            phase=phase,
            tier=tier,
        )


@dataclass(frozen=True)
class KnobEvent:
    """One recorded knob adjustment or session outcome (strictly metadata, zero source text)."""

    ts: float
    session_id: str
    actor: str                    # "agent" | "human" | "auto"
    agent: str                    # "claude" | "ag" | "ag-sdk" | "human"
    knob: str                     # "eq_gain" | "mute_band" | "boost_band" | "phase" | "tier" | "escalate" | "sidechain_duck" | "clear_sidechain" | "hydrate" | "visual_cue" | "problem" | "outcome"
    target: str                   # band name, phase/tier name, event_id(s), or outcome status
    before: Any
    after: Any
    phase: str
    raw_tokens: int
    tokens_before: int
    tokens_after: int
    delta_tokens: int
    compression_ratio: float
    tier: str = "high"            # "high" | "mid" | "fast"
    compute_units: float = 0.0    # tokens_after * TIER_WEIGHTS[tier] (naive uncached)
    prefix_intact: bool = True    # True = tail-only KV cache hit; False = prefix bust / cache write
    cached_compute_units: float = 0.0  # cache-aware compute units (0.10x cached prefix + 1.0x delta vs 1.25x bust)
    band_affected: str = ""
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "KnobEvent":
        tier = str(d.get("tier", "high"))
        if tier not in VALID_TIERS:
            tier = "high"
        tok_after = int(d.get("tokens_after", 0))
        cu = d.get("compute_units")
        compute_units = float(cu) if cu is not None else round(tok_after * TIER_WEIGHTS[tier], 1)
        prefix_intact = bool(d.get("prefix_intact", True))
        ccu = d.get("cached_compute_units")
        cached_compute_units = float(ccu) if ccu is not None else compute_units
        return cls(
            ts=float(d["ts"]),
            session_id=str(d["session_id"]),
            actor=str(d.get("actor", "agent")),
            agent=str(d.get("agent", "claude")),
            knob=str(d["knob"]),
            target=str(d.get("target", "")),
            before=d.get("before"),
            after=d.get("after"),
            phase=str(d.get("phase", "sustain")),
            raw_tokens=int(d.get("raw_tokens", 0)),
            tokens_before=int(d.get("tokens_before", 0)),
            tokens_after=tok_after,
            delta_tokens=int(d.get("delta_tokens", 0)),
            compression_ratio=float(d.get("compression_ratio", 1.0)),
            tier=tier,
            compute_units=compute_units,
            prefix_intact=prefix_intact,
            cached_compute_units=cached_compute_units,
            band_affected=str(d.get("band_affected", "")),
            reason=str(d.get("reason", "")),
        )


def append_telemetry(log_path: Path, event: KnobEvent) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(log_path.parent, 0o700)
    except OSError:
        pass
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event.to_dict(), sort_keys=True) + "\n")


def load_telemetry(log_path: Path) -> list[KnobEvent]:
    if not log_path.is_file():
        return []
    events: list[KnobEvent] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw:
            continue
        events.append(KnobEvent.from_dict(json.loads(raw)))
    return events


class KnobSession:
    """Interactive agent/human knob controller bound to a file slice + telemetry log."""

    def __init__(
        self,
        session_id: str,
        repo_root: Path,
        files: Sequence[str],
        *,
        agent: str = "claude",
        actor: str = "agent",
        tier: str | None = None,
        problem: str = "",
        log_path: Path | None = None,
        state: KnobState | None = None,
        on_event: Callable[[KnobEvent], None] | None = None,
    ) -> None:
        self.session_id = _validate_session_id(session_id)
        self.repo_root = repo_root.resolve()
        self.agent = agent
        self.actor = actor
        self.problem = problem.strip()
        self.log_path = (log_path or (self.repo_root / DEFAULT_LOG_REL)).resolve()
        self.state = state or KnobState()
        self.on_event = on_event
        if tier is not None:
            self.state.tier = _validate_tier(tier)

        self.sources: dict[str, str] = {}
        self.events: list[SkeletonEvent] = []
        self.event_by_id: dict[str, SkeletonEvent] = {}
        seen: set[str] = set()
        for rel in files:
            norm, p = _confined_repo_file(self.repo_root, rel)
            if _is_sensitive_file(p):
                raise ValueError(f"{rel!r} is a sensitive file and cannot be loaded.")
            if norm in seen or not p.is_file() or p.suffix.lower() not in _SUPPORTED_SUFFIXES:
                continue
            if p.stat().st_size > MAX_SOURCE_BYTES:
                raise ValueError(f"{rel!r} exceeds the {MAX_SOURCE_BYTES:,}-byte per-file limit.")
            seen.add(norm)
            txt = p.read_text(encoding="utf-8", errors="replace")
            self.sources[norm] = txt
            self.events.extend(extract_file_skeleton(txt, norm))
        for ev in self.events:
            self.event_by_id[ev.event_id] = ev
        self.call_edges = extract_call_edges(self.events, self.sources)

        self._last_comp: CompressedSkeleton | None = None
        self._last_text: str = ""
        self._last_prefix_sha: str = ""
        self._last_tokens: int = 0
        self.gate_passed: bool | None = None
        self.retry_count: int = 0
        self.render()

    @property
    def raw_tokens(self) -> int:
        if self._last_comp is not None:
            return int(self._last_comp.raw_total_tokens)
        return sum(_estimate_tokens(t) for t in self.sources.values())

    @property
    def current_tokens(self) -> int:
        return self._last_tokens

    @property
    def current_ratio(self) -> float:
        raw = self.raw_tokens
        return round(raw / max(1, self._last_tokens), 2) if raw else 1.0

    def render(self) -> tuple[CompressedSkeleton | None, str]:
        """Re-compress the slice using the current live `KnobState` (protecting 1-hop call neighbors)."""
        if not self.events:
            self._last_comp = None
            self._last_text = ""
            self._last_tokens = self.raw_tokens
            return None, ""
        nb: set[str] = set()
        for kid in self.state.sidechain_keys:
            nb.update(self.call_edges.get(kid, ()))
        comp = compress_skeleton(
            self.events,
            rack=self.state.build_rack(),
            sidechain_key_ids=self.state.sidechain_keys,
            focus_ids=self.state.focus_ids,
            neighbor_ids=tuple(sorted(nb)),
        )
        txt = render_skeleton(comp, self.sources)
        self._last_comp = comp
        self._last_text = txt
        self._last_prefix_sha = hashlib.sha256(txt.encode("utf-8")).hexdigest()[:16]
        self._last_tokens = _estimate_tokens(txt)
        return comp, txt

    def _record(
        self,
        *,
        knob: str,
        target: str,
        before: Any,
        after: Any,
        tokens_before: int,
        tokens_after: int,
        band_affected: str = "",
        reason: str = "",
        actor: str | None = None,
        agent: str | None = None,
        prefix_intact: bool = True,
    ) -> KnobEvent:
        raw = self.raw_tokens
        tier = self.state.tier if self.state.tier in VALID_TIERS else "high"
        weight = TIER_WEIGHTS[tier]
        if knob in ("outcome", "problem", "gate"):
            cu = 0.0
            ccu = 0.0
        else:
            cu = round(tokens_after * weight, 1)
            if prefix_intact:
                delta_added = max(0, tokens_after - tokens_before)
                ccu = round((tokens_before * CACHE_READ_WEIGHT + delta_added * 1.0) * weight, 1)
            else:
                ccu = round(tokens_after * CACHE_WRITE_WEIGHT * weight, 1)
        ev = KnobEvent(
            ts=time.time(),
            session_id=self.session_id,
            actor=actor or self.actor,
            agent=agent or self.agent,
            knob=knob,
            target=target,
            before=before,
            after=after,
            phase=self.state.phase,
            raw_tokens=raw,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            delta_tokens=tokens_after - tokens_before,
            compression_ratio=round(raw / max(1, tokens_after), 2) if raw else 1.0,
            tier=tier,
            compute_units=cu,
            prefix_intact=prefix_intact,
            cached_compute_units=ccu,
            band_affected=band_affected,
            reason=reason,
        )
        append_telemetry(self.log_path, ev)
        if self.on_event is not None:
            self.on_event(ev)
        return ev

    def set_eq(self, band: str, gain: float, *, reason: str = "", actor: str | None = None) -> KnobEvent:
        key = _validate_band(band)
        old_gain = self.state.eq_gains.get(key, 1.0)
        new_gain = _clamp_gain(gain)
        # Anti-reward-hacking floor: cannot mute UNIT or CONTRACT below 0.2 during release review.
        note = reason
        if self.state.phase == "release" and key in _RELEASE_FLOOR_BANDS and new_gain < _RELEASE_MIN_GAIN:
            new_gain = _RELEASE_MIN_GAIN
            floor_msg = f"clamped to release floor {_RELEASE_MIN_GAIN}"
            note = f"{reason} ({floor_msg})" if reason else floor_msg
        tok_before = self.current_tokens
        prev_sha = self._last_prefix_sha
        self.state.eq_gains[key] = new_gain
        self.render()
        knob_name = "mute_band" if new_gain <= 0.05 else "boost_band" if new_gain >= 1.25 else "eq_gain"
        return self._record(
            knob=knob_name,
            target=key,
            before=old_gain,
            after=new_gain,
            tokens_before=tok_before,
            tokens_after=self.current_tokens,
            band_affected=key,
            reason=note,
            actor=actor,
            prefix_intact=(self._last_prefix_sha == prev_sha),
        )

    def mute_band(self, band: str, *, reason: str = "") -> KnobEvent:
        return self.set_eq(band, 0.0, reason=reason)

    def boost_band(self, band: str, gain: float = 1.5, *, reason: str = "") -> KnobEvent:
        return self.set_eq(band, max(1.25, gain), reason=reason)

    def set_tier(self, tier: str, *, reason: str = "", actor: str | None = None, agent: str | None = None) -> KnobEvent:
        """Explicitly shift expert compute tier (`high` | `mid` | `fast`)."""
        new_tier = _validate_tier(tier)
        old_tier = self.state.tier
        tok = self.current_tokens
        self.state.tier = new_tier
        return self._record(
            knob="tier",
            target=new_tier,
            before=old_tier,
            after=new_tier,
            tokens_before=tok,
            tokens_after=tok,
            reason=reason or f"tier_shift:{old_tier}->{new_tier}",
            actor=actor,
            agent=agent,
        )

    def set_phase(
        self,
        phase: str,
        *,
        envelope_name: str = "two_stroke_feature",
        auto_route_tier: bool = True,
        risk_aware: bool = False,
        reason: str = "",
        actor: str | None = None,
    ) -> KnobEvent:
        ph = phase.strip().lower()
        if ph not in VALID_PHASES:
            raise ValueError(f"Unknown phase {phase!r}. Valid phases: {', '.join(VALID_PHASES)}")
        old_phase = self.state.phase
        tok_before = self.current_tokens
        curves = PRESET_ENVELOPES.get(envelope_name, PRESET_ENVELOPES["two_stroke_feature"])
        step = evaluate_lifetime_envelope(curves, (PHASE_T[ph],))[0]
        self.state.phase = ph
        active_agent = self.agent
        rec_note = ""
        if auto_route_tier:
            high_risk = (self.assess_risk().risk_tier != "low") if risk_aware else False
            rec = recommend_expert(
                ph,
                raw_tokens=self.raw_tokens,
                primary_agent=self.agent,
                consecutive_failures=self.retry_count,
                high_risk=high_risk,
            )
            self.state.tier = rec.tier
            active_agent = rec.agent
            rec_note = f" | expert={rec.agent}:{rec.tier} ({rec.role})"
        for band, val in step.gains.items():
            if band in self.state.eq_gains:
                g = _clamp_gain(val)
                if ph == "release" and band in _RELEASE_FLOOR_BANDS and g < _RELEASE_MIN_GAIN:
                    g = _RELEASE_MIN_GAIN
                self.state.eq_gains[band] = g
        self.render()
        base_reason = reason or f"envelope:{envelope_name}"
        return self._record(
            knob="phase",
            target=ph,
            before=old_phase,
            after=ph,
            tokens_before=tok_before,
            tokens_after=self.current_tokens,
            band_affected="ALL",
            reason=f"{base_reason}{rec_note}",
            actor=actor,
            agent=active_agent,
            prefix_intact=False,
        )

    def escalate(
        self,
        failure_key_ids: Sequence[str],
        *,
        reason: str = "fast worker failed check",
        target_tier: str = "high",
        actor: str = "auto",
    ) -> KnobEvent:
        """FrugalGPT sidechain cascade: duck everything except failing key and escalate tier up."""
        old_tier = self.state.tier
        new_tier = _validate_tier(target_tier)
        tok_before = self.current_tokens
        self.state.tier = new_tier
        if failure_key_ids:
            self.state.sidechain_keys = tuple(failure_key_ids)
        self.render()
        first_band = (
            self.event_by_id[failure_key_ids[0]].band
            if failure_key_ids and failure_key_ids[0] in self.event_by_id
            else ""
        )
        return self._record(
            knob="escalate",
            target=",".join(failure_key_ids) or new_tier,
            before=old_tier,
            after=new_tier,
            tokens_before=tok_before,
            tokens_after=self.current_tokens,
            band_affected=first_band,
            reason=f"cascade {old_tier}->{new_tier}: {reason}",
            actor=actor,
            prefix_intact=False,
        )

    def sidechain_duck(self, key_ids: Sequence[str], *, reason: str = "", actor: str | None = None) -> KnobEvent:
        old_keys = list(self.state.sidechain_keys)
        new_keys = tuple(key_ids)
        tok_before = self.current_tokens
        prev_sha = self._last_prefix_sha
        self.state.sidechain_keys = new_keys
        self.render()
        first_band = self.event_by_id[new_keys[0]].band if new_keys and new_keys[0] in self.event_by_id else ""
        return self._record(
            knob="sidechain_duck",
            target=",".join(new_keys),
            before=old_keys,
            after=list(new_keys),
            tokens_before=tok_before,
            tokens_after=self.current_tokens,
            band_affected=first_band,
            reason=reason,
            actor=actor,
            prefix_intact=(self._last_prefix_sha == prev_sha),
        )

    def clear_sidechain(self, *, reason: str = "", actor: str | None = None) -> KnobEvent:
        old_keys = list(self.state.sidechain_keys)
        tok_before = self.current_tokens
        prev_sha = self._last_prefix_sha
        self.state.sidechain_keys = ()
        self.render()
        return self._record(
            knob="clear_sidechain",
            target="sidechain",
            before=old_keys,
            after=[],
            tokens_before=tok_before,
            tokens_after=self.current_tokens,
            reason=reason,
            actor=actor,
            prefix_intact=(self._last_prefix_sha == prev_sha),
        )

    def assess_risk(self, *, diff_add_text: str = "", ringing: bool | None = None) -> ReworkRiskReport:
        """Compute live zero-LLM 12-pole universal rework risk for the active file slice."""
        is_ringing = (self.retry_count >= 1) if ringing is None else bool(ringing)
        return assess_slice_rework_risk(self.sources, diff_add_text=diff_add_text, ringing=is_ringing)

    def apply_risk_preset(
        self,
        preset: str = "auto",
        *,
        key_ids: Sequence[str] = (),
        diff_add_text: str = "",
        ringing: bool | None = None,
        reason: str = "",
        actor: str | None = None,
    ) -> tuple[ReworkRiskReport, KnobEvent]:
        """Apply a rework-adaptive knob preset (`auto` | `lean_pocket` | `seam_shield` |
        `decompressed_focus` | `surgical_duck`) driven by 12-pole rework risk."""
        risk = self.assess_risk(diff_add_text=diff_add_text, ringing=ringing)
        chosen_name = risk.recommended_preset if preset == "auto" else preset.strip().lower()
        if chosen_name not in REWORK_KNOB_PRESETS:
            raise ValueError(
                f"Unknown risk preset {preset!r}. Valid presets: auto, {', '.join(REWORK_KNOB_PRESETS)}"
            )
        spec = REWORK_KNOB_PRESETS[chosen_name]
        old_gains = dict(self.state.eq_gains)
        tok_before = self.current_tokens
        prev_sha = self._last_prefix_sha

        for band, g in spec.eq_gains.items():
            val = _clamp_gain(g)
            if self.state.phase == "release" and band in _RELEASE_FLOOR_BANDS and val < _RELEASE_MIN_GAIN:
                val = _RELEASE_MIN_GAIN
            self.state.eq_gains[band] = val

        if self.state.phase == "sustain":
            self.state.tier = spec.sustain_tier
        elif risk.risk_tier == "high" and self.state.tier == "fast":
            self.state.tier = "mid"

        if spec.use_sidechain:
            if key_ids:
                self.state.sidechain_keys = tuple(key_ids)
            elif self.events and not self.state.sidechain_keys:
                code_evs = [e for e in self.events if not e.path.lower().endswith(".md")]
                pool = code_evs or self.events
                top_ev = max(pool, key=lambda e: (e.novelty_crest, e.raw_tokens))
                self.state.sidechain_keys = (top_ev.event_id,)
        else:
            if key_ids:
                self.state.focus_ids = tuple(key_ids)

        self.render()
        auto_note = (
            f"risk={risk.risk_tier} (R={risk.rework_ratio:.2f}, P_rew={risk.est_rework_prob*100:.0f}%) "
            f"-> {spec.name} [{spec.philosophy}]"
        )
        ev = self._record(
            knob="risk_preset",
            target=spec.name,
            before={"tier": risk.risk_tier, "R": risk.rework_ratio, "eq_mean": round(sum(old_gains.values()) / max(1, len(old_gains)), 2)},
            after={"preset": spec.name, "tier": self.state.tier, "sidechain": len(self.state.sidechain_keys)},
            tokens_before=tok_before,
            tokens_after=self.current_tokens,
            band_affected="ALL",
            reason=f"{reason} ({auto_note})" if reason else auto_note,
            actor=actor or ("auto" if preset == "auto" else self.actor),
            prefix_intact=(self._last_prefix_sha == prev_sha),
        )
        return risk, ev

    def run_gate(
        self,
        command: Sequence[str],
        *,
        cwd: Path | None = None,
        timeout: float = DEFAULT_GATE_TIMEOUT,
    ) -> tuple[bool, KnobEvent]:
        """Execute a real local mechanical gate (e.g. pytest) and log its verdict (anti-reward-hacking)."""
        argv = [str(c) for c in command if str(c)]
        if not argv:
            raise ValueError("Gate command must be a non-empty argv sequence.")
        cmd_str = " ".join(argv)
        try:
            proc = subprocess.run(
                argv,
                cwd=cwd or self.repo_root,
                text=True,
                capture_output=True,
                timeout=timeout,
            )
            passed = proc.returncode == 0
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            passed = False
            rc = -1
        self.gate_passed = passed
        if not passed:
            self.retry_count += 1
        ev = self._record(
            knob="gate",
            target="passed" if passed else "failed",
            before=cmd_str,
            after={"passed": passed, "returncode": rc, "retry_count": self.retry_count},
            tokens_before=self.current_tokens,
            tokens_after=self.current_tokens,
            reason=f"gate {'PASSED' if passed else 'FAILED'} (rc={rc}): {cmd_str}",
            actor="auto",
            prefix_intact=True,
        )
        return passed, ev

    def hydrate(self, event_ids: Sequence[str], *, reason: str = "", actor: str | None = None) -> tuple[list[HydratedSpan], list[KnobEvent]]:
        """Pull lossless raw source spans and log each hydration as a band over-compression signal."""
        spans = hydrate_spans(self.events, self.sources, event_ids)
        logged: list[KnobEvent] = []
        running_tokens = self.current_tokens
        seen_hyd = list(self.state.hydrated_ids)
        for sp in spans:
            if sp.event_id not in seen_hyd:
                seen_hyd.append(sp.event_id)
            ev_obj = self.event_by_id.get(sp.event_id)
            band = ev_obj.band if ev_obj else ""
            added = int(sp.tokens)
            logged.append(
                self._record(
                    knob="hydrate",
                    target=sp.event_id,
                    before="stub/addr",
                    after="full_hydrated",
                    tokens_before=running_tokens,
                    tokens_after=running_tokens + added,
                    band_affected=band,
                    reason=reason or "hydration_pull",
                    actor=actor,
                )
            )
            running_tokens += added
        self.state.hydrated_ids = tuple(seen_hyd)
        self._last_tokens = running_tokens
        return spans, logged

    def visual_cue(
        self,
        source_bins: Sequence[str],
        event_ids: Sequence[str],
        *,
        gesture: str = "focus_only",
        intuition: str = "",
    ) -> KnobEvent:
        """Apply a bias-free positional visual cue (Note 08 §3a) with zero prose hypothesis."""
        old_keys = list(self.state.sidechain_keys)
        new_keys = tuple(event_ids)
        tok_before = self.current_tokens
        self.state.sidechain_keys = new_keys
        self.render()
        band = (
            self.event_by_id[new_keys[0]].band
            if new_keys and new_keys[0] in self.event_by_id
            else (source_bins[0].split(":", 1)[0].upper() if source_bins else "")
        )
        reason_str = f"visual_cue:{gesture}"
        if intuition.strip():
            reason_str = f"{reason_str} | {intuition.strip()}"
        return self._record(
            knob="visual_cue",
            target=",".join(new_keys) or ",".join(source_bins),
            before=old_keys,
            after=list(new_keys),
            tokens_before=tok_before,
            tokens_after=self.current_tokens,
            band_affected=band,
            reason=reason_str,
            actor="human",
        )

    def record_problem(self, problem: str, *, actor: str | None = None) -> KnobEvent:
        """Record what problem this session is solving (for sortable post-hoc review)."""
        self.problem = problem.strip()
        return self._record(
            knob="problem",
            target=self.problem,
            before="",
            after=self.problem,
            tokens_before=self.current_tokens,
            tokens_after=self.current_tokens,
            reason="problem_statement",
            actor=actor or "human",
        )

    def record_outcome(
        self,
        status: str,
        *,
        note: str = "",
        problem: str = "",
        solution: str = "",
        intuition: str = "",
        gate_passed: bool | None = None,
        retry_count: int | None = None,
    ) -> KnobEvent:
        """Record final outcome plus crisp problem/solution/intuition and mechanical gate verdict."""
        prob = problem.strip() or self.problem
        sol = solution.strip() or note.strip()
        gp = self.gate_passed if gate_passed is None else bool(gate_passed)
        rc = self.retry_count if retry_count is None else int(retry_count)
        payload = {
            "status": status,
            "problem": prob,
            "solution": sol,
            "intuition": intuition.strip(),
            "gate_passed": gp,
            "retry_count": rc,
        }
        return self._record(
            knob="outcome",
            target=status,
            before=prob,
            after=payload,
            tokens_before=self.current_tokens,
            tokens_after=self.current_tokens,
            reason=sol,
        )


# --------------------------------------------------------- Optimization Pattern Analyzer


@dataclass(frozen=True)
class BandKnobStats:
    band: str
    moves: int
    mean_gain: float | None
    mute_count: int
    boost_count: int
    hydration_misses: int
    net_delta_tokens: int
    suggestion: str               # "tighten_default" | "loosen_default" | "keep_default"


@dataclass(frozen=True)
class TrajectoryPattern:
    sequence: tuple[str, ...]
    count: int
    done_count: int
    error_count: int
    avg_net_delta_tokens: float
    avg_final_ratio: float


@dataclass(frozen=True)
class HarnessKnobStats:
    agent: str
    sessions: int
    moves: int
    hydrations: int
    hydration_rate: float
    net_delta_tokens: int
    avg_compression_ratio: float


@dataclass(frozen=True)
class StrategyStats:
    """Empirical comparison across expert-routing strategies (`u_curve` vs `all_high` vs `all_fast` vs `mixed`)."""

    strategy: str
    sessions: int
    done_count: int
    escalations: int
    avg_compute_units: float
    avg_final_ratio: float
    cross_family_reviews: int


@dataclass(frozen=True)
class SessionSummary:
    """Sortable problem/solution/intuition card for one completed or active session."""

    session_id: str
    agent: str
    status: str                   # "done" | "error" | "waiting_input" | "open"
    strategy: str                 # "u_curve" | "all_high" | "all_fast" | "mixed"
    problem: str
    solution: str
    human_intuition: str
    started_ts: float
    ended_ts: float
    raw_tokens: int
    final_tokens: int
    tokens_saved: int
    final_ratio: float
    total_compute_units: float
    cached_compute_units: float
    move_count: int
    human_cues: int
    hydration_misses: int
    escalations: int
    retry_count: int
    prefix_busts: int
    cache_hits: int
    gate_passed: bool | None
    verified_done: bool
    over_compression_tax: bool
    cross_family_review: bool
    tiers_used: tuple[str, ...]
    trajectory: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _classify_strategy(tiers_seq: Sequence[str], phases_seq: Sequence[str]) -> str:
    unique_tiers = set(tiers_seq)
    if not unique_tiers:
        return "mixed"
    if unique_tiers == {"high"}:
        return "all_high"
    if unique_tiers == {"fast"}:
        return "all_fast"
    # Detect U-shaped curve: uses high in attack or release AND fast/mid in sustain
    has_high_edge = any(
        t == "high" and p in ("attack", "release")
        for t, p in zip(tiers_seq, phases_seq)
    )
    has_lower_middle = any(
        t in ("fast", "mid") and p in ("sustain", "decay")
        for t, p in zip(tiers_seq, phases_seq)
    )
    if has_high_edge and has_lower_middle:
        return "u_curve"
    return "mixed"


def summarize_sessions(events: Sequence[KnobEvent]) -> list[SessionSummary]:
    """Build one sortable problem/solution/human-intuition card per session."""
    by_sid: dict[str, list[KnobEvent]] = defaultdict(list)
    for ev in sorted(events, key=lambda x: x.ts):
        by_sid[ev.session_id].append(ev)

    cards: list[SessionSummary] = []
    for sid, evs in by_sid.items():
        problem = ""
        solution = ""
        intuition_notes: list[str] = []
        status = "open"
        agent = evs[0].agent
        raw_tokens = 0
        final_tokens = 0
        final_ratio = 1.0
        total_cu = 0.0
        cached_cu = 0.0
        move_count = 0
        human_cues = 0
        hyd_misses = 0
        escalations = 0
        retry_count = 0
        prefix_busts = 0
        cache_hits = 0
        gate_passed: bool | None = None
        traj: list[str] = []
        tiers_seq: list[str] = []
        phases_seq: list[str] = []
        agents_seen: set[str] = set()

        for e in evs:
            if e.raw_tokens > raw_tokens:
                raw_tokens = e.raw_tokens
            if e.knob == "problem":
                problem = str(e.target or e.after or "").strip()
                continue
            if e.knob == "gate":
                if isinstance(e.after, Mapping):
                    gate_passed = bool(e.after.get("passed"))
                    retry_count = max(retry_count, int(e.after.get("retry_count", 0)))
                else:
                    gate_passed = e.target == "passed"
                    if not gate_passed:
                        retry_count += 1
                continue
            if e.knob == "outcome":
                status = str(e.target or "done")
                if isinstance(e.after, Mapping):
                    if e.after.get("problem"):
                        problem = str(e.after["problem"]).strip()
                    if e.after.get("solution"):
                        solution = str(e.after["solution"]).strip()
                    if e.after.get("intuition"):
                        intuition_notes.append(str(e.after["intuition"]).strip())
                    if e.after.get("gate_passed") is not None:
                        gate_passed = bool(e.after["gate_passed"])
                    if e.after.get("retry_count") is not None:
                        retry_count = max(retry_count, int(e.after["retry_count"]))
                elif e.reason:
                    solution = e.reason.strip()
                continue

            # Regular knob move
            move_count += 1
            final_tokens = e.tokens_after
            final_ratio = e.compression_ratio
            total_cu += e.compute_units
            cached_cu += e.cached_compute_units
            if e.prefix_intact:
                cache_hits += 1
            else:
                prefix_busts += 1
            traj.append(_step_signature(e))
            tiers_seq.append(e.tier)
            phases_seq.append(e.phase)
            if e.agent and e.actor != "human":
                agents_seen.add(e.agent)
            if e.knob == "hydrate":
                hyd_misses += 1
            if e.knob == "escalate":
                escalations += 1
            if e.actor == "human" or e.knob == "visual_cue":
                human_cues += 1
                if e.knob == "visual_cue":
                    cue_note = f"cued {e.target}" + (f" ({e.reason})" if e.reason else "")
                    intuition_notes.append(cue_note)
                elif e.reason:
                    intuition_notes.append(e.reason)

        tokens_saved = max(0, raw_tokens - final_tokens) if raw_tokens else 0
        cross_family = len(agents_seen) >= 2
        strategy = _classify_strategy(tiers_seq, phases_seq)
        verified_done = status == "done" and gate_passed is True
        # Flag over-compression tax when retries/escalations/hydrations + prefix churn cost >= 65% of raw slice
        churn_signal = escalations > 0 or hyd_misses >= 3 or retry_count >= 2 or prefix_busts >= 4
        over_tax = bool(raw_tokens > 0 and churn_signal and cached_cu >= raw_tokens * 0.65)
        cards.append(
            SessionSummary(
                session_id=sid,
                agent=agent,
                status=status,
                strategy=strategy,
                problem=problem or "(unrecorded problem)",
                solution=solution or "(in progress)",
                human_intuition="; ".join(dict.fromkeys(n for n in intuition_notes if n)),
                started_ts=evs[0].ts,
                ended_ts=evs[-1].ts,
                raw_tokens=raw_tokens,
                final_tokens=final_tokens,
                tokens_saved=tokens_saved,
                final_ratio=final_ratio,
                total_compute_units=round(total_cu, 1),
                cached_compute_units=round(cached_cu, 1),
                move_count=move_count,
                human_cues=human_cues,
                hydration_misses=hyd_misses,
                escalations=escalations,
                retry_count=retry_count,
                prefix_busts=prefix_busts,
                cache_hits=cache_hits,
                gate_passed=gate_passed,
                verified_done=verified_done,
                over_compression_tax=over_tax,
                cross_family_review=cross_family,
                tiers_used=tuple(dict.fromkeys(tiers_seq)),
                trajectory=tuple(traj),
            )
        )
    return cards


def sort_sessions(
    events: Sequence[KnobEvent],
    *,
    sort_by: str = "saved",
    descending: bool = True,
    status: str | None = None,
    agent: str | None = None,
    only_human: bool = False,
    limit: int | None = None,
) -> list[SessionSummary]:
    """Filter and sort session records so humans can revisit what worked best and why."""
    key_name = sort_by.strip().lower()
    if key_name not in VALID_SORT_KEYS:
        raise ValueError(f"Unknown sort key {sort_by!r}. Valid sort keys: {', '.join(VALID_SORT_KEYS)}")

    cards = summarize_sessions(events)
    if status:
        cards = [c for c in cards if c.status == status]
    if agent:
        cards = [c for c in cards if c.agent == agent]
    if only_human:
        cards = [c for c in cards if c.human_cues > 0 or bool(c.human_intuition)]

    key_fns = {
        "saved": lambda c: (c.tokens_saved, c.final_ratio, c.ended_ts),
        "ratio": lambda c: (c.final_ratio, c.tokens_saved, c.ended_ts),
        "compute": lambda c: (c.cached_compute_units, c.total_compute_units, c.ended_ts),
        "intuition": lambda c: (1 if c.human_intuition else 0, c.human_cues, c.final_ratio, c.tokens_saved),
        "hydrations": lambda c: (c.hydration_misses, c.move_count, c.ended_ts),
        "moves": lambda c: (c.move_count, c.final_ratio, c.ended_ts),
        "recent": lambda c: (c.ended_ts, c.tokens_saved),
    }
    cards.sort(key=key_fns[key_name], reverse=descending)
    return cards[:limit] if limit is not None else cards


def render_session_leaderboard(
    records: Sequence[SessionSummary],
    *,
    sort_by: str = "saved",
) -> str:
    """Render sortable Problem / Solution / Human-Intuition cards for revisiting what worked best."""
    lines = [f"=== PRISM PROBLEM / SOLUTION REVIEW (sorted by: {sort_by}, n={len(records)}) ==="]
    if not records:
        lines.append("  (no matching sessions recorded yet)")
        return "\n".join(lines)
    for rank, r in enumerate(records, start=1):
        human_tag = f"human_cues={r.human_cues}" if r.human_cues else "agent_only"
        x_tag = " xfam" if r.cross_family_review else ""
        gate_tag = " VERIFIED" if r.verified_done else (" GATE_FAIL" if r.gate_passed is False else "")
        tax_tag = " OVER_COMP_TAX!" if r.over_compression_tax else ""
        lines.append(
            f"\n#{rank:<2d} {r.session_id} [{r.agent} | {r.status}{gate_tag} | {r.strategy}{x_tag}{tax_tag}]  "
            f"{r.raw_tokens:,} -> {r.final_tokens:,} tok ({r.final_ratio:.2f}x, saved {r.tokens_saved:,}, "
            f"cu={r.cached_compute_units:,.1f}) | moves={r.move_count} hyd={r.hydration_misses} "
            f"esc={r.escalations} bust={r.prefix_busts} {human_tag}"
        )
        lines.append(f"    Problem:   {r.problem}")
        lines.append(f"    Solution:  {r.solution}")
        if r.human_intuition:
            lines.append(f"    Intuition: {r.human_intuition}")
        if r.trajectory:
            lines.append(f"    Knobs:     {' -> '.join(r.trajectory)}")
    return "\n".join(lines)


@dataclass(frozen=True)
class OptimizationReport:
    total_events: int
    total_sessions: int
    completed_sessions: int
    verified_sessions: int
    over_compression_tax_sessions: int
    total_prefix_busts: int
    total_cache_hits: int
    total_net_delta_tokens: int
    avg_final_compression_ratio: float
    band_stats: tuple[BandKnobStats, ...]
    top_trajectories: tuple[TrajectoryPattern, ...]
    by_agent: tuple[HarnessKnobStats, ...]
    by_strategy: tuple[StrategyStats, ...]
    knob_counts: Mapping[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_events": self.total_events,
            "total_sessions": self.total_sessions,
            "completed_sessions": self.completed_sessions,
            "verified_sessions": self.verified_sessions,
            "over_compression_tax_sessions": self.over_compression_tax_sessions,
            "total_prefix_busts": self.total_prefix_busts,
            "total_cache_hits": self.total_cache_hits,
            "total_net_delta_tokens": self.total_net_delta_tokens,
            "avg_final_compression_ratio": self.avg_final_compression_ratio,
            "band_stats": [asdict(b) for b in self.band_stats],
            "top_trajectories": [asdict(t) for t in self.top_trajectories],
            "by_agent": [asdict(a) for a in self.by_agent],
            "by_strategy": [asdict(s) for s in self.by_strategy],
            "knob_counts": dict(self.knob_counts),
        }


def _step_signature(ev: KnobEvent) -> str:
    if ev.knob in ("mute_band", "boost_band", "eq_gain", "phase", "tier"):
        return f"{ev.knob}:{ev.target}"
    if ev.knob == "escalate":
        return f"escalate:{ev.after}"
    if ev.knob == "hydrate" and ev.band_affected:
        return f"hydrate:{ev.band_affected}"
    return ev.knob


def analyze_knob_telemetry(events: Sequence[KnobEvent]) -> OptimizationReport:
    """Mine knob telemetry to surface band tuning recommendations, winning trajectories, and harness patterns."""
    if not events:
        return OptimizationReport(
            total_events=0,
            total_sessions=0,
            completed_sessions=0,
            verified_sessions=0,
            over_compression_tax_sessions=0,
            total_prefix_busts=0,
            total_cache_hits=0,
            total_net_delta_tokens=0,
            avg_final_compression_ratio=1.0,
            band_stats=(),
            top_trajectories=(),
            by_agent=(),
            by_strategy=(),
            knob_counts={},
        )

    sessions: dict[str, list[KnobEvent]] = defaultdict(list)
    knob_counts: Counter[str] = Counter()

    # Per-band accumulators
    band_gains: dict[str, list[float]] = defaultdict(list)
    band_moves: Counter[str] = Counter()
    band_mutes: Counter[str] = Counter()
    band_boosts: Counter[str] = Counter()
    band_hyds: Counter[str] = Counter()
    band_deltas: Counter[str] = Counter()

    # Per-agent accumulators
    agent_sessions: dict[str, set[str]] = defaultdict(set)
    agent_moves: Counter[str] = Counter()
    agent_hyds: Counter[str] = Counter()
    agent_deltas: Counter[str] = Counter()
    agent_ratios: dict[str, list[float]] = defaultdict(list)

    for ev in sorted(events, key=lambda x: x.ts):
        sessions[ev.session_id].append(ev)
        knob_counts[ev.knob] += 1
        agent_sessions[ev.agent].add(ev.session_id)
        if ev.knob not in ("outcome", "problem", "gate"):
            agent_moves[ev.agent] += 1
            agent_deltas[ev.agent] += ev.delta_tokens
            if ev.compression_ratio > 0:
                agent_ratios[ev.agent].append(ev.compression_ratio)
        if ev.knob == "hydrate":
            agent_hyds[ev.agent] += 1

        b = ev.band_affected
        if b in SE_BIN_KEYS:
            band_moves[b] += 1
            band_deltas[b] += ev.delta_tokens
            if ev.knob in ("eq_gain", "mute_band", "boost_band") and isinstance(ev.after, (int, float)):
                g = float(ev.after)
                band_gains[b].append(g)
                if g <= 0.1:
                    band_mutes[b] += 1
                elif g >= 1.25:
                    band_boosts[b] += 1
            elif ev.knob == "hydrate":
                band_hyds[b] += 1

    # Compute per-band stats + data-driven tuning suggestions
    band_stats: list[BandKnobStats] = []
    for b in SE_BIN_KEYS:
        if band_moves[b] == 0:
            continue
        gains = band_gains[b]
        mean_g = round(sum(gains) / len(gains), 3) if gains else None
        mutes = band_mutes[b]
        boosts = band_boosts[b]
        hyds = band_hyds[b]
        if hyds >= 2 or (hyds >= 1 and hyds > mutes):
            suggestion = "loosen_default"
        elif mutes >= 2 and hyds == 0:
            suggestion = "tighten_default"
        elif mean_g is not None and mean_g <= 0.35 and hyds == 0:
            suggestion = "tighten_default"
        elif mean_g is not None and mean_g >= 1.3 and mutes == 0:
            suggestion = "loosen_default"
        else:
            suggestion = "keep_default"
        band_stats.append(
            BandKnobStats(
                band=b,
                moves=band_moves[b],
                mean_gain=mean_g,
                mute_count=mutes,
                boost_count=boosts,
                hydration_misses=hyds,
                net_delta_tokens=band_deltas[b],
                suggestion=suggestion,
            )
        )
    band_stats.sort(key=lambda x: (-x.hydration_misses, x.net_delta_tokens, x.band))

    # Mine 2-step & 3-step trajectories across sessions
    traj_counts: Counter[tuple[str, ...]] = Counter()
    traj_done: Counter[tuple[str, ...]] = Counter()
    traj_err: Counter[tuple[str, ...]] = Counter()
    traj_deltas: dict[tuple[str, ...], list[int]] = defaultdict(list)
    traj_ratios: dict[tuple[str, ...], list[float]] = defaultdict(list)

    completed_sessions = 0
    final_ratios: list[float] = []
    total_net_delta = 0

    for sid, evs in sessions.items():
        outcomes = [e.target for e in evs if e.knob == "outcome"]
        final_status = outcomes[-1] if outcomes else ""
        if final_status == "done":
            completed_sessions += 1
        non_out = [e for e in evs if e.knob not in ("outcome", "problem", "gate")]
        if not non_out:
            continue
        sess_delta = sum(e.delta_tokens for e in non_out)
        sess_ratio = non_out[-1].compression_ratio
        total_net_delta += sess_delta
        final_ratios.append(sess_ratio)

        sigs = [_step_signature(e) for e in non_out]
        seen_in_sess: set[tuple[str, ...]] = set()
        for width in (2, 3):
            for i in range(0, max(0, len(sigs) - width + 1)):
                gram = tuple(sigs[i : i + width])
                if gram in seen_in_sess:
                    continue
                seen_in_sess.add(gram)
                traj_counts[gram] += 1
                if final_status == "done":
                    traj_done[gram] += 1
                elif final_status in ("error", "waiting_input"):
                    traj_err[gram] += 1
                traj_deltas[gram].append(sess_delta)
                traj_ratios[gram].append(sess_ratio)

    top_trajs = sorted(
        (
            TrajectoryPattern(
                sequence=gram,
                count=cnt,
                done_count=traj_done[gram],
                error_count=traj_err[gram],
                avg_net_delta_tokens=round(sum(traj_deltas[gram]) / len(traj_deltas[gram]), 1),
                avg_final_ratio=round(sum(traj_ratios[gram]) / len(traj_ratios[gram]), 2),
            )
            for gram, cnt in traj_counts.items()
        ),
        key=lambda t: (-t.done_count, -t.count, t.avg_net_delta_tokens),
    )[:10]

    by_agent: list[HarnessKnobStats] = []
    for ag in sorted(agent_sessions.keys()):
        mv = agent_moves[ag]
        hy = agent_hyds[ag]
        ratios = agent_ratios[ag]
        by_agent.append(
            HarnessKnobStats(
                agent=ag,
                sessions=len(agent_sessions[ag]),
                moves=mv,
                hydrations=hy,
                hydration_rate=round(hy / max(1, mv), 3),
                net_delta_tokens=agent_deltas[ag],
                avg_compression_ratio=round(sum(ratios) / len(ratios), 2) if ratios else 1.0,
            )
        )

    # Group session summaries by expert-routing strategy (u_curve vs all_high vs all_fast vs mixed)
    all_cards = summarize_sessions(events)
    strat_buckets: dict[str, list[SessionSummary]] = defaultdict(list)
    for card in all_cards:
        strat_buckets[card.strategy].append(card)
    by_strategy: list[StrategyStats] = []
    for strat in sorted(strat_buckets.keys()):
        cards = strat_buckets[strat]
        by_strategy.append(
            StrategyStats(
                strategy=strat,
                sessions=len(cards),
                done_count=sum(1 for c in cards if c.status == "done"),
                escalations=sum(c.escalations for c in cards),
                avg_compute_units=round(sum(c.cached_compute_units for c in cards) / len(cards), 1),
                avg_final_ratio=round(sum(c.final_ratio for c in cards) / len(cards), 2),
                cross_family_reviews=sum(1 for c in cards if c.cross_family_review),
            )
        )

    return OptimizationReport(
        total_events=len(events),
        total_sessions=len(sessions),
        completed_sessions=completed_sessions,
        verified_sessions=sum(1 for c in all_cards if c.verified_done),
        over_compression_tax_sessions=sum(1 for c in all_cards if c.over_compression_tax),
        total_prefix_busts=sum(c.prefix_busts for c in all_cards),
        total_cache_hits=sum(c.cache_hits for c in all_cards),
        total_net_delta_tokens=total_net_delta,
        avg_final_compression_ratio=round(sum(final_ratios) / len(final_ratios), 2) if final_ratios else 1.0,
        band_stats=tuple(band_stats),
        top_trajectories=tuple(top_trajs),
        by_agent=tuple(by_agent),
        by_strategy=tuple(by_strategy),
        knob_counts=dict(knob_counts),
    )


def render_optimization_report(report: OptimizationReport) -> str:
    """Render an 80-column ASCII optimization summary showing how agents used Prism knobs."""
    total_cache_ops = report.total_cache_hits + report.total_prefix_busts
    hit_pct = round(100.0 * report.total_cache_hits / max(1, total_cache_ops), 1)
    lines = [
        "=== PRISM KNOB OPTIMIZATION TELEMETRY ===",
        (
            f"Events: {report.total_events} | Sessions: {report.total_sessions} "
            f"(done: {report.completed_sessions}, gate-verified: {report.verified_sessions}, "
            f"over-comp-tax: {report.over_compression_tax_sessions}) | "
            f"Cache hits: {report.total_cache_hits}/{total_cache_ops} ({hit_pct:.1f}%) | "
            f"Avg ratio: {report.avg_final_compression_ratio:.2f}x"
        ),
    ]
    if report.by_strategy:
        lines.append("\nBy Expert-Routing Strategy (Compute Units to Green):")
        lines.append("  STRATEGY   SESSIONS  DONE  ESCAL  AVG_COMPUTE_UNITS  AVG_RATIO  CROSS_FAMILY")
        for s in report.by_strategy:
            lines.append(
                f"  {s.strategy:<9s}  {s.sessions:>8d}  {s.done_count:>4d}  {s.escalations:>5d}  "
                f"{s.avg_compute_units:>17,.1f}  {s.avg_final_ratio:>8.2f}x  {s.cross_family_reviews:>12d}"
            )
    if report.band_stats:
        lines.append("\nPer-Band Usage & Auto-Tuning:")
        lines.append("  BAND         MOVES  MEAN_GAIN  MUTES  HYD_MISS  NET_DELTA  SUGGESTION")
        for b in report.band_stats:
            mg = f"{b.mean_gain:5.2f}" if b.mean_gain is not None else "  n/a"
            lines.append(
                f"  {b.band:<11s}  {b.moves:>5d}      {mg}  {b.mute_count:>5d}  "
                f"{b.hydration_misses:>8d}  {b.net_delta_tokens:>+9,d}  {b.suggestion}"
            )
    if report.top_trajectories:
        lines.append("\nTop Optimization Trajectories:")
        for t in report.top_trajectories[:6]:
            seq = " -> ".join(t.sequence)
            lines.append(
                f"  [{t.count}x | done={t.done_count} err={t.error_count} | "
                f"avg {t.avg_net_delta_tokens:+,.0f} tok | {t.avg_final_ratio:.2f}x]  {seq}"
            )
    if report.by_agent:
        lines.append("\nBy Harness / Actor:")
        for a in report.by_agent:
            lines.append(
                f"  {a.agent:<8s} sessions={a.sessions:<3d} moves={a.moves:<4d} "
                f"hyd={a.hydrations:<3d} (rate {a.hydration_rate:.2f}) | "
                f"delta={a.net_delta_tokens:+,d} | avg {a.avg_compression_ratio:.2f}x"
            )
    return "\n".join(lines)


# --------------------------------------------------------- Rework-Adjusted Strategy Comparator


@dataclass(frozen=True)
class StrategyCostEstimate:
    """First-pass compression vs. expected rework-adjusted token & compute cost for one knob preset."""

    preset: str
    philosophy: str
    tier: str
    first_pass_tokens: int
    first_pass_ratio: float
    est_rework_prob: float
    expected_total_tokens: int          # first_pass * (1 + P_rew * rework_multiplier)
    effective_ratio: float              # raw_tokens / expected_total_tokens
    first_pass_compute: float           # first_pass_tokens * TIER_WEIGHTS[tier]
    expected_total_compute: float       # accounts for rework + high-tier escalation cost on retry
    vs_naive_4x_savings_pct: float      # positive = cheaper expected tokens than blind lean_pocket
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReworkStrategyComparison:
    """Side-by-side comparison of all 4 knob strategies against 12-pole rework risk."""

    risk: ReworkRiskReport
    raw_tokens: int
    rework_multiplier: float
    best_by_tokens: str
    best_by_compute: str
    strategies: tuple[StrategyCostEstimate, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "risk": asdict(self.risk),
            "raw_tokens": self.raw_tokens,
            "rework_multiplier": self.rework_multiplier,
            "best_by_tokens": self.best_by_tokens,
            "best_by_compute": self.best_by_compute,
            "strategies": [s.to_dict() for s in self.strategies],
        }


def compare_rework_knob_strategies(
    repo_root: Path,
    files: Sequence[str],
    *,
    rework_multiplier: float = 6.0,
    key_ids: Sequence[str] = (),
    diff_add_text: str = "",
    ringing: bool = False,
) -> ReworkStrategyComparison:
    """Evaluate all 4 rework knob presets on a real file slice without logging to disk.

    Quantifies the exact trade-off between aggressive first-pass compression (`lean_pocket`),
    asymmetric seam protection (`seam_shield`), relaxed active compression (`decompressed_focus`),
    and surgical sidechain isolation (`surgical_duck`) when rework carries an Nx multiplier
    (e.g., 4x compression turning into 8x total spend during a fix->fix ringing loop).
    """
    root = repo_root.resolve()
    sources: dict[str, str] = {}
    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    for rel in files:
        norm, p = _confined_repo_file(root, rel)
        if _is_sensitive_file(p):
            raise ValueError(f"{rel!r} is a sensitive file and cannot be loaded.")
        if norm in seen or not p.is_file() or p.suffix.lower() not in _SUPPORTED_SUFFIXES:
            continue
        if p.stat().st_size > MAX_SOURCE_BYTES:
            raise ValueError(f"{rel!r} exceeds the {MAX_SOURCE_BYTES:,}-byte per-file limit.")
        seen.add(norm)
        txt = p.read_text(encoding="utf-8", errors="replace")
        sources[norm] = txt
        events.extend(extract_file_skeleton(txt, norm))

    risk = assess_slice_rework_risk(sources, diff_add_text=diff_add_text, ringing=ringing)
    call_edges = extract_call_edges(events, sources)
    raw_tok = sum(_estimate_tokens(t) for t in sources.values())
    mult = max(1.0, float(rework_multiplier))

    auto_key = tuple(key_ids)
    if not auto_key and events:
        code_evs = [e for e in events if not e.path.lower().endswith(".md")]
        pool = code_evs or events
        auto_key = (max(pool, key=lambda e: (e.novelty_crest, e.raw_tokens)).event_id,)

    prelim: list[tuple[ReworkKnobPreset, int, float, float, int, float, float]] = []
    for name in ("lean_pocket", "seam_shield", "decompressed_focus", "surgical_duck"):
        spec = REWORK_KNOB_PRESETS[name]
        st = KnobState(
            eq_gains=dict(spec.eq_gains),
            sidechain_keys=auto_key if spec.use_sidechain else (),
            focus_ids=auto_key if (not spec.use_sidechain and key_ids) else (),
            phase="sustain",
            tier=spec.sustain_tier,
        )
        if events:
            nb: set[str] = set()
            for kid in st.sidechain_keys:
                nb.update(call_edges.get(kid, ()))
            comp = compress_skeleton(
                events,
                rack=st.build_rack(),
                sidechain_key_ids=st.sidechain_keys,
                focus_ids=st.focus_ids,
                neighbor_ids=tuple(sorted(nb)),
            )
            txt = render_skeleton(comp, sources)
            fp_tok = _estimate_tokens(txt)
            raw_base = max(raw_tok, comp.raw_total_tokens)
        else:
            fp_tok = max(1, raw_tok)
            raw_base = fp_tok

        if risk.risk_tier == "low":
            eff_p = round(risk.est_rework_prob * (0.85 + 0.15 * spec.rework_prob_multiplier), 3)
        else:
            over_comp_pen = 1.18 if (name == "lean_pocket" and (raw_base / max(1, fp_tok)) >= 3.5) else 1.0
            eff_p = round(min(0.88, risk.est_rework_prob * spec.rework_prob_multiplier * over_comp_pen), 3)

        exp_tok = int(round(fp_tok * (1.0 + eff_p * mult)))
        w_tier = TIER_WEIGHTS[spec.sustain_tier]
        fp_cu = round(fp_tok * w_tier, 1)
        rework_cu = fp_tok * eff_p * mult * max(w_tier, 0.75)
        exp_cu = round(fp_cu + rework_cu, 1)
        prelim.append((spec, fp_tok, round(raw_base / max(1, fp_tok), 2), eff_p, exp_tok, fp_cu, exp_cu))

    naive_exp_tok = prelim[0][4] if prelim else 1
    strategies: list[StrategyCostEstimate] = []
    for spec, fp_tok, fp_ratio, eff_p, exp_tok, fp_cu, exp_cu in prelim:
        raw_base = max(raw_tok, fp_tok)
        sav_pct = round(100.0 * (naive_exp_tok - exp_tok) / max(1, naive_exp_tok), 1)
        strategies.append(
            StrategyCostEstimate(
                preset=spec.name,
                philosophy=spec.philosophy,
                tier=spec.sustain_tier,
                first_pass_tokens=fp_tok,
                first_pass_ratio=fp_ratio,
                est_rework_prob=eff_p,
                expected_total_tokens=exp_tok,
                effective_ratio=round(raw_base / max(1, exp_tok), 2),
                first_pass_compute=fp_cu,
                expected_total_compute=exp_cu,
                vs_naive_4x_savings_pct=sav_pct,
                summary=spec.summary,
            )
        )

    best_tok = min(strategies, key=lambda s: s.expected_total_tokens).preset
    best_cu = min(strategies, key=lambda s: s.expected_total_compute).preset
    return ReworkStrategyComparison(
        risk=risk,
        raw_tokens=raw_tok,
        rework_multiplier=mult,
        best_by_tokens=best_tok,
        best_by_compute=best_cu,
        strategies=tuple(strategies),
    )


def render_rework_strategy_report(comp: ReworkStrategyComparison) -> str:
    """Format a crisp terminal table comparing all 4 rework knob presets on a file slice."""
    r = comp.risk
    lines = [
        "=== PRISM 12-POLE REWORK RISK & KNOB STRATEGY SIMULATOR ===",
        f"Target: {r.target} | Raw: {comp.raw_tokens:,} tok | Semantic tok: {r.semantic_tokens:,}",
        f"Risk: {r.risk_tier.upper()} (score={r.risk_score:.2f}, R=(SEP+ORD+END)/BND={r.rework_ratio:.2f}, "
        f"MAG+TRU={r.mag_tru_share*100:.1f}%, P_rework={r.est_rework_prob*100:.0f}%)",
    ]
    for msg in r.reasons:
        lines.append(f"  - {msg}")
    lines.append("")
    lines.append(
        f"{'Preset':<20s} {'Tier':<5s} {'1st Pass':>10s} {'Ratio':>6s} {'P_rew':>6s} "
        f"{'Exp Tok(x'+str(int(comp.rework_multiplier))+')':>11s} {'EffRatio':>8s} {'ExpCU':>9s} {'vs Lean':>8s}"
    )
    lines.append("-" * 92)
    for s in comp.strategies:
        star = "*" if s.preset == comp.best_by_compute else " "
        lines.append(
            f"{star}{s.preset:<19s} {s.tier:<5s} {s.first_pass_tokens:>10,d} {s.first_pass_ratio:>5.2f}x "
            f"{s.est_rework_prob*100:>5.0f}% {s.expected_total_tokens:>11,d} {s.effective_ratio:>7.2f}x "
            f"{s.expected_total_compute:>9.1f} {s.vs_naive_4x_savings_pct:>+7.1f}%"
        )
    lines.append(f"\nBest by expected tokens: {comp.best_by_tokens} | Best by rework-adjusted compute: {comp.best_by_compute}")
    return "\n".join(lines)


# --------------------------------------------------------- CLI


def _state_file(log_path: Path, session_id: str) -> Path:
    sid = _validate_session_id(session_id)
    states_dir = (log_path.parent / "states").resolve()
    sf = (states_dir / f"{sid}.json").resolve()
    if not sf.is_relative_to(states_dir):
        raise ValueError(f"session_id {session_id!r} escapes state directory.")
    return sf


def _load_state(log_path: Path, session_id: str) -> KnobState:
    sf = _state_file(log_path, session_id)
    if sf.is_file():
        return KnobState.from_dict(json.loads(sf.read_text(encoding="utf-8")))
    return KnobState()


def _save_state(log_path: Path, session_id: str, state: KnobState) -> None:
    sf = _state_file(log_path, session_id)
    sf.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(sf.parent, 0o700)
    except OSError:
        pass
    try:
        sf.unlink()
    except FileNotFoundError:
        pass
    fd = os.open(sf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(state.to_dict(), indent=2))


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", type=Path, default=Path.cwd())
    common.add_argument("--log", type=Path, default=None, help="Telemetry JSONL path (default: <repo>/.prism_hub/telemetry/knobs.jsonl)")
    common.add_argument("--json", action="store_true", dest="as_json")

    sub_common = argparse.ArgumentParser(add_help=False)
    sub_common.add_argument("--repo", type=Path, default=argparse.SUPPRESS)
    sub_common.add_argument("--log", type=Path, default=argparse.SUPPRESS)
    sub_common.add_argument("--json", action="store_true", dest="as_json", default=argparse.SUPPRESS)

    parser = argparse.ArgumentParser(
        description="Prism Agent Knob Deck & Optimization Telemetry CLI.",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_turn = sub.add_parser("turn", parents=[sub_common], help="Adjust one or more knobs on a session and print compressed skeleton.")
    p_turn.add_argument("--session", required=True)
    p_turn.add_argument("--agent", default="claude")
    p_turn.add_argument("--actor", default="agent", choices=("agent", "human", "auto"))
    p_turn.add_argument("--files", nargs="+", required=True)
    p_turn.add_argument("--eq", nargs="*", default=[], help="Band gains as BAND=GAIN (e.g. DEVOPS=0.0 UNIT=1.5)")
    p_turn.add_argument("--phase", default=None, choices=VALID_PHASES)
    p_turn.add_argument("--risk-preset", default=None, choices=("auto", *REWORK_KNOB_PRESETS.keys()), help="Apply 12-pole rework-adaptive knob preset (auto|lean_pocket|seam_shield|decompressed_focus|surgical_duck)")
    p_turn.add_argument("--tier", default=None, choices=VALID_TIERS, help="Override expert compute tier (default follows U-curve phase)")
    p_turn.add_argument("--no-auto-tier", action="store_true", help="Do not auto-shift tier on --phase")
    p_turn.add_argument("--escalate", nargs="*", default=None, help="FrugalGPT cascade: duck onto failure key(s) & escalate to high")
    p_turn.add_argument("--duck", nargs="*", default=None, help="Sidechain key event_ids (empty clears sidechain)")
    p_turn.add_argument("--problem", default="", help="Short problem statement for sortable post-hoc review")
    p_turn.add_argument("--cue", nargs="*", default=None, help="Bias-free human visual cue event_ids")
    p_turn.add_argument("--intuition", default="", help="Optional human intuition note for visual cue")
    p_turn.add_argument("--reason", default="")
    p_turn.add_argument("--print-skeleton", action="store_true")

    p_hyd = sub.add_parser("hydrate", parents=[sub_common], help="Pull lossless raw spans and log band hydration signal.")
    p_hyd.add_argument("--session", required=True)
    p_hyd.add_argument("--agent", default="claude")
    p_hyd.add_argument("--files", nargs="+", required=True)
    p_hyd.add_argument("--ids", nargs="+", required=True)
    p_hyd.add_argument("--reason", default="")

    p_out = sub.add_parser("outcome", parents=[sub_common], help="Record final session outcome + problem/solution/intuition summary.")
    p_out.add_argument("--session", required=True)
    p_out.add_argument("--agent", default="claude")
    p_out.add_argument("--status", required=True, choices=("done", "error", "waiting_input"))
    p_out.add_argument("--problem", default="")
    p_out.add_argument("--solution", default="")
    p_out.add_argument("--intuition", default="")
    p_out.add_argument("--gate-passed", action="store_true", default=None)
    p_out.add_argument("--gate-failed", action="store_true", default=False)
    p_out.add_argument("--note", default="")

    p_gate = sub.add_parser("gate", parents=[sub_common], help="Run a real mechanical gate command and log its verdict.")
    p_gate.add_argument("--session", required=True)
    p_gate.add_argument("--agent", default="claude")
    p_gate.add_argument("gate_cmd", nargs=argparse.REMAINDER, help="Command after `--` (e.g. -- pytest -q)")

    sub.add_parser("analyze", parents=[sub_common], help="Analyze recorded knob telemetry and surface optimization patterns.")

    p_risk = sub.add_parser("risk", parents=[sub_common], help="Assess 12-pole rework risk & compare all 4 knob presets on a file slice.")
    p_risk.add_argument("--files", nargs="+", required=True)
    p_risk.add_argument("--rework-mult", type=float, default=6.0, help="Expected rework blowup multiplier when a pass fails (default 6.0).")
    p_risk.add_argument("--ringing", action="store_true", help="Flag an active fix->fix ringing loop.")
    p_risk.add_argument("--key-ids", nargs="*", default=[])

    p_rev = sub.add_parser("review", parents=[sub_common], help="Sortable Problem / Solution / Human-Intuition leaderboard.")
    p_rev.add_argument("--sort", dest="sort_by", default="saved", choices=VALID_SORT_KEYS)
    p_rev.add_argument("--asc", action="store_true", help="Sort ascending instead of descending.")
    p_rev.add_argument("--status", default=None, choices=("done", "error", "waiting_input", "open"))
    p_rev.add_argument("--agent", default=None)
    p_rev.add_argument("--only-human", action="store_true", help="Show only sessions with human intuition/visual cues.")
    p_rev.add_argument("--limit", type=int, default=20)

    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    log_path = (args.log or (repo / DEFAULT_LOG_REL)).resolve()

    if args.cmd == "analyze":
        report = analyze_knob_telemetry(load_telemetry(log_path))
        if args.as_json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            print(render_optimization_report(report))
        return 0

    if args.cmd == "risk":
        comp = compare_rework_knob_strategies(
            repo,
            args.files,
            rework_multiplier=args.rework_mult,
            key_ids=args.key_ids,
            ringing=args.ringing,
        )
        if args.as_json:
            print(json.dumps(comp.to_dict(), indent=2))
        else:
            print(render_rework_strategy_report(comp))
        return 0

    if args.cmd == "review":
        records = sort_sessions(
            load_telemetry(log_path),
            sort_by=args.sort_by,
            descending=not args.asc,
            status=args.status,
            agent=args.agent,
            only_human=args.only_human,
            limit=args.limit,
        )
        if args.as_json:
            print(json.dumps([r.to_dict() for r in records], indent=2))
        else:
            print(render_session_leaderboard(records, sort_by=args.sort_by))
        return 0

    if args.cmd == "gate":
        cmd = [c for c in args.gate_cmd if c != "--"]
        if not cmd:
            raise SystemExit("Provide a gate command after `--`, e.g. `gate --session N1 -- pytest -q`")
        state = _load_state(log_path, args.session)
        sess = KnobSession(args.session, repo, (), agent=args.agent, log_path=log_path, state=state)
        passed, ev = sess.run_gate(cmd)
        print(json.dumps(ev.to_dict(), indent=2) if args.as_json else ev.reason)
        return 0 if passed else 1

    if args.cmd == "outcome":
        state = _load_state(log_path, args.session)
        sess = KnobSession(args.session, repo, (), agent=args.agent, log_path=log_path, state=state)
        gp = False if args.gate_failed else (True if args.gate_passed else None)
        ev = sess.record_outcome(
            args.status,
            note=args.note,
            problem=args.problem,
            solution=args.solution,
            intuition=args.intuition,
            gate_passed=gp,
        )
        print(json.dumps(ev.to_dict(), indent=2) if args.as_json else f"Recorded outcome {args.status} for {args.session}")
        return 0

    if args.cmd == "hydrate":
        state = _load_state(log_path, args.session)
        sess = KnobSession(args.session, repo, args.files, agent=args.agent, log_path=log_path, state=state)
        spans, logged = sess.hydrate(args.ids, reason=args.reason)
        _save_state(log_path, args.session, sess.state)
        if args.as_json:
            print(json.dumps({"spans": [asdict(s) for s in spans], "events": [e.to_dict() for e in logged]}, indent=2))
        else:
            for sp in spans:
                print(f"=== HYDRATED {sp.event_id} (L{sp.start_line}-L{sp.end_line}, {sp.tokens} tok) ===\n{sp.source}")
        return 0

    if args.cmd == "turn":
        state = _load_state(log_path, args.session)
        sess = KnobSession(args.session, repo, args.files, agent=args.agent, actor=args.actor, tier=args.tier, problem=args.problem, log_path=log_path, state=state)
        logged: list[KnobEvent] = []
        if args.problem:
            logged.append(sess.record_problem(args.problem, actor=args.actor))
        if args.phase:
            logged.append(sess.set_phase(args.phase, auto_route_tier=not args.no_auto_tier, reason=args.reason))
        if args.risk_preset:
            _risk_rep, risk_ev = sess.apply_risk_preset(args.risk_preset, reason=args.reason)
            logged.append(risk_ev)
        if args.tier and args.phase:
            logged.append(sess.set_tier(args.tier, reason=args.reason or "explicit_override"))
        elif args.tier:
            logged.append(sess.set_tier(args.tier, reason=args.reason))
        for item in args.eq:
            if "=" not in item:
                raise SystemExit(f"Expected BAND=GAIN, got {item!r}")
            b, val = item.split("=", 1)
            logged.append(sess.set_eq(b, float(val), reason=args.reason))
        if args.duck is not None:
            if args.duck:
                logged.append(sess.sidechain_duck(args.duck, reason=args.reason))
            else:
                logged.append(sess.clear_sidechain(reason=args.reason))
        if args.escalate is not None:
            logged.append(sess.escalate(args.escalate, reason=args.reason or "cli_escalate"))
        if args.cue:
            logged.append(sess.visual_cue([], args.cue, intuition=args.intuition))
        _save_state(log_path, args.session, sess.state)
        if args.as_json:
            print(json.dumps({
                "session_id": args.session,
                "raw_tokens": sess.raw_tokens,
                "current_tokens": sess.current_tokens,
                "compression_ratio": sess.current_ratio,
                "events": [e.to_dict() for e in logged],
                "skeleton": sess._last_text if args.print_skeleton else None,
            }, indent=2))
        else:
            print(
                f"Session {args.session} [{args.agent}]: {sess.raw_tokens:,} -> {sess.current_tokens:,} tok "
                f"({sess.current_ratio:.2f}x) | {len(logged)} knob move(s) logged"
            )
            if args.print_skeleton:
                print(sess._last_text)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
