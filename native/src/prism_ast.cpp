// Stage 3: Pure-C extern "C" ABI v1 wrappers for Flat SoA Python AST Tape IR,
// defect scanner (B), Python skeletonizer, and AST seam-edge extractor (Python A).
// libc-only, -fno-exceptions, -fno-rtti, -ffp-contract=off.
#include "ast_tape.h"
#include "ast_defects.hpp"
#include "ast_skeleton.hpp"
#if defined(PRISM_BUILD_WITH_STAGE4)
#  include "py_emit_tape.hpp"
#  include "py_imports.hpp"
#  include "scar_scanners.hpp"
#endif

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

#if defined(PRISM_BUILD_WITH_STAGE4)

struct PrismOwnedTape {
    prism::py::OwnedPrismTape inner;
    static void* operator new(size_t, void* p) noexcept { return p; }
    static void operator delete(void*, void*) noexcept {}
};

static PrismOwnedTape* alloc_owned_tape() noexcept {
    void* mem = prism::rt::alloc_bytes(sizeof(PrismOwnedTape));
    if (!mem) return nullptr;
    return new (mem) PrismOwnedTape();
}

static void destroy_owned_tape(PrismOwnedTape* p) noexcept {
    if (!p) return;
    p->~PrismOwnedTape();
    prism::rt::free_bytes(p);
}

static void free_owned_tape_array(PrismOwnedTape** arr, size_t n) noexcept {
    if (!arr) return;
    for (size_t i = 0; i < n; ++i) {
        if (arr[i]) destroy_owned_tape(arr[i]);
    }
    prism::rt::free_bytes(arr);
}

extern "C" PRISM_API PrismStatus prism_parse_py_to_tape(
    PrismBytes path,
    PrismBytes src,
    uint32_t parse_flags,
    uint32_t explicit_band_id,
    PrismOwnedTape** out_tape
) {
    if (!out_tape) return PRISM_ERR_INVALID_ARG;
    *out_tape = nullptr;
    PrismOwnedTape* ot = alloc_owned_tape();
    if (!ot) return PRISM_ERR_NOMEM;
    uint32_t core_flags = parse_flags & ~PRISM_PARSE_FLAG_SKIP_PARSE;
    PrismStatus st = prism::py::parse_py_to_owned_tape(
        prism::ds::ByteSpan{path.ptr, path.len},
        prism::ds::ByteSpan{src.ptr, src.len},
        core_flags,
        explicit_band_id,
        ot->inner
    );
    if (st != PRISM_OK) {
        destroy_owned_tape(ot);
        return st;
    }
    *out_tape = ot;
    return PRISM_OK;
}

extern "C" PRISM_API const PrismAstTape* prism_owned_tape_view(const PrismOwnedTape* t) {
    return t ? &t->inner.tape : nullptr;
}

extern "C" PRISM_API void prism_free_owned_tape(PrismOwnedTape* t) {
    destroy_owned_tape(t);
}

