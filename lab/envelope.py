"""Prism 12-Band SE Chromatic EQ, ADSR Temporal Envelopes & Cross-Bin Enveloping.

Core ideas:
1. A 12-band engineering spectrum organized as 6 Major (implementation / substance)
   bands paired with 6 Minor (interface / boundary principle) bands:
     1. MODEL <-> TYPES         (core logic <-> data schema / pure types)
     2. CONTROLLER <-> CONTRACT (API handlers <-> wire contract / routes)
     3. VIEW <-> INTERACTION    (UI rendering <-> design system / state contract)
     4. INTEGRATION <-> UNIT    (end-to-end proof <-> unit tests & metests as seam interface)
     5. DOMAIN <-> ARCH         (problem domain <-> custom architecture / domain seams)
     6. PROCESS <-> DEVOPS      (team workflow <-> gates / hooks / mechanical walls)
2. Static rectangular folder boxes bound an L-shaped problem with 5x-10x empty air;
   per-band EQ attenuation (1.0 full body, 0.2 interface stub, 0.0 muted) hugs the L-shape.
3. Dynamic ADSR temporal envelopes sweep band gains across a node's lifetime
   (e.g., Attack = Domain + Arch high while Process/DevOps muted; Sustain = Model + Contract
   + Unit Tests; Release = Integration + DevOps gates swell in cleanly).
4. Cross-Bin Enveloping (Env(A) * B): when muting a neighbor bin (0.0) leaves a node stuck
   and dumping both bins flat (A + B) floods the cache, extract the low-frequency contour
   (envelope) of Bin A and modulate Bin B with it — creating expressive sidebands that carry
   more clarity than either raw bin or their flat sum, at a fraction of the token mass!
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping, Sequence
import numpy as np

from prism.bands import DEFAULT_MULTIBAND_RACK, SE_BIN_KEYS, BandCompressorSpec

__all__ = [
    "FORM_MINOR_BANDS",
    "SOLO_MAJOR_BANDS",
    "ADSRCurve",
    "EQProfile",
    "EnvelopeStep",
    "CrossEnvelopeResult",
    "SidechainResult",
    "SoftSaturationResult",
    "PumpPatternSpec",
    "PumpStep",
    "PRESET_ENVELOPES",
    "RHYTHMIC_PUMP_PATTERNS",
    "sample_adsr",
    "evaluate_lifetime_envelope",
    "measure_lshape_efficiency",
    "cross_envelop_signal",
    "compose_enveloped_handoff",
    "sidechain_compress_signal",
    "sidechain_duck_bands",
    "soft_saturate_bands",
    "evaluate_rhythmic_pump",
]

#: Note 09 Form / Chord-Changes bands: exempt from slow-release sidechain pumping so soloists never drift off-contract.
FORM_MINOR_BANDS: frozenset[str] = frozenset({"TYPES", "CONTRACT", "UNIT"})
#: Major implementation bands that can breathe rhythmically around the pinned Form bed.
SOLO_MAJOR_BANDS: frozenset[str] = frozenset({"MODEL", "CONTROLLER", "VIEW", "INTEGRATION", "DOMAIN", "PROCESS"})


@dataclass(frozen=True)
class ADSRCurve:
    """Piecewise temporal gain envelope over normalized node lifetime t in [0.0, 1.0]."""

    attack_end: float = 0.2    # ramps 0 -> peak
    decay_end: float = 0.35    # settles peak -> sustain
    release_start: float = 0.8 # ramps sustain -> end_level
    peak: float = 1.0
    sustain: float = 0.75
    start_level: float = 0.0
    end_level: float = 0.0


def sample_adsr(curve: ADSRCurve, t: float) -> float:
    """Evaluate an ADSR envelope curve at normalized lifetime t in [0, 1]."""
    x = max(0.0, min(1.0, float(t)))
    if x <= curve.attack_end and curve.attack_end > 0:
        u = x / curve.attack_end
        return round(curve.start_level + (curve.peak - curve.start_level) * u, 4)
    if x <= curve.decay_end and curve.decay_end > curve.attack_end:
        u = (x - curve.attack_end) / (curve.decay_end - curve.attack_end)
        return round(curve.peak + (curve.sustain - curve.peak) * u, 4)
    if x < curve.release_start:
        return round(curve.sustain, 4)
    span = max(1e-6, 1.0 - curve.release_start)
    u = (x - curve.release_start) / span
    return round(curve.sustain + (curve.end_level - curve.sustain) * u, 4)


@dataclass(frozen=True)
class EQProfile:
    """Static 12-band attenuation profile (0.0=muted, 0.2=interface stub, 1.0=full body)."""

    name: str
    gains: Mapping[str, float]

    def vector(self) -> np.ndarray:
        return np.array([float(self.gains.get(k, 0.0)) for k in SE_BIN_KEYS], dtype=np.float64)


@dataclass(frozen=True)
class EnvelopeStep:
    """Instantaneous 12-band gain snapshot at one point in a node's lifetime."""

    t: float
    phase: str
    gains: Mapping[str, float]


