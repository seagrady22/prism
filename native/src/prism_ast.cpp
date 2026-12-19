// Stage 3: Pure-C extern "C" ABI v1 wrappers for Flat SoA Python AST Tape IR,
// defect scanner (B), Python skeletonizer, and AST seam-edge extractor (Python A).
// libc-only, -fno-exceptions, -fno-rtti, -ffp-contract=off.
#include "ast_tape.h"
#include "ast_defects.hpp"
#include "ast_skeleton.hpp"
#if defined(PRISM_BUILD_WITH_STAGE4)
#  include "py_emit_tape.hpp"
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

static bool append_pool_bytes(prism::ds::Buf<uint8_t>& pool, const uint8_t* p, size_t n, uint32_t* off, uint32_t* olen) noexcept {
    if (pool.len > 0xFFFFFFFFu || n > 0xFFFFFFFFu || pool.len + n > 0xFFFFFFFFu) return false;
    *off = static_cast<uint32_t>(pool.len);
    *olen = static_cast<uint32_t>(n);
    if (n == 0) return true;
    size_t old = pool.len;
    if (!pool.reserve(old + n)) return false;
    prism::rt::mem_copy(pool.data + old, p, n);
    pool.len = old + n;
    return true;
}

static bool extract_py_imports_from_arena(
    const prism::py::PyAstArena& A,
    uint32_t root,
    prism::ds::ByteSpan rel_path,
    uint32_t file_index,
    prism::ds::Buf<PrismPyImportItem>& items,
    prism::ds::Buf<uint8_t>& pool
) noexcept {
    // Match pathlib.PurePosixPath(rel_path).with_suffix("").parts for relative POSIX paths.
    prism::ds::Buf<prism::ds::ByteSpan> cur_parts;
    size_t seg_start = 0;
    for (size_t i = 0; i <= rel_path.len; ++i) {
        if (i == rel_path.len || rel_path.ptr[i] == '/') {
            size_t slen = i - seg_start;
            if (slen > 0u) {
                if (i == rel_path.len) {
                    // Strip last suffix if it is not the entire segment (matching PurePosixPath.with_suffix("")).
                    for (size_t d = slen; d > 1u; --d) {
                        if (rel_path.ptr[seg_start + d - 1u] == '.') {
                            slen = d - 1u;
                            break;
                        }
                    }
                }
                if (slen > 0u && !(slen == 1u && rel_path.ptr[seg_start] == '.')) {
                    if (!cur_parts.push(prism::ds::ByteSpan{rel_path.ptr + seg_start, slen})) return false;
                }
            }
            seg_start = i + 1u;
        }
    }

    struct BlockRange { uint32_t first; uint32_t count; };
    prism::ds::Buf<BlockRange> stack;
    if (!stack.push(BlockRange{A.nodes.data[root].first_edge, A.nodes.data[root].edge_count})) return false;

    prism::ds::Buf<uint8_t> base_buf;
    prism::ds::Buf<uint8_t> subs_buf;
    while (stack.len > 0) {
        BlockRange br = stack.data[--stack.len];
        for (uint32_t ei = 0; ei < br.count; ++ei) {
            const prism::py::PyEdge& e = A.edges.data[br.first + ei];
            if (e.role != PRISM_ROLE_BODY && e.role != PRISM_ROLE_ORELSE && e.role != PRISM_ROLE_FINALBODY) continue;
            uint32_t nid = e.child;
            const prism::py::PyNode& nd = A.nodes.data[nid];
            if (nd.kind == PRISM_AST_IMPORT) {
                for (uint32_t k = 0; k < nd.edge_count; ++k) {
                    const prism::py::PyEdge& ae = A.edges.data[nd.first_edge + k];
                    if (ae.role != PRISM_ROLE_NAMES) continue;
                    prism::ds::ByteSpan nm = A.str(A.nodes.data[ae.child].s1_off, A.nodes.data[ae.child].s1_len);
                    if (nm.len == 0) continue;
                    uint32_t bo = 0, bl = 0;
                    if (!append_pool_bytes(pool, nm.ptr, nm.len, &bo, &bl)) return false;
                    if (!items.push(PrismPyImportItem{file_index, bo, bl, 0u, 0u, 0u})) return false;
                }
            } else if (nd.kind == PRISM_AST_IMPORT_FROM) {
                prism::ds::ByteSpan mod = A.str(nd.s1_off, nd.s1_len);
                uint32_t level = nd.extra;
                base_buf.clear();
                if (level > 0u) {
                    size_t keep = (level <= cur_parts.len) ? (cur_parts.len - level) : 0u;
                    for (size_t pi = 0; pi < keep; ++pi) {
                        if (base_buf.len > 0 && !base_buf.push('.')) return false;
                        if (cur_parts.data[pi].len > 0) {
                            size_t old = base_buf.len;
                            if (!base_buf.reserve(old + cur_parts.data[pi].len)) return false;
                            prism::rt::mem_copy(base_buf.data + old, cur_parts.data[pi].ptr, cur_parts.data[pi].len);
                            base_buf.len = old + cur_parts.data[pi].len;
                        }
                    }
                    if (mod.len > 0) {
                        if (base_buf.len > 0 && !base_buf.push('.')) return false;
                        size_t old = base_buf.len;
                        if (!base_buf.reserve(old + mod.len)) return false;
                        prism::rt::mem_copy(base_buf.data + old, mod.ptr, mod.len);
                        base_buf.len = old + mod.len;
                    }
                } else if (mod.len > 0) {
                    if (!base_buf.reserve(mod.len)) return false;
                    prism::rt::mem_copy(base_buf.data, mod.ptr, mod.len);
                    base_buf.len = mod.len;
                }
                if (base_buf.len == 0) continue;
                subs_buf.clear();
                for (uint32_t k = 0; k < nd.edge_count; ++k) {
                    const prism::py::PyEdge& ae = A.edges.data[nd.first_edge + k];
                    if (ae.role != PRISM_ROLE_NAMES) continue;
                    prism::ds::ByteSpan anm = A.str(A.nodes.data[ae.child].s1_off, A.nodes.data[ae.child].s1_len);
                    if (anm.len == 0 || (anm.len == 1u && anm.ptr[0] == '*')) continue;
                    if (subs_buf.len > 0 && !subs_buf.push('\n')) return false;
                    size_t old = subs_buf.len;
                    if (!subs_buf.reserve(old + base_buf.len + 1u + anm.len)) return false;
                    prism::rt::mem_copy(subs_buf.data + old, base_buf.data, base_buf.len);
                    subs_buf.data[old + base_buf.len] = '.';
                    prism::rt::mem_copy(subs_buf.data + old + base_buf.len + 1u, anm.ptr, anm.len);
                    subs_buf.len = old + base_buf.len + 1u + anm.len;
                }
                uint32_t bo = 0, bl = 0, so = 0, sl = 0;
                if (!append_pool_bytes(pool, base_buf.data, base_buf.len, &bo, &bl)) return false;
                if (!append_pool_bytes(pool, subs_buf.data, subs_buf.len, &so, &sl)) return false;
                if (!items.push(PrismPyImportItem{file_index, bo, bl, so, sl, 0u})) return false;
            } else if (nd.kind == PRISM_AST_FUNCTION_DEF || nd.kind == PRISM_AST_ASYNC_FUNCTION_DEF ||
                       nd.kind == PRISM_AST_CLASS_DEF || nd.kind == PRISM_AST_FOR ||
                       nd.kind == PRISM_AST_ASYNC_FOR || nd.kind == PRISM_AST_WHILE ||
                       nd.kind == PRISM_AST_IF || nd.kind == PRISM_AST_WITH ||
                       nd.kind == PRISM_AST_ASYNC_WITH || nd.kind == PRISM_AST_TRY ||
                       nd.kind == PRISM_AST_TRY_STAR) {
                // Collect body, orelse, handlers[].body, finalbody matching Python's exact push order.
                prism::ds::Buf<uint32_t> body_idx, orelse_idx, final_idx, h_nodes;
                for (uint32_t k = 0; k < nd.edge_count; ++k) {
                    const prism::py::PyEdge& ce = A.edges.data[nd.first_edge + k];
                    if (ce.role == PRISM_ROLE_BODY) { if (!body_idx.push(nd.first_edge + k)) return false; }
                    else if (ce.role == PRISM_ROLE_ORELSE) { if (!orelse_idx.push(nd.first_edge + k)) return false; }
                    else if (ce.role == PRISM_ROLE_HANDLERS) { if (!h_nodes.push(ce.child)) return false; }
                    else if (ce.role == PRISM_ROLE_FINALBODY) { if (!final_idx.push(nd.first_edge + k)) return false; }
                }
                if (body_idx.len > 0) {
                    if (!stack.push(BlockRange{body_idx.data[0], static_cast<uint32_t>(body_idx.len)})) return false;
                }
                if (orelse_idx.len > 0) {
                    if (!stack.push(BlockRange{orelse_idx.data[0], static_cast<uint32_t>(orelse_idx.len)})) return false;
                }
                for (size_t hi = 0; hi < h_nodes.len; ++hi) {
                    const prism::py::PyNode& hn = A.nodes.data[h_nodes.data[hi]];
                    if (hn.edge_count > 0) {
                        uint32_t hfirst = 0, hcnt = 0;
                        bool found = false;
                        for (uint32_t k = 0; k < hn.edge_count; ++k) {
                            if (A.edges.data[hn.first_edge + k].role == PRISM_ROLE_BODY) {
                                if (!found) { hfirst = hn.first_edge + k; found = true; }
                                ++hcnt;
                            }
                        }
                        if (hcnt > 0 && !stack.push(BlockRange{hfirst, hcnt})) return false;
                    }
                }
                if (final_idx.len > 0) {
                    if (!stack.push(BlockRange{final_idx.data[0], static_cast<uint32_t>(final_idx.len)})) return false;
                }
            } else if (nd.kind == PRISM_AST_MATCH) {
                for (uint32_t k = 0; k < nd.edge_count; ++k) {
                    const prism::py::PyEdge& ce = A.edges.data[nd.first_edge + k];
                    if (ce.role != PRISM_ROLE_CASES) continue;
                    const prism::py::PyNode& cn = A.nodes.data[ce.child];
                    uint32_t cfirst = 0, ccnt = 0;
                    bool found = false;
                    for (uint32_t m = 0; m < cn.edge_count; ++m) {
                        if (A.edges.data[cn.first_edge + m].role == PRISM_ROLE_BODY) {
                            if (!found) { cfirst = cn.first_edge + m; found = true; }
                            ++ccnt;
                        }
                    }
                    if (ccnt > 0 && !stack.push(BlockRange{cfirst, ccnt})) return false;
                }
            }
        }
    }
    return true;
}

