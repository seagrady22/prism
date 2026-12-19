// Stage 2: Pure-C extern "C" ABI wrappers for all leaf kernels.
// Compiled with -fno-exceptions -fno-rtti, libc-only, 0-import WASM safe.
#include "prism_kernels.h"

#include "bands_posture.hpp"
#include "graph_spectral.hpp"
#include "llm_band.hpp"
#include "skeleton_leaf.hpp"

extern "C" {

PRISM_API PrismStatus prism_estimate_tokens_batch(
    const PrismBytes* inputs,
    size_t count,
    uint32_t* out_tokens
) {
    if (count == 0) return PRISM_OK;
    if (!inputs || !out_tokens) return PRISM_ERR_INVALID_ARG;
    for (size_t i = 0; i < count; ++i) {
        if (inputs[i].len > 0 && !inputs[i].ptr) return PRISM_ERR_INVALID_ARG;
        out_tokens[i] = prism::skel::estimate_tokens_bytes(
            prism::ds::ByteSpan{inputs[i].ptr, inputs[i].len});
    }
    return PRISM_OK;
}

PRISM_API PrismStatus prism_split_lines_lf(
    PrismBytes src,
    size_t* out_starts,
    size_t* out_ends,
    size_t cap,
    size_t* out_count
) {
    return prism::skel::split_lines_lf(
        prism::ds::ByteSpan{src.ptr, src.len}, out_starts, out_ends, cap, out_count);
}

PRISM_API PrismStatus prism_stem_word(
    PrismBytes word,
    PrismOutBuf* out
) {
    if (!out) return PRISM_ERR_INVALID_ARG;
    if (word.len > 0 && !word.ptr) return PRISM_ERR_INVALID_ARG;
    out->len = 0;
    if (word.len == 0) return PRISM_OK;
    if (!out->ptr || out->cap < word.len) {
        out->len = word.len;
        return PRISM_ERR_BUFFER_TOO_SMALL;
    }
    size_t out_len = 0;
    if (!prism::skel::stem_word_buf(
            prism::ds::ByteSpan{word.ptr, word.len}, out->ptr, out->cap, &out_len)) {
        return PRISM_ERR_BUFFER_TOO_SMALL;
    }
    out->len = out_len;
    return PRISM_OK;
}

PRISM_API PrismStatus prism_novelty_crest_batch(
    const PrismBytes* inputs,
    size_t count,
    double* out_crests
) {
    if (count == 0) return PRISM_OK;
    if (!inputs || !out_crests) return PRISM_ERR_INVALID_ARG;
    for (size_t i = 0; i < count; ++i) {
        if (inputs[i].len > 0 && !inputs[i].ptr) return PRISM_ERR_INVALID_ARG;
        bool ok = true;
        out_crests[i] = prism::skel::novelty_crest_bytes(
            prism::ds::ByteSpan{inputs[i].ptr, inputs[i].len}, &ok);
        if (!ok) return PRISM_ERR_NOMEM;
    }
    return PRISM_OK;
}

PRISM_API PrismStatus prism_extract_terms(
    PrismBytes src,
    PrismOutBuf* out
) {
    return prism::skel::extract_terms(prism::ds::ByteSpan{src.ptr, src.len}, out);
}

PRISM_API PrismStatus prism_infer_se_band_batch(
    const PrismBytes* paths,
    const PrismBytes* sigs,
    size_t count,
    uint8_t* out_band_ids
) {
    if (count == 0) return PRISM_OK;
    if (!paths || !out_band_ids) return PRISM_ERR_INVALID_ARG;
    for (size_t i = 0; i < count; ++i) {
        if (paths[i].len > 0 && !paths[i].ptr) return PRISM_ERR_INVALID_ARG;
        prism::ds::ByteSpan sig{};
        if (sigs) {
            if (sigs[i].len > 0 && !sigs[i].ptr) return PRISM_ERR_INVALID_ARG;
            sig = prism::ds::ByteSpan{sigs[i].ptr, sigs[i].len};
        }
        bool ok = true;
        out_band_ids[i] = prism::skel::infer_se_band_one(
            prism::ds::ByteSpan{paths[i].ptr, paths[i].len}, sig, &ok);
        if (!ok) return PRISM_ERR_NOMEM;
    }
    return PRISM_OK;
}

PRISM_API PrismStatus prism_classify_pole(
    PrismBytes tok,
    uint8_t* out_pole_id
) {
    if (!out_pole_id) return PRISM_ERR_INVALID_ARG;
    if (tok.len > 0 && !tok.ptr) return PRISM_ERR_INVALID_ARG;
    *out_pole_id = prism::bands::classify_pole(prism::ds::ByteSpan{tok.ptr, tok.len});
    return PRISM_OK;
}

PRISM_API PrismStatus prism_compute_text_spectrum(
    PrismBytes src,
    PrismBytes path,
    PrismSpectrumResult* out
) {
    return prism::bands::compute_text_spectrum(
        prism::ds::ByteSpan{src.ptr, src.len},
        prism::ds::ByteSpan{path.ptr, path.len},
        out);
}

PRISM_API PrismStatus prism_compute_text_spectrum_batch(
    const PrismBytes* srcs,
    const PrismBytes* paths,
    size_t count,
    PrismSpectrumResult* out_results
) {
    if (count == 0) return PRISM_OK;
    if (!srcs || !paths || !out_results) return PRISM_ERR_INVALID_ARG;
    for (size_t i = 0; i < count; ++i) {
        PrismStatus st = prism::bands::compute_text_spectrum(
            prism::ds::ByteSpan{srcs[i].ptr, srcs[i].len},
            prism::ds::ByteSpan{paths[i].ptr, paths[i].len},
            &out_results[i]);
        if (st != PRISM_OK) return st;
    }
    return PRISM_OK;
}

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
) {
    return prism::bands::assess_security_posture(
        paths, srcs, file_defect_counts, file_count, total_defects,
        dependency_cycles, top_hotspots, out, out_hotspots, hotspots_cap,
        out_tb_hotspots, tb_hotspots_cap);
}