#: Canonical Two-Stroke node lifetime envelope:
#: Attack (Explore) = Domain + Arch high, Process/DevOps muted;
#: Sustain (Build)  = Model + Contract + Unit Tests steady;
#: Release (Ship)   = Integration + DevOps gates swell in at the boundary.
PRESET_ENVELOPES: dict[str, Mapping[str, ADSRCurve]] = {
    "two_stroke_feature": {
        "DOMAIN":      ADSRCurve(0.15, 0.45, 0.75, peak=1.0, sustain=0.6, start_level=0.8, end_level=0.2),
        "ARCH":        ADSRCurve(0.15, 0.40, 0.75, peak=1.0, sustain=0.5, start_level=0.6, end_level=0.2),
        "MODEL":       ADSRCurve(0.25, 0.40, 0.80, peak=1.0, sustain=0.9, start_level=0.1, end_level=0.2),
        "TYPES":       ADSRCurve(0.20, 0.35, 0.85, peak=0.9, sustain=0.6, start_level=0.2, end_level=0.2),
        "CONTROLLER":  ADSRCurve(0.35, 0.50, 0.80, peak=0.9, sustain=0.8, start_level=0.0, end_level=0.2),
        "CONTRACT":    ADSRCurve(0.25, 0.40, 0.85, peak=1.0, sustain=0.8, start_level=0.2, end_level=0.4),
        "VIEW":        ADSRCurve(0.40, 0.55, 0.85, peak=0.9, sustain=0.8, start_level=0.0, end_level=0.2),
        "INTERACTION": ADSRCurve(0.35, 0.50, 0.85, peak=0.8, sustain=0.5, start_level=0.0, end_level=0.2),
        "UNIT":        ADSRCurve(0.30, 0.45, 0.90, peak=0.9, sustain=0.85, start_level=0.0, end_level=0.6),
        "INTEGRATION": ADSRCurve(0.70, 0.80, 0.95, peak=0.95, sustain=0.9, start_level=0.0, end_level=1.0),
        "PROCESS":     ADSRCurve(0.80, 0.88, 0.96, peak=0.3, sustain=0.25, start_level=0.0, end_level=0.2),
        "DEVOPS":      ADSRCurve(0.75, 0.85, 0.95, peak=1.0, sustain=0.95, start_level=0.0, end_level=1.0),
    }
}


def evaluate_lifetime_envelope(
    curves: Mapping[str, ADSRCurve],
    steps: Sequence[float] = (0.05, 0.35, 0.65, 0.95),
) -> tuple[EnvelopeStep, ...]:
    """Sample all 12 bins across a node's lifetime."""
    out: list[EnvelopeStep] = []
    for t in steps:
        phase = "attack" if t < 0.25 else "sustain" if t < 0.78 else "release"
        gains = {k: sample_adsr(curves[k], t) if k in curves else 0.0 for k in SE_BIN_KEYS}
        out.append(EnvelopeStep(t=round(t, 3), phase=phase, gains=gains))
    return tuple(out)


def measure_lshape_efficiency(
    raw_bin_tokens: Mapping[str, int],
    eq: EQProfile,
) -> dict[str, float]:
    """Compare rectangular bounding-box area (every non-zero bin at 1.0) vs attenuated L-shape."""
    box_tokens = sum(tok for k, tok in raw_bin_tokens.items() if eq.gains.get(k, 0.0) > 0.0)
    full_tokens = sum(raw_bin_tokens.values())
    lshape_tokens = sum(tok * max(0.0, min(1.0, eq.gains.get(k, 0.0))) for k, tok in raw_bin_tokens.items())
    return {
        "full_tokens": float(full_tokens),
        "bounding_box_tokens": float(box_tokens),
        "lshape_tokens": round(lshape_tokens, 1),
        "vs_full_ratio": round(full_tokens / max(1.0, lshape_tokens), 2),
        "vs_box_ratio": round(box_tokens / max(1.0, lshape_tokens), 2),
    }


