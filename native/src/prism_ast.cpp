// Stage 3: Pure-C extern "C" ABI v1 wrappers for Flat SoA Python AST Tape IR,
// defect scanner (B), Python skeletonizer, and AST seam-edge extractor (Python A).
// libc-only, -fno-exceptions, -fno-rtti, -ffp-contract=off.
#include "ast_tape.h"
#include "ast_defects.hpp"
#include "ast_skeleton.hpp"

extern "C" PRISM_API PrismStatus prism_scan_python_defects_tape(
    const PrismAstTape* tape,
    PrismDefectBatchOut* out
) {
    return prism::ast_def::scan_python_defects_tape_one(tape, out);
}

extern "C" PRISM_API PrismStatus prism_scan_python_defects_tape_batch(
    const PrismAstTape* tapes,
    size_t tape_count,
    size_t max_findings,
    PrismDefectBatchOut* out
) {
    return prism::ast_def::scan_python_defects_tape_batch(tapes, tape_count, max_findings, out);
}

extern "C" PRISM_API void prism_free_defect_batch(PrismDefectBatchOut* out) {
    if (!out) return;
    if (out->items) prism::rt::free_bytes(out->items);
    if (out->str_buf) prism::rt::free_bytes(out->str_buf);
    out->items = nullptr;
    out->count = 0u;
    out->str_buf = nullptr;
    out->str_len = 0u;
}

extern "C" PRISM_API PrismStatus prism_extract_python_skeleton_tape(
    const PrismAstTape* tape,
    uint32_t options,
    PrismSkelBatchOut* out
) {
    return prism::ast_skel::extract_python_skeleton_tape(tape, options, out);
}

extern "C" PRISM_API void prism_free_skel_batch(PrismSkelBatchOut* out) {
    if (!out) return;
    if (out->items) prism::rt::free_bytes(out->items);
    if (out->str_buf) prism::rt::free_bytes(out->str_buf);
    out->items = nullptr;
    out->count = 0u;
    out->str_buf = nullptr;
    out->str_len = 0u;
}

extern "C" PRISM_API PrismStatus prism_extract_ast_seam_edges_tape(
    const PrismAstTape* tapes,
    size_t file_count,
    const PrismSeamEventIn* events,
    size_t event_count,
    const PrismBytes* stdlib_mod_names,
    size_t stdlib_count,
    PrismSeamEdgeBatchOut* out
) {
    return prism::ast_skel::extract_ast_seam_edges_tape(
        tapes, file_count, events, event_count, stdlib_mod_names, stdlib_count, out
    );
}

extern "C" PRISM_API void prism_free_seam_batch(PrismSeamEdgeBatchOut* out) {
    if (!out) return;
    if (out->items) prism::rt::free_bytes(out->items);
    if (out->str_buf) prism::rt::free_bytes(out->str_buf);
    out->items = nullptr;
    out->count = 0u;
    out->str_buf = nullptr;
    out->str_len = 0u;
}