extern "C" PRISM_API PrismStatus prism_scan_python_defects_raw_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    size_t max_findings,
    PrismDefectBatchOut* out,
    uint8_t* out_file_status
) {
    if (!out || out->struct_size < sizeof(PrismDefectBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr; out->count = 0; out->str_buf = nullptr; out->str_len = 0;
    if (file_count == 0) return PRISM_OK;
    if (!files || !out_file_status) return PRISM_ERR_INVALID_ARG;
    if (file_count > 0xFFFFFFFFu ||
        file_count > static_cast<size_t>(-1) / sizeof(PrismOwnedTape*) ||
        file_count > static_cast<size_t>(-1) / sizeof(PrismAstTape) ||
        file_count > static_cast<size_t>(-1) / sizeof(uint32_t)) {
        return PRISM_ERR_OVERFLOW;
    }
    for (size_t i = 0; i < file_count; ++i) {
        if (files[i].struct_size < sizeof(PrismRawPyFileIn)) return PRISM_ERR_ABI_MISMATCH;
    }

    prism::rt::mem_set(out_file_status, 0, file_count);
    PrismOwnedTape** owned = static_cast<PrismOwnedTape**>(
        prism::rt::alloc_bytes(file_count * sizeof(PrismOwnedTape*)));
    PrismAstTape* tapes = static_cast<PrismAstTape*>(
        prism::rt::alloc_bytes(file_count * sizeof(PrismAstTape)));
    uint32_t* taped_orig_idx = static_cast<uint32_t*>(
        prism::rt::alloc_bytes(file_count * sizeof(uint32_t)));
    if (!owned || !tapes || !taped_orig_idx) {
        if (owned) prism::rt::free_bytes(owned);
        if (tapes) prism::rt::free_bytes(tapes);
        if (taped_orig_idx) prism::rt::free_bytes(taped_orig_idx);
        return PRISM_ERR_NOMEM;
    }
    prism::rt::mem_set(owned, 0, file_count * sizeof(PrismOwnedTape*));

    size_t taped_count = 0;
    bool any_fallback = false;
    for (size_t i = 0; i < file_count; ++i) {
        const PrismRawPyFileIn& f = files[i];
        if (f.src.len == 0) {
            out_file_status[i] = 0u;
            continue;
        }
        PrismOwnedTape* ot = alloc_owned_tape();
        if (!ot) {
            free_owned_tape_array(owned, file_count);
            prism::rt::free_bytes(tapes);
            prism::rt::free_bytes(taped_orig_idx);
            return PRISM_ERR_NOMEM;
        }
        uint32_t pf = (f.flags & ~PRISM_PARSE_FLAG_SKIP_PARSE) | PRISM_PARSE_FLAG_DEFECTS;
        PrismStatus pst = prism::py::parse_py_to_owned_tape(
            prism::ds::ByteSpan{f.path.ptr, f.path.len},
            prism::ds::ByteSpan{f.src.ptr, f.src.len},
            pf,
            f.explicit_band_id,
            ot->inner
        );
        if (pst == PRISM_ERR_NOMEM || pst == PRISM_ERR_OVERFLOW || pst == PRISM_ERR_INVALID_ARG) {
            destroy_owned_tape(ot);
            free_owned_tape_array(owned, file_count);
            prism::rt::free_bytes(tapes);
            prism::rt::free_bytes(taped_orig_idx);
            return pst;
        }
        if (pst != PRISM_OK) {
            destroy_owned_tape(ot);
            out_file_status[i] = 1u;
            any_fallback = true;
            continue;
        }
        owned[i] = ot;
        tapes[taped_count] = ot->inner.tape;
        taped_orig_idx[taped_count] = static_cast<uint32_t>(i);
        ++taped_count;
    }

    PrismStatus st = PRISM_OK;
    if (taped_count > 0) {
        uint8_t* taped_status = static_cast<uint8_t*>(prism::rt::alloc_bytes(taped_count));
        if (!taped_status) {
            free_owned_tape_array(owned, file_count);
            prism::rt::free_bytes(tapes);
            prism::rt::free_bytes(taped_orig_idx);
            return PRISM_ERR_NOMEM;
        }
        size_t c_cap = any_fallback ? 0u : max_findings;
        st = prism::ast_def::scan_python_defects_tape_batch_ex(tapes, taped_count, c_cap, out, taped_status);
        if (st == PRISM_OK) {
            for (size_t k = 0; k < out->count; ++k) {
                uint32_t ti = out->items[k].file_index;
                if (ti < taped_count) out->items[k].file_index = taped_orig_idx[ti];
            }
            for (size_t k = 0; k < taped_count; ++k) {
                if (taped_status[k] != 0u) out_file_status[taped_orig_idx[k]] = taped_status[k];
            }
        }
        prism::rt::free_bytes(taped_status);
    }
    free_owned_tape_array(owned, file_count);
    prism::rt::free_bytes(tapes);
    prism::rt::free_bytes(taped_orig_idx);
    return st;
}

extern "C" PRISM_API PrismStatus prism_extract_python_skeleton_raw(
    const PrismRawPyFileIn* file,
    uint32_t options,
    PrismSkelBatchOut* out
) {
    if (!out || out->struct_size < sizeof(PrismSkelBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr; out->count = 0; out->str_buf = nullptr; out->str_len = 0;
    if (!file) return PRISM_ERR_INVALID_ARG;
    if (file->struct_size < sizeof(PrismRawPyFileIn)) return PRISM_ERR_ABI_MISMATCH;
    if (file->src.len == 0) return PRISM_OK;
    PrismOwnedTape* ot = alloc_owned_tape();
    if (!ot) return PRISM_ERR_NOMEM;
    uint32_t pf = (file->flags & ~PRISM_PARSE_FLAG_SKIP_PARSE) | PRISM_PARSE_FLAG_SKELETON;
    PrismStatus pst = prism::py::parse_py_to_owned_tape(
        prism::ds::ByteSpan{file->path.ptr, file->path.len},
        prism::ds::ByteSpan{file->src.ptr, file->src.len},
        pf,
        file->explicit_band_id,
        ot->inner
    );
    if (pst != PRISM_OK) {
        destroy_owned_tape(ot);
        return pst;
    }
    PrismStatus st = prism::ast_skel::extract_python_skeleton_tape(&ot->inner.tape, options, out);
    destroy_owned_tape(ot);
    return st;
}

extern "C" PRISM_API PrismStatus prism_extract_python_skeleton_raw_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    uint32_t options,
    PrismSkelBatchOut* out_batches,
    uint8_t* out_file_status
) {
    if (file_count == 0) return PRISM_OK;
    if (!files || !out_batches || !out_file_status) return PRISM_ERR_INVALID_ARG;
    for (size_t i = 0; i < file_count; ++i) {
        if (out_batches[i].struct_size < sizeof(PrismSkelBatchOut)) return PRISM_ERR_ABI_MISMATCH;
        out_batches[i].items = nullptr;
        out_batches[i].count = 0;
        out_batches[i].str_buf = nullptr;
        out_batches[i].str_len = 0;
        out_file_status[i] = 0u;
    }
    for (size_t i = 0; i < file_count; ++i) {
        PrismStatus st = prism_extract_python_skeleton_raw(&files[i], options, &out_batches[i]);
        if (st == PRISM_ERR_NOMEM || st == PRISM_ERR_OVERFLOW || st == PRISM_ERR_INVALID_ARG || st == PRISM_ERR_ABI_MISMATCH) {
            prism_free_skel_batches(out_batches, file_count);
            return st;
        }
        if (st != PRISM_OK) {
            out_file_status[i] = 1u;
        }
    }
    return PRISM_OK;
}

extern "C" PRISM_API void prism_free_skel_batches(PrismSkelBatchOut* batches, size_t count) {
    if (!batches) return;
    for (size_t i = 0; i < count; ++i) {
        prism_free_skel_batch(&batches[i]);
    }
}

extern "C" PRISM_API PrismStatus prism_extract_py_imports_raw_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    PrismPyImportBatchOut* out,
    uint8_t* out_file_status
) {
    return prism::py::extract_py_imports_raw_batch(files, file_count, out, out_file_status);
}

extern "C" PRISM_API void prism_free_py_import_batch(PrismPyImportBatchOut* out) {
    if (!out) return;
    if (out->items) prism::rt::free_bytes(out->items);
    if (out->str_buf) prism::rt::free_bytes(out->str_buf);
    out->items = nullptr; out->count = 0; out->str_buf = nullptr; out->str_len = 0;
}

extern "C" PRISM_API PrismStatus prism_extract_ast_seam_edges_raw(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const PrismSeamEventIn* events,
    size_t event_count,
    const PrismBytes* stdlib_mod_names,
    size_t stdlib_count,
    PrismSeamEdgeBatchOut* out,
    uint8_t* out_file_status
) {
    if (!out || out->struct_size < sizeof(PrismSeamEdgeBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr; out->count = 0; out->str_buf = nullptr; out->str_len = 0;
    if (file_count == 0 || event_count == 0) return PRISM_OK;
    if (!files || !events || !out_file_status) return PRISM_ERR_INVALID_ARG;

    if (file_count > 0xFFFFFFFFu ||
        file_count > static_cast<size_t>(-1) / sizeof(PrismOwnedTape*) ||
        file_count > static_cast<size_t>(-1) / sizeof(PrismAstTape)) {
        return PRISM_ERR_OVERFLOW;
    }
    for (size_t i = 0; i < file_count; ++i) {
        if (files[i].struct_size < sizeof(PrismRawPyFileIn)) return PRISM_ERR_ABI_MISMATCH;
    }
    prism::rt::mem_set(out_file_status, 0, file_count);
    PrismOwnedTape** owned = static_cast<PrismOwnedTape**>(
        prism::rt::alloc_bytes(file_count * sizeof(PrismOwnedTape*)));
    PrismAstTape* tapes = static_cast<PrismAstTape*>(
        prism::rt::alloc_bytes(file_count * sizeof(PrismAstTape)));
    if (!owned || !tapes) {
        if (owned) prism::rt::free_bytes(owned);
        if (tapes) prism::rt::free_bytes(tapes);
        return PRISM_ERR_NOMEM;
    }
    prism::rt::mem_set(owned, 0, file_count * sizeof(PrismOwnedTape*));
    prism::rt::mem_set(tapes, 0, file_count * sizeof(PrismAstTape));

    for (size_t i = 0; i < file_count; ++i) {
        const PrismRawPyFileIn& f = files[i];
        tapes[i].struct_size = sizeof(PrismAstTape);
        tapes[i].path = f.path;
        if (f.flags & PRISM_PARSE_FLAG_NOT_IN_CORPUS) {
            tapes[i].flags = PRISM_TAPE_F_NOT_IN_CORPUS;
            continue;
        }
        if ((f.flags & PRISM_PARSE_FLAG_SKIP_PARSE) || f.src.len == 0) {
            continue;
        }
        PrismOwnedTape* ot = alloc_owned_tape();
        if (!ot) {
            free_owned_tape_array(owned, file_count);
            prism::rt::free_bytes(tapes);
            return PRISM_ERR_NOMEM;
        }
        uint32_t pf = f.flags & (PRISM_PARSE_FLAG_PY310_UNPARSE | PRISM_PARSE_FLAG_MAX_PY310 |
                                 PRISM_PARSE_FLAG_MAX_PY311 | PRISM_PARSE_FLAG_MAX_PY312);
        PrismStatus pst = prism::py::parse_py_to_owned_tape(
            prism::ds::ByteSpan{f.path.ptr, f.path.len},
            prism::ds::ByteSpan{f.src.ptr, f.src.len},
            pf,
            0u,
            ot->inner
        );
        if (pst == PRISM_ERR_NOMEM || pst == PRISM_ERR_OVERFLOW || pst == PRISM_ERR_INVALID_ARG) {
            destroy_owned_tape(ot);
            free_owned_tape_array(owned, file_count);
            prism::rt::free_bytes(tapes);
            return pst;
        }
        if (pst != PRISM_OK) {
            destroy_owned_tape(ot);
            out_file_status[i] = 1u;
            continue;
        }
        owned[i] = ot;
        tapes[i] = ot->inner.tape;
    }

    PrismStatus st = prism::ast_skel::extract_ast_seam_edges_tape(
        tapes, file_count, events, event_count, stdlib_mod_names, stdlib_count, out
    );
    free_owned_tape_array(owned, file_count);
    prism::rt::free_bytes(tapes);
    return st;
}

// ---------------- Stage 6: Scar scanners + Fused Parse-Once ----------------

struct ParsedPyEntry {
    uint8_t parsed_ok = 0u;
    uint32_t flags = 0u;
    uint32_t explicit_band_id = 0u;
    uint32_t py_root = PRISM_NONE_U32;
    prism::ds::Buf<uint8_t> path_buf;
    prism::ds::Buf<uint8_t> src_buf;
    prism::py::LexResult lex_res;
    prism::py::PyAstArena arena;
    static void* operator new(size_t, void* p) noexcept { return p; }
    static void operator delete(void*, void*) noexcept {}
};

struct PrismParsedBatch {
    ParsedPyEntry* entries = nullptr;
    size_t count = 0u;
    static void* operator new(size_t, void* p) noexcept { return p; }
    static void operator delete(void*, void*) noexcept {}
};

struct FusedLookupCtx {
    const PrismParsedBatch* batch;
    const uint32_t* idx_map;
    size_t file_count;
};

static bool fused_arena_lookup(
    const void* vctx,
    size_t file_index,
    const prism::py::PyAstArena** out_arena,
    uint32_t* out_root
) noexcept {
    if (!vctx) return false;
    const FusedLookupCtx* ctx = static_cast<const FusedLookupCtx*>(vctx);
    if (!ctx->batch || !ctx->idx_map || file_index >= ctx->file_count) return false;
    uint32_t bi = ctx->idx_map[file_index];
    if (bi == PRISM_NONE_U32 || bi >= ctx->batch->count) return false;
    const ParsedPyEntry& e = ctx->batch->entries[bi];
    if (!e.parsed_ok) return false;
    *out_arena = &e.arena;
    *out_root = e.py_root;
    return true;
}

static void destroy_parsed_batch(PrismParsedBatch* b) noexcept {
    if (!b) return;
    if (b->entries) {
        for (size_t i = 0; i < b->count; ++i) {
            b->entries[i].~ParsedPyEntry();
        }
        prism::rt::free_bytes(b->entries);
    }
    b->~PrismParsedBatch();
    prism::rt::free_bytes(b);
}

extern "C" PRISM_API PrismStatus prism_scan_non_atomic_writes_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const PrismNonAtomicEventIn* events,
    size_t event_count,
    PrismNonAtomicBatchOut* out,
    uint8_t* out_file_status
) {
    return prism::scar::scan_non_atomic_writes_batch(files, file_count, events, event_count, out, out_file_status);
}

extern "C" PRISM_API void prism_free_non_atomic_batch(PrismNonAtomicBatchOut* out) {
    if (!out) return;
    if (out->items) prism::rt::free_bytes(out->items);
    out->items = nullptr;
    out->count = 0u;
}

extern "C" PRISM_API PrismStatus prism_parse_py_batch_fused(
    const PrismRawPyFileIn* files,
    size_t file_count,
    PrismParsedBatch** out_batch,
    uint8_t* out_file_status
) {
    if (!out_batch) return PRISM_ERR_INVALID_ARG;
    *out_batch = nullptr;
    if (file_count == 0u) return PRISM_OK;
    if (!files || !out_file_status) return PRISM_ERR_INVALID_ARG;
    if (file_count > 0xFFFFFFFFu || file_count > static_cast<size_t>(-1) / sizeof(ParsedPyEntry)) {
        return PRISM_ERR_OVERFLOW;
    }
    for (size_t i = 0; i < file_count; ++i) {
        if (files[i].struct_size < sizeof(PrismRawPyFileIn)) return PRISM_ERR_ABI_MISMATCH;
    }
    void* bmem = prism::rt::alloc_bytes(sizeof(PrismParsedBatch));
    if (!bmem) return PRISM_ERR_NOMEM;
    PrismParsedBatch* batch = new (bmem) PrismParsedBatch();
    void* emem = prism::rt::alloc_bytes(file_count * sizeof(ParsedPyEntry));
    if (!emem) {
        destroy_parsed_batch(batch);
        return PRISM_ERR_NOMEM;
    }
    batch->entries = static_cast<ParsedPyEntry*>(emem);
    batch->count = file_count;
    for (size_t i = 0; i < file_count; ++i) {
        new (&batch->entries[i]) ParsedPyEntry();
    }
    prism::rt::mem_set(out_file_status, 0, file_count);

    for (size_t i = 0; i < file_count; ++i) {
        const PrismRawPyFileIn& f = files[i];
        if (f.path.len > 0 && !f.path.ptr) { destroy_parsed_batch(batch); return PRISM_ERR_INVALID_ARG; }
        if (f.src.len > 0 && !f.src.ptr) { destroy_parsed_batch(batch); return PRISM_ERR_INVALID_ARG; }
        ParsedPyEntry& e = batch->entries[i];
        e.flags = f.flags;
        e.explicit_band_id = f.explicit_band_id;
        if (f.path.len > 0) {
            if (!e.path_buf.reserve(f.path.len)) { destroy_parsed_batch(batch); return PRISM_ERR_NOMEM; }
            prism::rt::mem_copy(e.path_buf.data, f.path.ptr, f.path.len);
            e.path_buf.len = f.path.len;
        }
        if (f.src.len == 0) {
            out_file_status[i] = 1u;
            continue;
        }
        if (!e.src_buf.reserve(f.src.len)) { destroy_parsed_batch(batch); return PRISM_ERR_NOMEM; }
        prism::rt::mem_copy(e.src_buf.data, f.src.ptr, f.src.len);
        e.src_buf.len = f.src.len;

        prism::ds::ByteSpan sspan{e.src_buf.data, e.src_buf.len};
        const bool inc_defects = (f.flags & PRISM_PARSE_FLAG_DEFECTS) != 0u;
        const bool want_strip = inc_defects && (sspan.contains("tarfile", 7) || sspan.contains("extract", 7));
        const bool want_noqa = inc_defects && sspan.contains("506", 3);
        int max_minor = 15;
        if (f.flags & PRISM_PARSE_FLAG_MAX_PY310) max_minor = 10;
        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY311) max_minor = 11;
        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY312) max_minor = 12;

        PrismStatus pst = prism::py::parse_py_source(
            sspan, false, want_noqa, want_strip, e.lex_res, e.arena, &e.py_root, max_minor
        );
        if (pst == PRISM_ERR_NOMEM || pst == PRISM_ERR_OVERFLOW || pst == PRISM_ERR_INVALID_ARG) {
            destroy_parsed_batch(batch);
            return pst;
        }
        if (pst != PRISM_OK) {
            out_file_status[i] = 1u;
            continue;
        }
        e.parsed_ok = 1u;
    }
    *out_batch = batch;
    return PRISM_OK;
}

extern "C" PRISM_API void prism_free_parsed_batch(PrismParsedBatch* batch) {
    destroy_parsed_batch(batch);
}

extern "C" PRISM_API PrismStatus prism_batch_extract_skeleton(
    const PrismParsedBatch* batch,
    uint32_t options,
    PrismSkelBatchOut* out_batches,
    uint8_t* out_file_status
) {
    if (!batch || batch->count == 0u) return PRISM_OK;
    if (!out_batches || !out_file_status) return PRISM_ERR_INVALID_ARG;
    for (size_t i = 0; i < batch->count; ++i) {
        if (out_batches[i].struct_size < sizeof(PrismSkelBatchOut)) return PRISM_ERR_ABI_MISMATCH;
        out_batches[i].items = nullptr;
        out_batches[i].count = 0u;
        out_batches[i].str_buf = nullptr;
        out_batches[i].str_len = 0u;
        out_file_status[i] = 0u;
    }
    for (size_t i = 0; i < batch->count; ++i) {
        const ParsedPyEntry& e = batch->entries[i];
        if (!e.parsed_ok) {
            out_file_status[i] = 1u;
            continue;
        }
        PrismOwnedTape* ot = alloc_owned_tape();
        if (!ot) {
            prism_free_skel_batches(out_batches, batch->count);
            return PRISM_ERR_NOMEM;
        }
        uint32_t pf = (e.flags & ~(PRISM_PARSE_FLAG_SKIP_PARSE | PRISM_PARSE_FLAG_DEFECTS)) | PRISM_PARSE_FLAG_SKELETON;
        PrismStatus st = prism::py::emit_arena_to_owned_tape(
            prism::ds::ByteSpan{e.path_buf.data, e.path_buf.len},
            prism::ds::ByteSpan{e.src_buf.data, e.src_buf.len},
            e.arena, e.py_root,
            false, prism::ds::ByteSpan{nullptr, 0}, nullptr, 0u,
            pf, e.explicit_band_id, ot->inner
        );
        if (st == PRISM_ERR_NOMEM || st == PRISM_ERR_OVERFLOW || st == PRISM_ERR_INVALID_ARG) {
            destroy_owned_tape(ot);
            prism_free_skel_batches(out_batches, batch->count);
            return st;
        }
        if (st != PRISM_OK) {
            destroy_owned_tape(ot);
            out_file_status[i] = 1u;
            continue;
        }
        st = prism::ast_skel::extract_python_skeleton_tape(&ot->inner.tape, options, &out_batches[i]);
        destroy_owned_tape(ot);
        if (st != PRISM_OK) {
            prism_free_skel_batches(out_batches, batch->count);
            return st;
        }
    }
    return PRISM_OK;
}

extern "C" PRISM_API PrismStatus prism_batch_scan_defects(
    const PrismParsedBatch* batch,
    uint32_t disq_flags,
    size_t max_findings,
    PrismDefectBatchOut* out,
    uint8_t* out_file_status
) {
    if (!out || out->struct_size < sizeof(PrismDefectBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr; out->count = 0u; out->str_buf = nullptr; out->str_len = 0u;
    if (!batch || batch->count == 0u) return PRISM_OK;
    if (!out_file_status) return PRISM_ERR_INVALID_ARG;
    size_t n = batch->count;
    if (n > 0xFFFFFFFFu ||
        n > static_cast<size_t>(-1) / sizeof(PrismOwnedTape*) ||
        n > static_cast<size_t>(-1) / sizeof(PrismAstTape) ||
        n > static_cast<size_t>(-1) / sizeof(uint32_t)) {
        return PRISM_ERR_OVERFLOW;
    }
    prism::rt::mem_set(out_file_status, 0, n);
    PrismOwnedTape** owned = static_cast<PrismOwnedTape**>(prism::rt::alloc_bytes(n * sizeof(PrismOwnedTape*)));
    PrismAstTape* tapes = static_cast<PrismAstTape*>(prism::rt::alloc_bytes(n * sizeof(PrismAstTape)));
    uint32_t* orig_idx = static_cast<uint32_t*>(prism::rt::alloc_bytes(n * sizeof(uint32_t)));
    if (!owned || !tapes || !orig_idx) {
        if (owned) prism::rt::free_bytes(owned);
        if (tapes) prism::rt::free_bytes(tapes);
        if (orig_idx) prism::rt::free_bytes(orig_idx);
        return PRISM_ERR_NOMEM;
    }
    prism::rt::mem_set(owned, 0, n * sizeof(PrismOwnedTape*));

    size_t taped_count = 0u;
    bool any_fallback = false;
    const uint32_t disq_mask = PRISM_PARSE_FLAG_DISQ_DATA_FILTER | PRISM_PARSE_FLAG_DISQ_HAND_TAR |
                               PRISM_PARSE_FLAG_DISQ_RUAMEL_SAFE | PRISM_PARSE_FLAG_DISQ_NOQA_S506;
    for (size_t i = 0; i < n; ++i) {
        const ParsedPyEntry& e = batch->entries[i];
        if (!e.parsed_ok) {
            if (e.src_buf.len == 0u) out_file_status[i] = 0u;
            else { out_file_status[i] = 1u; any_fallback = true; }
            continue;
        }
        // Fail closed per-file if fused parse skipped defect metadata (code_no_comments / noqa_s506_lines).
        if ((e.flags & PRISM_PARSE_FLAG_DEFECTS) == 0u) {
            out_file_status[i] = 1u;
            any_fallback = true;
            continue;
        }
        PrismOwnedTape* ot = alloc_owned_tape();
        if (!ot) {
            free_owned_tape_array(owned, n);
            prism::rt::free_bytes(tapes);
            prism::rt::free_bytes(orig_idx);
            return PRISM_ERR_NOMEM;
        }
        uint32_t pf = (e.flags & ~(PRISM_PARSE_FLAG_SKIP_PARSE | PRISM_PARSE_FLAG_SKELETON | disq_mask)) |
                      PRISM_PARSE_FLAG_DEFECTS | (disq_flags & disq_mask);
        PrismStatus pst = prism::py::emit_arena_to_owned_tape(
            prism::ds::ByteSpan{e.path_buf.data, e.path_buf.len},
            prism::ds::ByteSpan{e.src_buf.data, e.src_buf.len},
            e.arena, e.py_root,
            e.lex_res.has_code_no_comments,
            prism::ds::ByteSpan{e.lex_res.code_no_comments.data, e.lex_res.code_no_comments.len},
            e.lex_res.noqa_s506_lines.data, e.lex_res.noqa_s506_lines.len,
            pf, e.explicit_band_id, ot->inner
        );
        if (pst == PRISM_ERR_NOMEM || pst == PRISM_ERR_OVERFLOW || pst == PRISM_ERR_INVALID_ARG) {
            destroy_owned_tape(ot);
            free_owned_tape_array(owned, n);
            prism::rt::free_bytes(tapes);
            prism::rt::free_bytes(orig_idx);
            return pst;
        }
        if (pst != PRISM_OK) {
            destroy_owned_tape(ot);
            out_file_status[i] = 1u;
            any_fallback = true;
            continue;
        }
        owned[i] = ot;
        tapes[taped_count] = ot->inner.tape;
        orig_idx[taped_count] = static_cast<uint32_t>(i);
        ++taped_count;
    }

    PrismStatus st = PRISM_OK;
    if (taped_count > 0u) {
        uint8_t* tstat = static_cast<uint8_t*>(prism::rt::alloc_bytes(taped_count));
        if (!tstat) {
            free_owned_tape_array(owned, n);
            prism::rt::free_bytes(tapes);
            prism::rt::free_bytes(orig_idx);
            return PRISM_ERR_NOMEM;
        }
        size_t c_cap = any_fallback ? 0u : max_findings;
        st = prism::ast_def::scan_python_defects_tape_batch_ex(tapes, taped_count, c_cap, out, tstat);
        if (st == PRISM_OK) {
            for (size_t k = 0; k < out->count; ++k) {
                uint32_t ti = out->items[k].file_index;
                if (ti < taped_count) out->items[k].file_index = orig_idx[ti];
            }
            for (size_t k = 0; k < taped_count; ++k) {
                if (tstat[k] != 0u) out_file_status[orig_idx[k]] = tstat[k];
            }
        }
        prism::rt::free_bytes(tstat);
    }
    free_owned_tape_array(owned, n);
    prism::rt::free_bytes(tapes);
    prism::rt::free_bytes(orig_idx);
    return st;
}

extern "C" PRISM_API PrismStatus prism_batch_extract_imports(
    const PrismParsedBatch* batch,
    PrismPyImportBatchOut* out,
    uint8_t* out_file_status
) {
    if (!out || out->struct_size < sizeof(PrismPyImportBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr; out->count = 0u; out->str_buf = nullptr; out->str_len = 0u;
    if (!batch || batch->count == 0u) return PRISM_OK;
    if (!out_file_status) return PRISM_ERR_INVALID_ARG;
    prism::rt::mem_set(out_file_status, 0, batch->count);
    prism::ds::Buf<PrismPyImportItem> items;
    prism::ds::Buf<uint8_t> pool;
    for (size_t i = 0; i < batch->count; ++i) {
        const ParsedPyEntry& e = batch->entries[i];
        if (e.src_buf.len == 0u) continue;
        if (!e.parsed_ok) {
            out_file_status[i] = 1u;
            continue;
        }
        if (!prism::py::extract_py_imports_from_arena(
                e.arena, e.py_root, prism::ds::ByteSpan{e.path_buf.data, e.path_buf.len},
                static_cast<uint32_t>(i), items, pool)) {
            return PRISM_ERR_NOMEM;
        }
    }
    if (items.len > 0) {
        out->items = items.data; out->count = items.len;
        items.data = nullptr; items.len = 0; items.cap = 0;
    }
    if (pool.len > 0) {
        out->str_buf = pool.data; out->str_len = pool.len;
        pool.data = nullptr; pool.len = 0; pool.cap = 0;
    }
    return PRISM_OK;
}

extern "C" PRISM_API PrismStatus prism_scan_policy_scars_fused(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const PrismParsedBatch* py_batch,
    const uint32_t* py_batch_idx,
    PrismPolicyBatchOut* out,
    uint8_t* out_file_status
) {
    FusedLookupCtx ctx{py_batch, py_batch_idx, file_count};
    return prism::scar::scan_policy_scars_impl(
        files, file_count, (py_batch && py_batch_idx) ? &ctx : nullptr,
        (py_batch && py_batch_idx) ? fused_arena_lookup : nullptr,
        out, out_file_status
    );
}

extern "C" PRISM_API void prism_free_policy_batch(PrismPolicyBatchOut* out) {
    if (!out) return;
    if (out->items) prism::rt::free_bytes(out->items);
    if (out->str_buf) prism::rt::free_bytes(out->str_buf);
    out->items = nullptr; out->count = 0u; out->str_buf = nullptr; out->str_len = 0u;
}

extern "C" PRISM_API PrismStatus prism_scan_dataset_scars_fused(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const PrismParsedBatch* py_batch,
    const uint32_t* py_batch_idx,
    PrismDatasetBatchOut* out,
    uint8_t* out_file_status
) {
    FusedLookupCtx ctx{py_batch, py_batch_idx, file_count};
    return prism::scar::scan_dataset_scars_impl(
        files, file_count, (py_batch && py_batch_idx) ? &ctx : nullptr,
        (py_batch && py_batch_idx) ? fused_arena_lookup : nullptr,
        out, out_file_status
    );
}

extern "C" PRISM_API void prism_free_dataset_batch(PrismDatasetBatchOut* out) {
    if (!out) return;
    if (out->items) prism::rt::free_bytes(out->items);
    if (out->str_buf) prism::rt::free_bytes(out->str_buf);
    out->items = nullptr; out->count = 0u; out->str_buf = nullptr; out->str_len = 0u;
}

extern "C" PRISM_API PrismStatus prism_scan_eval_scars_fused(
    const PrismRawPyFileIn* files,
    size_t file_count,
    uint32_t ledger_flags,
    const PrismParsedBatch* py_batch,
    const uint32_t* py_batch_idx,
    PrismEvalBatchOut* out,
    uint8_t* out_file_status
) {
    FusedLookupCtx ctx{py_batch, py_batch_idx, file_count};
    return prism::scar::scan_eval_scars_impl(
        files, file_count, ledger_flags, (py_batch && py_batch_idx) ? &ctx : nullptr,
        (py_batch && py_batch_idx) ? fused_arena_lookup : nullptr,
        out, out_file_status
    );
}

extern "C" PRISM_API void prism_free_eval_batch(PrismEvalBatchOut* out) {
    if (!out) return;
    if (out->items) prism::rt::free_bytes(out->items);
    if (out->str_buf) prism::rt::free_bytes(out->str_buf);
    out->items = nullptr; out->count = 0u; out->str_buf = nullptr; out->str_len = 0u;
}

#endif // PRISM_BUILD_WITH_STAGE4