# ------------------------------------------------ Cross-Bin Enveloping (Modulation)


@dataclass(frozen=True)
class CrossEnvelopeResult:
    """Comparison of flat addition (A + B) vs envelope modulation (Env(A) * B)."""

    modulator_band: str
    carrier_band: str
    flat_sum_energy: float
    enveloped_energy: float
    mass_compression: float          # flat_sum_mass / enveloped_mass
    sideband_novelty: float          # fraction of spectral energy at emergent combination frequencies
    shaped_signal: tuple[float, ...]


def cross_envelop_signal(
    modulator: Sequence[float],
    carrier: Sequence[float],
    *,
    modulator_band: str = "DOMAIN",
    carrier_band: str = "VIEW",
    depth: float = 0.85,
) -> CrossEnvelopeResult:
    """Modulate `carrier` (Bin B) by the smooth positive envelope of `modulator` (Bin A).

    Mathematically contrasts:
      - Flat concatenation / addition (A + B): piles both signals' full mass side-by-side
        with zero cross-frequency interaction.
      - Cross-bin enveloping (Env(A) * B): extracts the smooth contour of A and uses it to
        shape B's carrier wave, generating emergent sideband frequencies (f_carrier +/- f_env)
        that neither A nor B carries alone, while discarding A's high-frequency clutter!
    """
    a = np.asarray(modulator, dtype=np.float64)
    b = np.asarray(carrier, dtype=np.float64)
    n = min(len(a), len(b))
    if n < 8:
        raise ValueError("Signals must have length >= 8")
    a, b = a[:n], b[:n]

    # Smooth low-frequency envelope of A (Hilbert-style analytic magnitude via FFT positive freqs)
    fa = np.fft.rfft(a)
    # Keep only the low-frequency contour (bottom 20% of bins) — dropping A's raw detail clutter!
    cutoff = max(2, int(len(fa) * 0.20))
    fa_low = np.zeros_like(fa)
    fa_low[:cutoff] = fa[:cutoff]
    env_raw = np.abs(np.fft.irfft(fa_low, n=n))
    env_max = float(np.max(env_raw)) or 1.0
    env = (1.0 - depth) + depth * (env_raw / env_max)

    flat_sum = a + b
    shaped = env * b

    # Spectral novelty: how much of `shaped`'s spectrum lives outside `b`'s original dominant peaks
    fb = np.abs(np.fft.rfft(b)) ** 2
    fs = np.abs(np.fft.rfft(shaped)) ** 2
    b_peak_mask = fb >= (0.15 * float(np.max(fb)) if np.max(fb) > 0 else 1.0)
    total_fs = float(np.sum(fs)) or 1.0
    sideband_energy = float(np.sum(fs[~b_peak_mask]))
    sideband_novelty = round(sideband_energy / total_fs, 4)

    # Mass cost: flat addition carries 100% of A + 100% of B; enveloping carries only low-freq
    # contour of A (cutoff/len(fa)) + B!
    flat_mass = 2.0
    env_mass = 1.0 + (cutoff / max(1, len(fa)))
    mass_compression = round(flat_mass / env_mass, 2)

    return CrossEnvelopeResult(
        modulator_band=modulator_band,
        carrier_band=carrier_band,
        flat_sum_energy=round(float(np.mean(flat_sum ** 2)), 4),
        enveloped_energy=round(float(np.mean(shaped ** 2)), 4),
        mass_compression=mass_compression,
        sideband_novelty=sideband_novelty,
        shaped_signal=tuple(round(float(x), 4) for x in shaped),
    )


def compose_enveloped_handoff(
    *,
    modulator_band: str,
    carrier_band: str,
    contour_invariants: Sequence[str],
    carrier_goal: str,
) -> str:
    """Automate an enveloped node-to-node prompt: inject Bin A's compact behavioral contour
    to sculpt Bin B's expression — instead of muting A (0.0) or dumping A whole (1.0)."""
    contours = "\n".join(f"  - {c}" for c in contour_invariants)
    return (
        f"[ENVELOPE {modulator_band} -> {carrier_band}]\n"
        f"Shape your `{carrier_band}` expression around these `{modulator_band}` contours "
        f"(do not load raw `{modulator_band}` implementation):\n"
        f"{contours}\n"
        f"Target `{carrier_band}` outcome: {carrier_goal}"
    )


# ------------------------------------------------ Sidechain Compression (Ducking)