PRISM_API PrismStatus prism_count_llm_content_hits(
    PrismBytes text,
    uint32_t out_counts[12]
) {
    if (!out_counts) return PRISM_ERR_INVALID_ARG;
    return prism::llm::count_llm_content_hits(
        prism::ds::ByteSpan{text.ptr, text.len}, out_counts, 0);
}

PRISM_API PrismStatus prism_infer_llm_band_batch(
    const PrismBytes* paths,
    const PrismBytes* srcs,
    const PrismBytes* titles,
    const PrismBytes* vertex_hints,
    size_t count,
    uint8_t* out_band_ids
) {
    if (count == 0) return PRISM_OK;
    if (!paths || !out_band_ids) return PRISM_ERR_INVALID_ARG;
    prism::llm::LlmBandScratch sc;
    for (size_t i = 0; i < count; ++i) {
        if (paths[i].len > 0 && !paths[i].ptr) return PRISM_ERR_INVALID_ARG;
        prism::ds::ByteSpan s{}, t{}, v{};
        if (srcs) {
            if (srcs[i].len > 0 && !srcs[i].ptr) return PRISM_ERR_INVALID_ARG;
            s = prism::ds::ByteSpan{srcs[i].ptr, srcs[i].len};
        }
        if (titles) {
            if (titles[i].len > 0 && !titles[i].ptr) return PRISM_ERR_INVALID_ARG;
            t = prism::ds::ByteSpan{titles[i].ptr, titles[i].len};
        }
        if (vertex_hints) {
            if (vertex_hints[i].len > 0 && !vertex_hints[i].ptr) return PRISM_ERR_INVALID_ARG;
            v = prism::ds::ByteSpan{vertex_hints[i].ptr, vertex_hints[i].len};
        }
        PrismStatus st = prism::llm::infer_llm_band_one_scratch(
            prism::ds::ByteSpan{paths[i].ptr, paths[i].len}, s, t, v, sc, &out_band_ids[i]);
        if (st != PRISM_OK) return st;
    }
    return PRISM_OK;
}

PRISM_API PrismStatus prism_householder_tridiag(
    size_t n,
    const double* mat_rowmajor,
    double* out_d,
    double* out_e,
    double* out_q_cols
) {
    return prism::spectral::householder_tridiag(n, mat_rowmajor, out_d, out_e, out_q_cols);
}

PRISM_API PrismStatus prism_tridiag_ql_eigh(
    size_t n,
    const double* diag,
    const double* offdiag,
    const double* q_cols_or_null,
    int32_t max_iter,
    double* out_evals,
    double* out_evecs_rowmajor
) {
    return prism::spectral::tridiag_ql_eigh(
        n, diag, offdiag, q_cols_or_null, max_iter, out_evals, out_evecs_rowmajor);
}

PRISM_API PrismStatus prism_eigh(
    size_t n,
    const double* mat_rowmajor,
    double* out_evals,
    double* out_evecs_rowmajor
) {
    return prism::spectral::eigh(n, mat_rowmajor, out_evals, out_evecs_rowmajor);
}

PRISM_API PrismStatus prism_tarjan_sccs(
    size_t n,
    const uint32_t* row_ptr,
    const uint32_t* col_idx,
    uint32_t* out_nodes,
    size_t nodes_cap,
    uint32_t* out_scc_offsets,
    size_t offsets_cap,
    size_t* out_num_sccs
) {
    return prism::spectral::tarjan_sccs(
        n, row_ptr, col_idx, out_nodes, nodes_cap, out_scc_offsets, offsets_cap, out_num_sccs);
}

} /* extern "C" */