extern "C" PRISM_API PrismStatus prism_extract_py_imports_raw_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    PrismPyImportBatchOut* out,
    uint8_t* out_file_status
) {
    if (!out || out->struct_size < sizeof(PrismPyImportBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr; out->count = 0; out->str_buf = nullptr; out->str_len = 0;
    if (file_count == 0) return PRISM_OK;
    if (!files || !out_file_status) return PRISM_ERR_INVALID_ARG;
    if (file_count > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
    for (size_t i = 0; i < file_count; ++i) {
        if (files[i].struct_size < sizeof(PrismRawPyFileIn)) return PRISM_ERR_ABI_MISMATCH;
    }
    prism::rt::mem_set(out_file_status, 0, file_count);
    prism::ds::Buf<PrismPyImportItem> items;
    prism::ds::Buf<uint8_t> pool;
    for (size_t i = 0; i < file_count; ++i) {
        const PrismRawPyFileIn& f = files[i];
        if (f.src.len == 0) continue;
        if (f.path.len > 0 && !f.path.ptr) return PRISM_ERR_INVALID_ARG;
        if (!f.src.ptr) return PRISM_ERR_INVALID_ARG;
        int max_py_minor = 15;
        if (f.flags & PRISM_PARSE_FLAG_MAX_PY310) max_py_minor = 10;
        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY311) max_py_minor = 11;
        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY312) max_py_minor = 12;
        prism::py::LexResult lex_res;
        prism::py::PyAstArena arena;
        uint32_t py_root = PRISM_NONE_U32;
        PrismStatus pst = prism::py::parse_py_source(
            prism::ds::ByteSpan{f.src.ptr, f.src.len},
            false, false, false, lex_res, arena, &py_root, max_py_minor
        );
        if (pst == PRISM_ERR_NOMEM || pst == PRISM_ERR_OVERFLOW || pst == PRISM_ERR_INVALID_ARG) {
            return pst;
        }
        if (pst != PRISM_OK) {
            out_file_status[i] = 1u;
            continue;
        }
        if (!extract_py_imports_from_arena(
                arena, py_root, prism::ds::ByteSpan{f.path.ptr, f.path.len},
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

#endif // PRISM_BUILD_WITH_STAGE4
