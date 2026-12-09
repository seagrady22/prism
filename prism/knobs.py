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
    python3 -m prism.knobs turn --session N1 --agent claude --files a.py b.py \\
        --eq DEVOPS=0.0 UI=0.3 --phase attack --duck a.py::fn
    python3 -m prism.knobs hydrate --session N1 --agent claude --files a.py b.py --ids a.py::helper
    python3 -m prism.knobs outcome --session N1 --agent claude --status done
    python3 -m prism.knobs analyze --log .prism_hub/telemetry/knobs.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from prism.envelope import (
    DEFAULT_MULTIBAND_RACK,
    PRESET_ENVELOPES,
    SE_BIN_KEYS,
    BandCompressorSpec,
    evaluate_lifetime_envelope,
)
from prism.skeleton import (
    CompressedSkeleton,
    HydratedSpan,
    SkeletonEvent,
    compress_skeleton,
    extract_markdown_skeleton,
    extract_python_skeleton,
    hydrate_spans,
    render_skeleton,
)

__all__ = [
    "VALID_PHASES",
    "PHASE_T",
    "KnobState",
    "KnobEvent",
    "BandKnobStats",
    "TrajectoryPattern",
    "HarnessKnobStats",
    "OptimizationReport",
    "KnobSession",
    "load_telemetry",
    "append_telemetry",
    "analyze_knob_telemetry",
    "render_optimization_report",
    "main",
]

VALID_PHASES: tuple[str, ...] = ("attack", "decay", "sustain", "release")
PHASE_T: Mapping[str, float] = {
    "attack": 0.12,
    "decay": 0.28,
    "sustain": 0.58,
    "release": 0.92,
}
DEFAULT_LOG_REL = Path(".prism_hub") / "telemetry" / "knobs.jsonl"
_SUPPORTED_SUFFIXES = frozenset({".py", ".md"})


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
                # Scale threshold & ceiling by gain; boosting >1.25 relaxes hard ratio so events can open
                ratio = max(1.5, round(base.ratio / max(1.0, gain), 2)) if gain > 1.0 else base.ratio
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
        return cls(
            eq_gains=gains,
            sidechain_keys=tuple(data.get("sidechain_keys", ())),
            focus_ids=tuple(data.get("focus_ids", ())),
            hydrated_ids=tuple(data.get("hydrated_ids", ())),
            phase=phase,
        )


@dataclass(frozen=True)
class KnobEvent:
    """One recorded knob adjustment or session outcome (strictly metadata, zero source text)."""

    ts: float
    session_id: str
    actor: str                    # "agent" | "human" | "auto"
    agent: str                    # "claude" | "ag" | "ag-sdk" | "human"
    knob: str                     # "eq_gain" | "mute_band" | "boost_band" | "phase" | "sidechain_duck" | "clear_sidechain" | "hydrate" | "visual_cue" | "outcome"
    target: str                   # band name, phase name, event_id(s), or outcome status
    before: Any
    after: Any
    phase: str
    raw_tokens: int
    tokens_before: int
    tokens_after: int
    delta_tokens: int
    compression_ratio: float
    band_affected: str = ""
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "KnobEvent":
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
            tokens_after=int(d.get("tokens_after", 0)),
            delta_tokens=int(d.get("delta_tokens", 0)),
            compression_ratio=float(d.get("compression_ratio", 1.0)),
            band_affected=str(d.get("band_affected", "")),
            reason=str(d.get("reason", "")),
        )


