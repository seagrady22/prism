"""The per-band compressor: pass under the threshold, divide the excess by the ratio, cap at the ceiling."""
from __future__ import annotations

from prism.bands import DEFAULT_MULTIBAND_RACK, SE_BIN_KEYS, BandCompressorSpec, multiband_compress_bands


def test_threshold_ratio_and_ceiling():
    rack = {"MODEL": BandCompressorSpec(threshold_tokens=100, ratio=4.0, ceiling_tokens=150)}
    out = multiband_compress_bands({"MODEL": 80}, rack)
    assert out.per_band_compressed["MODEL"] == 80 and out.per_band_gain["MODEL"] == 1.0
    out = multiband_compress_bands({"MODEL": 300}, rack)
    assert out.per_band_compressed["MODEL"] == 150  # 100 + 200/4 = 150, at the ceiling
    out = multiband_compress_bands({"MODEL": 1_000}, rack)
    assert out.per_band_compressed["MODEL"] == 150  # 100 + 900/4 = 325, capped
    assert out.raw_total == 1_000 and out.overall_ratio == round(1_000 / 150, 2)


def test_the_default_rack_covers_all_twelve_bands():
    assert len(SE_BIN_KEYS) == 12 and set(DEFAULT_MULTIBAND_RACK) == set(SE_BIN_KEYS)
