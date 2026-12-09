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

from dataclasses import dataclass
from typing import Mapping, Sequence
import numpy as np

__all__ = [
    "SE_TWELVE_BINS",
    "SE_BIN_KEYS",
    "SE_MAJOR_MINOR_PAIRS",
    "ADSRCurve",
    "EQProfile",
    "EnvelopeStep",
    "CrossEnvelopeResult",
    "SidechainResult",
    "BandCompressorSpec",
    "MultibandResult",
    "PRESET_ENVELOPES",
    "DEFAULT_MULTIBAND_RACK",
    "sample_adsr",
    "evaluate_lifetime_envelope",
    "measure_lshape_efficiency",
    "cross_envelop_signal",
    "compose_enveloped_handoff",
    "sidechain_compress_signal",
    "sidechain_duck_bands",
    "multiband_compress_bands",
]

#: 6 Major (implementation) <-> 6 Minor (interface/boundary) chromatic SE bins.
SE_MAJOR_MINOR_PAIRS: tuple[tuple[str, str, str, str], ...] = (
    ("MODEL",       "Core Logic / Model",        "TYPES",       "Data Schema / Pure Types"),
    ("CONTROLLER",  "API / Controller",          "CONTRACT",    "Wire Contract / Routes"),
    ("VIEW",        "UI / View",                 "INTERACTION", "Design System / UI State"),
    ("INTEGRATION", "Integration & E2E Tests",   "UNIT",        "Unit Tests & Metests (seam interface)"),
    ("DOMAIN",      "Problem Domain",            "ARCH",        "Domain Architecture & Seams"),
    ("PROCESS",     "Team Process & Workflow",   "DEVOPS",      "DevOps, Hooks & Mechanical Walls"),
)

SE_TWELVE_BINS: dict[str, tuple[str, str]] = {}
for _maj, _maj_desc, _min, _min_desc in SE_MAJOR_MINOR_PAIRS:
    SE_TWELVE_BINS[_maj] = ("major", _maj_desc)
    SE_TWELVE_BINS[_min] = ("minor", _min_desc)

SE_BIN_KEYS: tuple[str, ...] = tuple(SE_TWELVE_BINS.keys())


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


# ------------------------------------------------ Multiband Compression


@dataclass(frozen=True)
class BandCompressorSpec:
    """Per-band threshold (tokens), compression ratio above threshold, and hard ceiling."""

    threshold_tokens: int
    ratio: float         # 1.0 = uncompressed, 4.0 = 4:1 bus compression, 10.0+ = hard limiter
    ceiling_tokens: int


@dataclass(frozen=True)
class MultibandResult:
    """Per-band compressed token allocations vs. raw input tokens."""

    raw_total: int
    compressed_total: int
    overall_ratio: float
    per_band_raw: Mapping[str, int]
    per_band_compressed: Mapping[str, int]
    per_band_gain: Mapping[str, float]


#: Default 12-band multiband compressor rack:
#: - High/Air (TYPES, CONTRACT, UNIT): light 1.15-1.5:1 compression — preserve exact seams & specs!
#: - Mid (MODEL, CONTROLLER, VIEW, DOMAIN, ARCH): moderate 3:1-4:1 compression — edit full, stub rest!
#: - Low/Sub (PROCESS, DEVOPS, INTEGRATION, INTERACTION): hard 8:1-12:1 limiter — stop doc monoliths!
DEFAULT_MULTIBAND_RACK: dict[str, BandCompressorSpec] = {
    "TYPES":       BandCompressorSpec(threshold_tokens=3_000, ratio=1.2,  ceiling_tokens=8_000),
    "CONTRACT":    BandCompressorSpec(threshold_tokens=3_000, ratio=1.15, ceiling_tokens=8_000),
    "UNIT":        BandCompressorSpec(threshold_tokens=4_000, ratio=1.5,  ceiling_tokens=10_000),
    "MODEL":       BandCompressorSpec(threshold_tokens=6_000, ratio=3.0,  ceiling_tokens=16_000),
    "CONTROLLER":  BandCompressorSpec(threshold_tokens=6_000, ratio=3.5,  ceiling_tokens=16_000),
    "VIEW":        BandCompressorSpec(threshold_tokens=5_000, ratio=3.5,  ceiling_tokens=14_000),
    "DOMAIN":      BandCompressorSpec(threshold_tokens=4_000, ratio=3.0,  ceiling_tokens=10_000),
    "ARCH":        BandCompressorSpec(threshold_tokens=3_000, ratio=4.0,  ceiling_tokens=8_000),
    "INTERACTION": BandCompressorSpec(threshold_tokens=2_500, ratio=8.0,  ceiling_tokens=6_000),
    "INTEGRATION": BandCompressorSpec(threshold_tokens=2_500, ratio=8.0,  ceiling_tokens=6_000),
    "PROCESS":     BandCompressorSpec(threshold_tokens=1_000, ratio=12.0, ceiling_tokens=2_500),
    "DEVOPS":      BandCompressorSpec(threshold_tokens=1_500, ratio=12.0, ceiling_tokens=3_500),
}


def multiband_compress_bands(
    raw_band_tokens: Mapping[str, int],
    rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
) -> MultibandResult:
    """Apply independent per-band threshold, ratio, and ceiling compression across bands.

    Unlike single-band truncation (which crushes high-value contracts equally with verbose docs),
    multiband compression hard-limits bloated low-end bands while keeping seam contracts crisp.
    """
    per_raw: dict[str, int] = {}
    per_comp: dict[str, int] = {}
    per_gain: dict[str, float] = {}

    for band, raw in raw_band_tokens.items():
        r = max(0, int(raw))
        per_raw[band] = r
        spec = rack.get(band, BandCompressorSpec(4_000, 3.0, 12_000))
        if r <= spec.threshold_tokens:
            comp = r
        else:
            excess = r - spec.threshold_tokens
            comp = round(spec.threshold_tokens + excess / max(1.0, spec.ratio))
        comp = min(comp, spec.ceiling_tokens)
        per_comp[band] = comp
        per_gain[band] = round(comp / r, 4) if r > 0 else 1.0

    raw_total = sum(per_raw.values())
    comp_total = sum(per_comp.values())
    return MultibandResult(
        raw_total=raw_total,
        compressed_total=comp_total,
        overall_ratio=round(raw_total / max(1, comp_total), 2),
        per_band_raw=per_raw,
        per_band_compressed=per_comp,
        per_band_gain=per_gain,
    )