@dataclass(frozen=True)
class SidechainResult:
    """Result of sidechain ducking a target signal/context against a high-priority key transient."""

    ducked_signal: tuple[float, ...]
    gain_reduction_curve: tuple[float, ...]
    peak_duck_db: float
    mean_gain: float


def sidechain_compress_signal(
    key: Sequence[float],
    target: Sequence[float],
    *,
    threshold: float = 0.25,
    ratio: float = 6.0,
    attack: float = 0.65,
    release: float = 0.12,
    floor_gain: float = 0.12,
) -> SidechainResult:
    """Sidechain-duck `target` whenever `key` exceeds `threshold`, with fast attack & smooth release.

    Unlike static muting (0.0), background context stays audible during quiet gaps and ducks
    immediately when a high-priority transient (failing test, seam error, user correction) hits.
    """
    k = np.abs(np.asarray(key, dtype=np.float64))
    y = np.asarray(target, dtype=np.float64)
    n = min(len(k), len(y))
    if n < 2:
        raise ValueError("Signals must have length >= 2")
    k, y = k[:n], y[:n]

    gains = np.ones(n, dtype=np.float64)
    cur_gain = 1.0
    for i in range(n):
        over = max(0.0, float(k[i]) - threshold)
        desired = 1.0 / (1.0 + ratio * over) if over > 0.0 else 1.0
        desired = max(floor_gain, min(1.0, desired))
        # Fast attack when ducking down; smooth release when recovering up
        coeff = attack if desired < cur_gain else release
        cur_gain = cur_gain + coeff * (desired - cur_gain)
        gains[i] = cur_gain

    ducked = y * gains
    min_g = max(1e-6, float(np.min(gains)))
    peak_duck_db = round(20.0 * float(np.log10(min_g)), 2)  # negative dB of peak ducking
    return SidechainResult(
        ducked_signal=tuple(round(float(v), 4) for v in ducked),
        gain_reduction_curve=tuple(round(float(g), 4) for g in gains),
        peak_duck_db=peak_duck_db,
        mean_gain=round(float(np.mean(gains)), 4),
    )


def sidechain_duck_bands(
    band_gains: Mapping[str, float],
    *,
    key_bands: Sequence[str],
    transient_strength: float = 1.0,
    duck_floor: float = 0.15,
    ratio: float = 6.0,
) -> dict[str, float]:
    """Duck all non-key context bands immediately when a high-priority transient hits `key_bands`.

    Key bands stay at full headroom (1.0); competing background bins duck cleanly toward
    `duck_floor` (skeleton-only) so the critical error, seam, or user correction punches through.
    """
    keys = set(key_bands)
    strength = max(0.0, min(1.0, float(transient_strength)))
    duck_mult = max(duck_floor, 1.0 / (1.0 + ratio * strength))
    out: dict[str, float] = {}
    for band, g in band_gains.items():
        if band in keys:
            out[band] = round(max(float(g), 1.0), 4)
        else:
            out[band] = round(float(g) * duck_mult, 4)
    return out


# ------------------------------------------------ Soft-Knee Saturation (Warmth) & Rhythmic Pumping


@dataclass(frozen=True)
class SoftSaturationResult:
    """Soft-knee tanh saturation over per-band token loads (replaces hard brickwall cliffs)."""

    drive: float
    warmth: float
    per_band_raw: Mapping[str, int]
    per_band_saturated: Mapping[str, int]
    per_band_headroom_ratio: Mapping[str, float]   # saturated / ceiling in [0, 1]
    per_band_harmonic_glow: Mapping[str, float]    # [0, 1] soft-knee saturation activity (warm contour signal)
    total_raw: int
    total_saturated: int
    compression_ratio: float