def append_telemetry(log_path: Path, event: KnobEvent) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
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
        log_path: Path | None = None,
        state: KnobState | None = None,
    ) -> None:
        self.session_id = session_id
        self.repo_root = repo_root.resolve()
        self.agent = agent
        self.actor = actor
        self.log_path = (log_path or (self.repo_root / DEFAULT_LOG_REL)).resolve()
        self.state = state or KnobState()

        self.sources: dict[str, str] = {}
        self.events: list[SkeletonEvent] = []
        self.event_by_id: dict[str, SkeletonEvent] = {}
        seen: set[str] = set()
        for rel in files:
            norm = rel.replace("\\", "/").lstrip("./")
            if norm in seen:
                continue
            p = self.repo_root / norm
            if not p.is_file() or p.suffix not in _SUPPORTED_SUFFIXES:
                continue
            seen.add(norm)
            txt = p.read_text(encoding="utf-8", errors="replace")
            self.sources[norm] = txt
            extracted = (
                extract_python_skeleton(txt, norm)
                if p.suffix == ".py"
                else extract_markdown_skeleton(txt, norm)
            )
            self.events.extend(extracted)
        for ev in self.events:
            self.event_by_id[ev.event_id] = ev

        self._last_comp: CompressedSkeleton | None = None
        self._last_text: str = ""
        self._last_tokens: int = 0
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
        """Re-compress the slice using the current live `KnobState`."""
        if not self.events:
            self._last_comp = None
            self._last_text = ""
            self._last_tokens = self.raw_tokens
            return None, ""
        comp = compress_skeleton(
            self.events,
            rack=self.state.build_rack(),
            sidechain_key_ids=self.state.sidechain_keys,
            focus_ids=self.state.focus_ids,
        )
        txt = render_skeleton(comp, self.sources)
        self._last_comp = comp
        self._last_text = txt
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
    ) -> KnobEvent:
        raw = self.raw_tokens
        ev = KnobEvent(
            ts=time.time(),
            session_id=self.session_id,
            actor=actor or self.actor,
            agent=self.agent,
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
            band_affected=band_affected,
            reason=reason,
        )
        append_telemetry(self.log_path, ev)
        return ev

    def set_eq(self, band: str, gain: float, *, reason: str = "", actor: str | None = None) -> KnobEvent:
        key = _validate_band(band)
        old_gain = self.state.eq_gains.get(key, 1.0)
        new_gain = _clamp_gain(gain)
        tok_before = self.current_tokens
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
            reason=reason,
            actor=actor,
        )

    def mute_band(self, band: str, *, reason: str = "") -> KnobEvent:
        return self.set_eq(band, 0.0, reason=reason)

    def boost_band(self, band: str, gain: float = 1.5, *, reason: str = "") -> KnobEvent:
        return self.set_eq(band, max(1.25, gain), reason=reason)

    def set_phase(
        self,
        phase: str,
        *,
        envelope_name: str = "two_stroke_feature",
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
        for band, val in step.gains.items():
            if band in self.state.eq_gains:
                self.state.eq_gains[band] = _clamp_gain(val)
        self.render()
        return self._record(
            knob="phase",
            target=ph,
            before=old_phase,
            after=ph,
            tokens_before=tok_before,
            tokens_after=self.current_tokens,
            band_affected="ALL",
            reason=reason or f"envelope:{envelope_name}",
            actor=actor,
        )

    def sidechain_duck(self, key_ids: Sequence[str], *, reason: str = "", actor: str | None = None) -> KnobEvent:
        old_keys = list(self.state.sidechain_keys)
        new_keys = tuple(key_ids)
        tok_before = self.current_tokens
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
        )

    def clear_sidechain(self, *, reason: str = "", actor: str | None = None) -> KnobEvent:
        old_keys = list(self.state.sidechain_keys)
        tok_before = self.current_tokens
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
        )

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
        return self._record(
            knob="visual_cue",
            target=",".join(new_keys) or ",".join(source_bins),
            before=old_keys,
            after=list(new_keys),
            tokens_before=tok_before,
            tokens_after=self.current_tokens,
            band_affected=band,
            reason=f"visual_cue:{gesture}",
            actor="human",
        )

    def record_outcome(self, status: str, *, note: str = "") -> KnobEvent:
        return self._record(
            knob="outcome",
            target=status,
            before=self.state.phase,
            after=status,
            tokens_before=self.current_tokens,
            tokens_after=self.current_tokens,
            reason=note,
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
class OptimizationReport:
    total_events: int
    total_sessions: int
    completed_sessions: int
    total_net_delta_tokens: int
    avg_final_compression_ratio: float
    band_stats: tuple[BandKnobStats, ...]
    top_trajectories: tuple[TrajectoryPattern, ...]
    by_agent: tuple[HarnessKnobStats, ...]
    knob_counts: Mapping[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_events": self.total_events,
            "total_sessions": self.total_sessions,
            "completed_sessions": self.completed_sessions,
            "total_net_delta_tokens": self.total_net_delta_tokens,
            "avg_final_compression_ratio": self.avg_final_compression_ratio,
            "band_stats": [asdict(b) for b in self.band_stats],
            "top_trajectories": [asdict(t) for t in self.top_trajectories],
            "by_agent": [asdict(a) for a in self.by_agent],
            "knob_counts": dict(self.knob_counts),
        }


def _step_signature(ev: KnobEvent) -> str:
    if ev.knob in ("mute_band", "boost_band", "eq_gain", "phase"):
        return f"{ev.knob}:{ev.target}"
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
            total_net_delta_tokens=0,
            avg_final_compression_ratio=1.0,
            band_stats=(),
            top_trajectories=(),
            by_agent=(),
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
        if ev.knob != "outcome":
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
        non_out = [e for e in evs if e.knob != "outcome"]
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

    return OptimizationReport(
        total_events=len(events),
        total_sessions=len(sessions),
        completed_sessions=completed_sessions,
        total_net_delta_tokens=total_net_delta,
        avg_final_compression_ratio=round(sum(final_ratios) / len(final_ratios), 2) if final_ratios else 1.0,
        band_stats=tuple(band_stats),
        top_trajectories=tuple(top_trajs),
        by_agent=tuple(by_agent),
        knob_counts=dict(knob_counts),
    )


def render_optimization_report(report: OptimizationReport) -> str:
    """Render an 80-column ASCII optimization summary showing how agents used Prism knobs."""
    lines = [
        "=== PRISM KNOB OPTIMIZATION TELEMETRY ===",
        (
            f"Events: {report.total_events} | Sessions: {report.total_sessions} "
            f"(done: {report.completed_sessions}) | Net token delta: {report.total_net_delta_tokens:+,d} | "
            f"Avg final ratio: {report.avg_final_compression_ratio:.2f}x"
        ),
    ]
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


# --------------------------------------------------------- CLI


def _state_file(log_path: Path, session_id: str) -> Path:
    return log_path.parent / "states" / f"{session_id}.json"


def _load_state(log_path: Path, session_id: str) -> KnobState:
    sf = _state_file(log_path, session_id)
    if sf.is_file():
        return KnobState.from_dict(json.loads(sf.read_text(encoding="utf-8")))
    return KnobState()


def _save_state(log_path: Path, session_id: str, state: KnobState) -> None:
    sf = _state_file(log_path, session_id)
    sf.parent.mkdir(parents=True, exist_ok=True)
    sf.write_text(json.dumps(state.to_dict(), indent=2), encoding="utf-8")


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
    p_turn.add_argument("--duck", nargs="*", default=None, help="Sidechain key event_ids (empty clears sidechain)")
    p_turn.add_argument("--reason", default="")
    p_turn.add_argument("--print-skeleton", action="store_true")

    p_hyd = sub.add_parser("hydrate", parents=[sub_common], help="Pull lossless raw spans and log band hydration signal.")
    p_hyd.add_argument("--session", required=True)
    p_hyd.add_argument("--agent", default="claude")
    p_hyd.add_argument("--files", nargs="+", required=True)
    p_hyd.add_argument("--ids", nargs="+", required=True)
    p_hyd.add_argument("--reason", default="")

    p_out = sub.add_parser("outcome", parents=[sub_common], help="Record final session outcome (done | error | waiting_input).")
    p_out.add_argument("--session", required=True)
    p_out.add_argument("--agent", default="claude")
    p_out.add_argument("--status", required=True, choices=("done", "error", "waiting_input"))
    p_out.add_argument("--note", default="")

    sub.add_parser("analyze", parents=[sub_common], help="Analyze recorded knob telemetry and surface optimization patterns.")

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

    if args.cmd == "outcome":
        state = _load_state(log_path, args.session)
        sess = KnobSession(args.session, repo, (), agent=args.agent, log_path=log_path, state=state)
        ev = sess.record_outcome(args.status, note=args.note)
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
        sess = KnobSession(args.session, repo, args.files, agent=args.agent, actor=args.actor, log_path=log_path, state=state)
        logged: list[KnobEvent] = []
        if args.phase:
            logged.append(sess.set_phase(args.phase, reason=args.reason))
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
