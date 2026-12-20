// Stage 5: libc-only Python import extraction walking PyAstArena directly (no tape emission).
// -fno-exceptions, -fno-rtti, -ffp-contract=off.
#ifndef PRISM_NATIVE_KERNELS_PY_IMPORTS_HPP
#define PRISM_NATIVE_KERNELS_PY_IMPORTS_HPP

#include "ast_tape.h"
#include "py_parser.hpp"

namespace prism::py {

inline bool append_import_pool_bytes(
    prism::ds::Buf<uint8_t>& pool,
    const uint8_t* p,
    size_t n,
    uint32_t* off,
    uint32_t* olen
) noexcept {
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

inline bool extract_py_imports_from_arena(
    const PyAstArena& A,
    uint32_t root,
    prism::ds::ByteSpan rel_path,
    uint32_t file_index,
    prism::ds::Buf<PrismPyImportItem>& items,
    prism::ds::Buf<uint8_t>& pool
) noexcept {
    if (root >= A.nodes.len) return false;
    // Match pathlib.PurePosixPath(rel_path).with_suffix("").parts for relative POSIX paths.
    prism::ds::Buf<prism::ds::ByteSpan> cur_parts;
    size_t seg_start = 0;
    for (size_t i = 0; i <= rel_path.len; ++i) {
        if (i == rel_path.len || rel_path.ptr[i] == '/') {
            size_t slen = i - seg_start;
            if (slen > 0u) {
                const bool orig_is_dot = (slen == 1u && rel_path.ptr[seg_start] == '.');
                if (i == rel_path.len && slen > 1u && rel_path.ptr[seg_start + slen - 1u] != '.') {
                    // Strip last suffix if it is not the entire segment and segment does not end with '.'
                    // (Py3.10 PurePosixPath.with_suffix(""); Py3.14+ strips trailing '.' and keeps "..py",
                    // yielding identical parent parts for level>=1 on normal .py, "pkg/a.b.", and "pkg/..py").
                    for (size_t d = slen; d > 1u; --d) {
                        if (rel_path.ptr[seg_start + d - 1u] == '.') {
                            slen = d - 1u;
                            break;
                        }
                    }
                }
                if (slen > 0u && !orig_is_dot) {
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
            const PyEdge& e = A.edges.data[br.first + ei];
            if (e.role != PRISM_ROLE_BODY && e.role != PRISM_ROLE_ORELSE && e.role != PRISM_ROLE_FINALBODY) continue;
            uint32_t nid = e.child;
            const PyNode& nd = A.nodes.data[nid];
            if (nd.kind == PRISM_AST_IMPORT) {
                for (uint32_t k = 0; k < nd.edge_count; ++k) {
                    const PyEdge& ae = A.edges.data[nd.first_edge + k];
                    if (ae.role != PRISM_ROLE_NAMES) continue;
                    prism::ds::ByteSpan nm = A.str(A.nodes.data[ae.child].s1_off, A.nodes.data[ae.child].s1_len);
                    if (nm.len == 0) continue;
                    uint32_t bo = 0, bl = 0;
                    if (!append_import_pool_bytes(pool, nm.ptr, nm.len, &bo, &bl)) return false;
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
                    const PyEdge& ae = A.edges.data[nd.first_edge + k];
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
                if (!append_import_pool_bytes(pool, base_buf.data, base_buf.len, &bo, &bl)) return false;
                if (!append_import_pool_bytes(pool, subs_buf.data, subs_buf.len, &so, &sl)) return false;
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
                    const PyEdge& ce = A.edges.data[nd.first_edge + k];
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
                    const PyNode& hn = A.nodes.data[h_nodes.data[hi]];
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
                    const PyEdge& ce = A.edges.data[nd.first_edge + k];
                    if (ce.role != PRISM_ROLE_CASES) continue;
                    const PyNode& cn = A.nodes.data[ce.child];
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

inline PrismStatus extract_py_imports_raw_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    PrismPyImportBatchOut* out,
    uint8_t* out_file_status
) noexcept {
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
    LexResult lex_res;
    PyAstArena arena;
    for (size_t i = 0; i < file_count; ++i) {
        const PrismRawPyFileIn& f = files[i];
        if (f.src.len == 0) continue;
        if (f.path.len > 0 && !f.path.ptr) return PRISM_ERR_INVALID_ARG;
        if (!f.src.ptr) return PRISM_ERR_INVALID_ARG;
        int max_py_minor = 15;
        if (f.flags & PRISM_PARSE_FLAG_MAX_PY310) max_py_minor = 10;
        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY311) max_py_minor = 11;
        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY312) max_py_minor = 12;
        lex_res.clear_for_reuse();
        arena.clear_for_reuse();
        uint32_t py_root = PRISM_NONE_U32;
        PrismStatus pst = parse_py_source(
            prism::ds::ByteSpan{f.src.ptr, f.src.len},
            false, false, false, lex_res, arena, &py_root, max_py_minor, true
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

} // namespace prism::py

#endif // PRISM_NATIVE_KERNELS_PY_IMPORTS_HPP