def soft_saturate_bands(
    raw_band_tokens: Mapping[str, int],
    rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
    *,
    drive: float = 1.25,
    warmth: float = 0.5,
) -> SoftSaturationResult:
    """Apply smooth `tanh` soft-knee saturation to per-band token budgets.

    - At `warmth=0.0`, matches dry hard-knee `multiband_compress_bands` exactly.
    - At `warmth in (0, 1]`, rounds off the sharp threshold/ceiling cliff into a smooth
      monotone `ceiling * tanh(raw * drive / ceiling)` curve that never breaches `ceiling`
      or exceeds `raw`, and emits `per_band_harmonic_glow` indicating how deeply each band
      is engaging warm `"contour"` preservation.
    """
    drv = max(0.25, min(4.0, float(drive)))
    w = max(0.0, min(1.0, float(warmth)))

    per_raw: dict[str, int] = {}
    per_sat: dict[str, int] = {}
    per_headroom: dict[str, float] = {}
    per_glow: dict[str, float] = {}

    for band, raw_val in raw_band_tokens.items():
        raw = max(0, int(raw_val))
        per_raw[band] = raw
        spec = rack.get(band, BandCompressorSpec(4_000, 3.0, 12_000))
        ceil_tok = max(1.0, float(spec.ceiling_tokens))
        if raw == 0:
            per_sat[band] = 0
            per_headroom[band] = 0.0
            per_glow[band] = 0.0
            continue

        if raw <= spec.threshold_tokens:
            hard = float(raw)
        else:
            over = raw - spec.threshold_tokens
            hard = min(ceil_tok, float(spec.threshold_tokens) + over / max(1.0, spec.ratio))

        u = (raw * drv) / ceil_tok
        soft = min(float(raw), ceil_tok * math.tanh(u))
        blended = (1.0 - w) * hard + w * soft
        sat = max(1, min(raw, int(round(blended))))

        # Smooth nonlinear compression activity: 0 in linear zone, approaches 1 deep in the knee
        knee_activity = 1.0 - (math.tanh(u) / max(1e-9, u))
        glow = round(min(1.0, max(0.0, knee_activity * (0.35 + 0.65 * w))), 4) if w > 0.0 else 0.0

        per_sat[band] = sat
        per_headroom[band] = round(min(1.0, sat / ceil_tok), 4)
        per_glow[band] = glow

    total_raw = sum(per_raw.values())
    total_sat = sum(per_sat.values())
    return SoftSaturationResult(
        drive=round(drv, 3),
        warmth=round(w, 3),
        per_band_raw=per_raw,
        per_band_saturated=per_sat,
        per_band_headroom_ratio=per_headroom,
        per_band_harmonic_glow=per_glow,
        total_raw=total_raw,
        total_saturated=total_sat,
        compression_ratio=round(total_raw / max(1, total_sat), 2),
    )


@dataclass(frozen=True)
class PumpPatternSpec:
    """Rhythmic sidechain pumping groove (Note 09: breathing within Form)."""

    name: str
    description: str
    beats_per_bar: int
    pulse_steps: tuple[int, ...]             # 16th-note indices in 0..15 where key pulse triggers
    attack: float                            # fast downward duck coeff
    release: float                           # upward recovery coeff between beats
    duck_floor: float                        # minimum gain floor for pumped pads
    ratio: float                             # ducking ratio
    form_floor: float                        # pinned floor for FORM_MINOR_BANDS when exempt_form=True
    ghost_key: bool = False                  # True = silent rhythmic key (sculpts groove without key surge)
    cross_pulse_steps: tuple[int, ...] = ()  # optional polyrhythmic secondary pulse grid


@dataclass(frozen=True)
class PumpStep:
    """Instantaneous 12-band rhythmic pumping snapshot at one bar step."""

    step: int
    beat: int                                # 1-based beat index within bar
    bar_phase: float                         # [0.0, 1.0)
    pulse_active: bool
    gain_reduction_db: float                 # <= 0.0 dB on pumped pads
    gains: Mapping[str, float]


#: Five Note-09 rhythmic pumping curves with Form exemption (`TYPES`/`CONTRACT`/`UNIT` pinned warm).
RHYTHMIC_PUMP_PATTERNS: dict[str, PumpPatternSpec] = {
    "bar_breathing": PumpPatternSpec(
        name="bar_breathing",
        description="4-beat steady breathing: pads duck on downbeats and swell smoothly between beats.",
        beats_per_bar=4,
        pulse_steps=(0, 4, 8, 12),
        attack=0.72,
        release=0.22,
        duck_floor=0.28,
        ratio=4.5,
        form_floor=0.88,
        ghost_key=False,
    ),
    "ghost_key": PumpPatternSpec(
        name="ghost_key",
        description="Silent ghost-key metronome: sculpts negative breathing space without injecting a loud key block.",
        beats_per_bar=4,
        pulse_steps=(0, 4, 8, 12),
        attack=0.80,
        release=0.26,
        duck_floor=0.22,
        ratio=5.5,
        form_floor=0.90,
        ghost_key=True,
    ),
    "fast_triage": PumpPatternSpec(
        name="fast_triage",
        description="Rapid 8th-note triage pump: snappy attack + fast release for urgent hotfix debugging.",
        beats_per_bar=4,
        pulse_steps=(0, 2, 4, 6, 8, 10, 12, 14),
        attack=0.90,
        release=0.55,
        duck_floor=0.16,
        ratio=7.0,
        form_floor=0.92,
        ghost_key=False,
    ),
    "slow_refactor": PumpPatternSpec(
        name="slow_refactor",
        description="Deep half-note exhale: slow release keeps exploration spacious while Form stays locked warm.",
        beats_per_bar=4,
        pulse_steps=(0, 8),
        attack=0.58,
        release=0.09,
        duck_floor=0.24,
        ratio=5.0,
        form_floor=0.95,
        ghost_key=False,
    ),
    "polyrhythmic": PumpPatternSpec(
        name="polyrhythmic",
        description="3-against-4 polyrhythm: Major pads breathe on 4-grid while ARCH/DEVOPS breathe on 3-grid.",
        beats_per_bar=4,
        pulse_steps=(0, 4, 8, 12),
        attack=0.75,
        release=0.24,
        duck_floor=0.26,
        ratio=5.0,
        form_floor=0.90,
        ghost_key=False,
        cross_pulse_steps=(0, 3, 6, 9, 12, 15),
    ),
}

