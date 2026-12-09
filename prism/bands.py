"""The twelve engineering bands and the per-band compressor the skeleton uses.

`prism.skeleton.infer_se_band` sorts each file into one band by its path. Each band then
gets its own token budget: tokens up to `threshold_tokens` pass untouched, the excess is
divided by `ratio`, and the band is capped at `ceiling_tokens`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

__all__ = [
    "SE_MAJOR_MINOR_PAIRS",
    "SE_TWELVE_BINS",
    "SE_BIN_KEYS",
    "BandCompressorSpec",
    "MultibandResult",
    "DEFAULT_MULTIBAND_RACK",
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
