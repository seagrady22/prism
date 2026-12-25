/* Pure-C versioned ABI v1 declarations for Prism Stage 2 leaf kernels.
 *
 * Rules:
 *   - No C++ headers, no exceptions, no RTTI, no std::span across this seam.
 *   - Every top-level versioned ABI struct (`PrismAbiInfo`, `PrismSpectrumResult`,
 *     `PrismPostureResult`) carries `struct_size` as its first field.
 *     Embedded fixed sub-structs (`PrismChromaticPairResult`, `PrismPostureHotspot`)
 *     are versioned via their enclosing `PrismPostureResult`.
 *   - Caller-allocated buffers avoid heap crossings on hot paths.
 */
#ifndef PRISM_NATIVE_INCLUDE_KERNELS_H
#define PRISM_NATIVE_INCLUDE_KERNELS_H

#include "abi.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Exact SE_BIN_KEYS order from prism/bands.py */
enum PrismSeBandId {
    PRISM_BAND_MODEL = 0,
    PRISM_BAND_TYPES = 1,
    PRISM_BAND_CONTROLLER = 2,
    PRISM_BAND_CONTRACT = 3,
    PRISM_BAND_VIEW = 4,
    PRISM_BAND_INTERACTION = 5,
    PRISM_BAND_INTEGRATION = 6,
    PRISM_BAND_UNIT = 7,
    PRISM_BAND_DOMAIN = 8,
    PRISM_BAND_ARCH = 9,
    PRISM_BAND_PROCESS = 10,
    PRISM_BAND_DEVOPS = 11
};

/* Exact _POLES_12 order from prism/bands.py */
enum PrismPoleId {
    PRISM_POLE_ENT = 0,
    PRISM_POLE_SET = 1,
    PRISM_POLE_BND = 2,
    PRISM_POLE_GEN = 3,
    PRISM_POLE_TRN = 4,
    PRISM_POLE_END = 5,
    PRISM_POLE_LNK = 6,
    PRISM_POLE_SEP = 7,
    PRISM_POLE_ORD = 8,
    PRISM_POLE_MAG = 9,
    PRISM_POLE_TRU = 10,
    PRISM_POLE_ERR = 11
};

enum PrismRiskTierId {
    PRISM_RISK_LOW = 0,
    PRISM_RISK_ELEVATED = 1,
    PRISM_RISK_HIGH = 2
};

enum PrismPresetId {
    PRISM_PRESET_LEAN_POCKET = 0,
    PRISM_PRESET_SEAM_SHIELD = 1,
    PRISM_PRESET_DECOMPRESSED_FOCUS = 2
};

enum PrismPairStatusId {
    PRISM_PAIR_DARK = 0,
    PRISM_PAIR_OPEN_MAJOR_ONLY = 1,
    PRISM_PAIR_MINOR_ONLY = 2,
    PRISM_PAIR_CLOSED = 3
};

typedef struct PrismSpectrumResult {
    uint32_t struct_size;
    uint32_t lex_tokens;
    uint32_t semantic_tokens;
    uint8_t risk_tier;
    uint8_t recommended_preset;
    uint8_t reserved[2];
    double shannon_entropy_h;
    double bnd_pct;
    double pressure_pct;
    double tru_mag_pct;
    double rework_risk_r;
    double risk_score;
    double est_rework_prob;
    double pole_shares[12];
} PrismSpectrumResult;

typedef struct PrismChromaticPairResult {
    uint8_t major_band;
    uint8_t minor_band;
    uint8_t status;
    uint8_t reserved;
    uint32_t major_files;
    uint32_t minor_files;
    uint32_t defects;
    double major_token_pct;
    double minor_token_pct;
    double minor_share_of_pair_pct;
    double bnd_pct;
    double pressure_to_bnd_r;
} PrismChromaticPairResult;

typedef struct PrismPostureHotspot {
    uint32_t file_index;
    uint32_t semantic_tokens;
    uint8_t band;
    uint8_t is_trust_boundary;
    uint8_t reserved[6];
    double risk_score;
    double pressure_to_bnd_r;
    double bnd_pct;
    double pressure_pct;
} PrismPostureHotspot;