_CROSS_PUMP_BANDS = frozenset({"INTERACTION", "ARCH", "DEVOPS"})


def evaluate_rhythmic_pump(
    pattern: str | PumpPatternSpec = "bar_breathing",
    steps: int = 16,
    *,
    base_gains: Mapping[str, float] | None = None,
    key_band: str = "MODEL",
    exempt_form: bool = True,
    ghost_intensity: float = 1.0,
) -> tuple[PumpStep, ...]:
    """Evaluate a 12-band rhythmic sidechain pumping curve over `steps` 16th-note subdivisions.

    When `exempt_form=True` (default, per Note 09 §3), `FORM_MINOR_BANDS` (`TYPES`, `CONTRACT`,
    `UNIT`) stay pinned >= `spec.form_floor` so soloists never drift off-contract during slow release.
    """
    if isinstance(pattern, str):
        key = pattern.strip().lower()
        if key not in RHYTHMIC_PUMP_PATTERNS:
            raise ValueError(
                f"Unknown pump pattern {pattern!r}. Valid patterns: {', '.join(RHYTHMIC_PUMP_PATTERNS)}"
            )
        spec = RHYTHMIC_PUMP_PATTERNS[key]
    else:
        spec = pattern

    n_steps = max(1, int(steps))
    intensity = max(0.0, min(1.0, float(ghost_intensity)))
    base = {b: max(0.0, float((base_gains or {}).get(b, 1.0))) for b in SE_BIN_KEYS}
    pulse_set = set(spec.pulse_steps)
    cross_set = set(spec.cross_pulse_steps)

    pad_env = 1.0
    cross_env = 1.0
    duck_target = max(spec.duck_floor, 1.0 / (1.0 + spec.ratio * intensity))
    out: list[PumpStep] = []

    for s in range(n_steps):
        bar_idx = s % 16
        hit = bar_idx in pulse_set
        desired_pad = duck_target if hit else 1.0
        coeff_pad = spec.attack if desired_pad < pad_env else spec.release
        pad_env = pad_env + coeff_pad * (desired_pad - pad_env)

        if cross_set:
            c_hit = bar_idx in cross_set
            desired_cross = duck_target if c_hit else 1.0
            coeff_cross = spec.attack if desired_cross < cross_env else spec.release
            cross_env = cross_env + coeff_cross * (desired_cross - cross_env)
        else:
            cross_env = pad_env

        gains: dict[str, float] = {}
        for b in SE_BIN_KEYS:
            g0 = base[b]
            if exempt_form and b in FORM_MINOR_BANDS:
                gains[b] = round(max(g0, spec.form_floor), 4)
            elif b == key_band and not spec.ghost_key:
                gains[b] = round(max(g0, 1.0) if hit else g0, 4)
            elif cross_set and b in _CROSS_PUMP_BANDS:
                gains[b] = round(max(0.0, g0 * cross_env), 4)
            else:
                gains[b] = round(max(0.0, g0 * pad_env), 4)

        beat = (bar_idx // max(1, 16 // max(1, spec.beats_per_bar))) + 1
        gr_db = round(20.0 * math.log10(max(1e-4, pad_env)), 2)
        out.append(
            PumpStep(
                step=s,
                beat=beat,
                bar_phase=round(bar_idx / 16.0, 4),
                pulse_active=hit,
                gain_reduction_db=gr_db,
                gains=gains,
            )
        )
    return tuple(out)
