//! Prism 12-Band SE Multiband Compressor Rack.
//!
//! Implements 1-to-1 mathematical parity with `prism/envelope.py::DEFAULT_MULTIBAND_RACK`
//! and `multiband_compress_bands`.

use std::collections::BTreeMap;

/// Per-band threshold (tokens), compression ratio above threshold, and hard ceiling.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct BandCompressorSpec {
    pub threshold_tokens: usize,
    pub ratio: f64,
    pub ceiling_tokens: usize,
}

/// Per-band compressed token allocations vs. raw input tokens.
#[derive(Debug, Clone)]
#[allow(dead_code)]
pub struct MultibandResult {
    pub raw_total: usize,
    pub compressed_total: usize,
    pub overall_ratio: f64,
    pub per_band_raw: BTreeMap<String, usize>,
    pub per_band_compressed: BTreeMap<String, usize>,
    pub per_band_gain: BTreeMap<String, f64>,
}

/// Lookup the default 12-band multiband compressor specification for an SE band.
/// Mirrors `prism/envelope.py::DEFAULT_MULTIBAND_RACK`.
pub fn default_band_spec(band: &str) -> BandCompressorSpec {
    match band {
        "TYPES" => BandCompressorSpec {
            threshold_tokens: 3_000,
            ratio: 1.2,
            ceiling_tokens: 8_000,
        },
        "CONTRACT" => BandCompressorSpec {
            threshold_tokens: 3_000,
            ratio: 1.15,
            ceiling_tokens: 8_000,
        },
        "UNIT" => BandCompressorSpec {
            threshold_tokens: 4_000,
            ratio: 1.5,
            ceiling_tokens: 10_000,
        },
        "MODEL" => BandCompressorSpec {
            threshold_tokens: 6_000,
            ratio: 3.0,
            ceiling_tokens: 16_000,
        },
        "CONTROLLER" => BandCompressorSpec {
            threshold_tokens: 6_000,
            ratio: 3.5,
            ceiling_tokens: 16_000,
        },
        "VIEW" => BandCompressorSpec {
            threshold_tokens: 5_000,
            ratio: 3.5,
            ceiling_tokens: 14_000,
        },
        "DOMAIN" => BandCompressorSpec {
            threshold_tokens: 4_000,
            ratio: 3.0,
            ceiling_tokens: 10_000,
        },
        "ARCH" => BandCompressorSpec {
            threshold_tokens: 3_000,
            ratio: 4.0,
            ceiling_tokens: 8_000,
        },
        "INTERACTION" => BandCompressorSpec {
            threshold_tokens: 2_500,
            ratio: 8.0,
            ceiling_tokens: 6_000,
        },
        "INTEGRATION" => BandCompressorSpec {
            threshold_tokens: 2_500,
            ratio: 8.0,
            ceiling_tokens: 6_000,
        },
        "PROCESS" => BandCompressorSpec {
            threshold_tokens: 1_000,
            ratio: 12.0,
            ceiling_tokens: 2_500,
        },
        "DEVOPS" => BandCompressorSpec {
            threshold_tokens: 1_500,
            ratio: 12.0,
            ceiling_tokens: 3_500,
        },
        _ => BandCompressorSpec {
            threshold_tokens: 4_000,
            ratio: 3.0,
            ceiling_tokens: 12_000,
        },
    }
}

/// Round a float to `decimals` decimal places using banker's rounding (matching Python `round`).
pub fn round_py(val: f64, decimals: u32) -> f64 {
    let factor = 10_f64.powi(decimals as i32);
    (val * factor).round_ties_even() / factor
}

/// Apply independent per-band threshold, ratio, and ceiling compression across bands.
/// Matches `prism/envelope.py::multiband_compress_bands`.
pub fn multiband_compress_bands(raw_band_tokens: &BTreeMap<String, usize>) -> MultibandResult {
    let mut per_raw = BTreeMap::new();
    let mut per_comp = BTreeMap::new();
    let mut per_gain = BTreeMap::new();

    for (band, &raw) in raw_band_tokens {
        per_raw.insert(band.clone(), raw);
        let spec = default_band_spec(band);
        let mut comp = if raw <= spec.threshold_tokens {
            raw
        } else {
            let excess = (raw - spec.threshold_tokens) as f64;
            (spec.threshold_tokens as f64 + excess / spec.ratio.max(1.0)).round_ties_even() as usize
        };
        comp = comp.min(spec.ceiling_tokens);
        per_comp.insert(band.clone(), comp);
        let gain = if raw > 0 {
            round_py(comp as f64 / raw as f64, 4)
        } else {
            1.0
        };
        per_gain.insert(band.clone(), gain);
    }

    let raw_total: usize = per_raw.values().sum();
    let compressed_total: usize = per_comp.values().sum();
    let overall_ratio = round_py(raw_total as f64 / compressed_total.max(1) as f64, 2);

    MultibandResult {
        raw_total,
        compressed_total,
        overall_ratio,
        per_band_raw: per_raw,
        per_band_compressed: per_comp,
        per_band_gain: per_gain,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hard_limits_low_bands_while_preserving_contracts() {
        let mut raw = BTreeMap::new();
        raw.insert("CONTRACT".to_string(), 2_500);
        raw.insert("PROCESS".to_string(), 20_000);
        let res = multiband_compress_bands(&raw);
        assert_eq!(res.per_band_compressed["CONTRACT"], 2_500);
        assert_eq!(res.per_band_compressed["PROCESS"], 2_500);
        assert!(res.overall_ratio > 4.0);
    }
}