typedef struct PrismPostureResult {
    uint32_t struct_size;
    int32_t white_light_score;
    int32_t trust_boundary_score;
    int32_t structural_integrity_score;
    uint8_t white_light_grade;
    uint8_t trust_boundary_grade;
    uint8_t structural_integrity_grade;
    uint8_t reserved;
    uint32_t trust_boundary_files;
    uint32_t prod_files;
    uint32_t dependency_cycles;
    uint32_t hotspot_count;
    uint32_t tb_hotspot_count;
    double trust_boundary_bnd_pct;
    double trust_boundary_r;
    double trust_boundary_tru_err_pct;
    double major_band_pct;
    double minor_band_pct;
    double shannon_entropy_h;
    double bnd_pct;
    double pressure_pct;
    double pressure_to_bnd_r;
    double tru_pct;
    double err_pct;
    double ord_pct;
    double mean_risk_score;
    double high_risk_file_pct;
    double elevated_risk_file_pct;
    double unit_band_pct;
    double se_band_pcts[12];
    double poles_12_pct[12];
    PrismChromaticPairResult chromatic_pairs[6];
} PrismPostureResult;

/* --- Skeleton leaf kernels (prism/skeleton_types.py) --- */
PRISM_API PrismStatus prism_estimate_tokens_batch(
    const PrismBytes* inputs,
    size_t count,
    uint32_t* out_tokens
);

PRISM_API PrismStatus prism_split_lines_lf(
    PrismBytes src,
    size_t* out_starts,
    size_t* out_ends,
    size_t cap,
    size_t* out_count
);

PRISM_API PrismStatus prism_stem_word(
    PrismBytes word,
    PrismOutBuf* out
);

PRISM_API PrismStatus prism_novelty_crest_batch(
    const PrismBytes* inputs,
    size_t count,
    double* out_crests
);

PRISM_API PrismStatus prism_extract_terms(
    PrismBytes src,
    PrismOutBuf* out
);

PRISM_API PrismStatus prism_infer_se_band_batch(
    const PrismBytes* paths,
    const PrismBytes* sigs,
    size_t count,
    uint8_t* out_band_ids
);

/* --- Bands 12-pole spectrum + security posture (prism/bands.py, prism/defects.py) --- */
PRISM_API PrismStatus prism_classify_pole(
    PrismBytes tok,
    uint8_t* out_pole_id
);

PRISM_API PrismStatus prism_compute_text_spectrum(
    PrismBytes src,
    PrismBytes path,
    PrismSpectrumResult* out
);

PRISM_API PrismStatus prism_compute_text_spectrum_batch(
    const PrismBytes* srcs,
    const PrismBytes* paths,
    size_t count,
    PrismSpectrumResult* out_results
);

PRISM_API PrismStatus prism_assess_security_posture(
    const PrismBytes* paths,
    const PrismBytes* srcs,
    const uint32_t* file_defect_counts,
    size_t file_count,
    uint32_t total_defects,
    uint32_t dependency_cycles,
    uint32_t top_hotspots,
    PrismPostureResult* out,
    PrismPostureHotspot* out_hotspots,
    size_t hotspots_cap,
    PrismPostureHotspot* out_tb_hotspots,
    size_t tb_hotspots_cap
);

/* --- LLM 12-band classifier (prism/llm_anatomy.py) --- */
PRISM_API PrismStatus prism_count_llm_content_hits(
    PrismBytes text,
    uint32_t out_counts[12]
);

PRISM_API PrismStatus prism_infer_llm_band_batch(
    const PrismBytes* paths,
    const PrismBytes* srcs,
    const PrismBytes* titles,
    const PrismBytes* vertex_hints,
    size_t count,
    uint8_t* out_band_ids
);

/* --- Spectral eigensolver & Tarjan SCC (prism/eidophone.py, prism/_numeric.py) --- */
PRISM_API PrismStatus prism_householder_tridiag(
    size_t n,
    const double* mat_rowmajor,
    double* out_d,
    double* out_e,
    double* out_q_cols
);

PRISM_API PrismStatus prism_tridiag_ql_eigh(
    size_t n,
    const double* diag,
    const double* offdiag,
    const double* q_cols_or_null,
    int32_t max_iter,
    double* out_evals,
    double* out_evecs_rowmajor
);

PRISM_API PrismStatus prism_eigh(
    size_t n,
    const double* mat_rowmajor,
    double* out_evals,
    double* out_evecs_rowmajor
);

PRISM_API PrismStatus prism_tarjan_sccs(
    size_t n,
    const uint32_t* row_ptr,
    const uint32_t* col_idx,
    uint32_t* out_nodes,
    size_t nodes_cap,
    uint32_t* out_scc_offsets,
    size_t offsets_cap,
    size_t* out_num_sccs
);

#ifdef __cplusplus
} /* extern "C" */
#endif

#endif /* PRISM_NATIVE_INCLUDE_KERNELS_H */
