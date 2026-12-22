// Stage 3: Python A port (_statement_events, extract_python_skeleton, extract_ast_seam_edges)
// Zero-STL, zero-exception, libc-only C++20 + 0-import WASM safe.
#ifndef PRISM_NATIVE_KERNELS_AST_SKELETON_HPP
#define PRISM_NATIVE_KERNELS_AST_SKELETON_HPP

#include "ast_tape_helpers.hpp"
#include "llm_band.hpp"

namespace prism::ast_skel {

using namespace prism::ast_ir;

static constexpr size_t kSigMax = 100u;

static const char* const kBandNames[12] = {
    "MODEL", "TYPES", "CONTROLLER", "CONTRACT", "VIEW", "INTERACTION",
    "INTEGRATION", "UNIT", "DOMAIN", "ARCH", "PROCESS", "DEVOPS"
};

inline const char* stmt_kind_lower(uint8_t k, ByteSpan fallback_name) noexcept {
    switch (k) {
        case PRISM_AST_FUNCTION_DEF: return "functiondef";
        case PRISM_AST_ASYNC_FUNCTION_DEF: return "asyncfunctiondef";
        case PRISM_AST_CLASS_DEF: return "classdef";
        case PRISM_AST_RETURN: return "return";
        case PRISM_AST_DELETE: return "delete";
        case PRISM_AST_ASSIGN: return "assign";
        case PRISM_AST_AUG_ASSIGN: return "augassign";
        case PRISM_AST_ANN_ASSIGN: return "annassign";
        case PRISM_AST_FOR: return "for";
        case PRISM_AST_ASYNC_FOR: return "asyncfor";
        case PRISM_AST_WHILE: return "while";
        case PRISM_AST_IF: return "if";
        case PRISM_AST_WITH: return "with";
        case PRISM_AST_ASYNC_WITH: return "asyncwith";
        case PRISM_AST_MATCH: return "match";
        case PRISM_AST_RAISE: return "raise";
        case PRISM_AST_TRY: return "try";
        case PRISM_AST_TRY_STAR: return "trystar";
        case PRISM_AST_ASSERT: return "assert";
        case PRISM_AST_IMPORT: return "import";
        case PRISM_AST_IMPORT_FROM: return "importfrom";
        case PRISM_AST_GLOBAL: return "global";
        case PRISM_AST_NONLOCAL: return "nonlocal";
        case PRISM_AST_EXPR: return "expr";
        case PRISM_AST_PASS: return "pass";
        case PRISM_AST_BREAK: return "break";
        case PRISM_AST_CONTINUE: return "continue";
        case PRISM_AST_TYPE_ALIAS: return "typealias";
        default: (void)fallback_name; return "stmt";
    }
}

// Clip matching Python `" ".join(text.split())`, max 100 Unicode code points (97 + "...").
inline bool clip_sig(ByteSpan in, Buf<uint8_t>& out) noexcept {
    out.clear();
    size_t pos = 0;
    bool in_word = false;
    bool emitted_any = false;
    size_t cp_len = 0;
    size_t cut_97_byte = 0;
    while (pos < in.len) {
        const uint8_t b = in.ptr[pos];
        if (b < 0x80u) {
            ++pos;
            if (b <= 0x20u && prism::ds::is_py_space(b)) {
                in_word = false;
            } else {
                if (!in_word && emitted_any) {
                    if (!out.push(' ')) return false;
                    ++cp_len;
                    if (cp_len == kSigMax - 3u) cut_97_byte = out.len;
                    else if (cp_len > kSigMax) {
                        out.len = cut_97_byte;
                        return str_append_cstr(out, "...");
                    }
                }
                if (!out.push(b)) return false;
                ++cp_len;
                if (cp_len == kSigMax - 3u) cut_97_byte = out.len;
                else if (cp_len > kSigMax) {
                    out.len = cut_97_byte;
                    return str_append_cstr(out, "...");
                }
                in_word = true;
                emitted_any = true;
            }
        } else {
            size_t s = pos;
            uint32_t cp = prism::ds::utf8_next(in.ptr, in.len, pos);
            if (prism::ds::is_py_space(cp)) {
                in_word = false;
            } else {
                if (!in_word && emitted_any) {
                    if (!out.push(' ')) return false;
                    ++cp_len;
                    if (cp_len == kSigMax - 3u) cut_97_byte = out.len;
                    else if (cp_len > kSigMax) {
                        out.len = cut_97_byte;
                        return str_append_cstr(out, "...");
                    }
                }
                if (!str_append_bytes(out, in.ptr + s, pos - s)) return false;
                ++cp_len;
                if (cp_len == kSigMax - 3u) cut_97_byte = out.len;
                else if (cp_len > kSigMax) {
                    out.len = cut_97_byte;
                    return str_append_cstr(out, "...");
                }
                in_word = true;
                emitted_any = true;
            }
        }
    }
    return true;
}

inline bool clip_doc_first_96(ByteSpan doc_first, Buf<uint8_t>& out) noexcept {
    out.clear();
    size_t cp_len = prism::ds::utf8_codepoint_len(doc_first.ptr, doc_first.len);
    if (cp_len <= 96u) {
        return str_append_span(out, doc_first);
    }
    size_t p = 0, seen = 0;
    while (p < doc_first.len && seen < 96u) {
        prism::ds::utf8_next(doc_first.ptr, doc_first.len, p);
        ++seen;
    }
    if (!str_append_bytes(out, doc_first.ptr, p)) return false;
    return str_append_cstr(out, "...");
}

inline bool first_line_sig(const TapeView& tv, uint32_t node, Buf<uint8_t>& tmp, Buf<uint8_t>& out) noexcept {
    ByteSpan raw = tv.line_text(tv.line(node));
    uint32_t el = tv.end_line(node);
    if (el <= tv.line(node)) {
        return clip_sig(raw, out);
    }
    tmp.clear();
    if (!str_append_span(tmp, raw) || !str_append_cstr(tmp, " ...")) return false;
    return clip_sig(ByteSpan{tmp.data, tmp.len}, out);
}

inline uint32_t span_start(const TapeView& tv, uint32_t node, uint32_t floor_line) noexcept {
    uint32_t start = tv.line(node);
    bool has_dec = false;
    tv.each_role(node, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept {
        has_dec = true;
        uint32_t dl = tv.line(d);
        if (dl > 0 && dl < start) start = dl;
    });
    if (has_dec) {
        while (start > floor_line + 1u && start >= 2u) {
            ByteSpan cur_l = ltrim_py_space(get_line_span(tv.src(), tv.src_lines, start));
            if (cur_l.len > 0 && cur_l.ptr[0] == '@') break;
            ByteSpan prev_l = ltrim_py_space(get_line_span(tv.src(), tv.src_lines, start - 1u));
            bool starts_at = (prev_l.len > 0 && prev_l.ptr[0] == '@');
            bool ends_paren_bs = (prev_l.len > 0 && (prev_l.ptr[prev_l.len - 1u] == '(' || prev_l.ptr[prev_l.len - 1u] == '\\'));
            if (starts_at || ends_paren_bs) {
                --start;
                if (starts_at) break;
            } else {
                break;
            }
        }
    }
    while (start > floor_line + 1u && start >= 2u) {
        ByteSpan prev_t = tv.line_text(start - 1u);
        if (prev_t.len > 0 && prev_t.ptr[0] == '#') {
            --start;
        } else {
            break;
        }
    }
    return start;
}

inline bool build_def_sig(const TapeView& tv, uint32_t node, Buf<uint8_t>& dclip, Buf<uint8_t>& out) noexcept {
    out.clear();
    bool any_dec = false;
    bool ok = true;
    tv.each_role(node, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept {
        if (!ok) return;
        if (any_dec) ok = ok && str_append_char(out, ' ');
        ok = ok && str_append_char(out, '@');
        ok = ok && str_append_span(out, tv.meta_str(d, PRISM_META_UNPARSE));
        any_dec = true;
    });
    if (!ok) return false;
    if (any_dec && !str_append_char(out, ' ')) return false;
    if (tv.kind(node) == PRISM_AST_ASYNC_FUNCTION_DEF) {
        if (!str_append_cstr(out, "async ")) return false;
    }
    if (!str_append_cstr(out, "def ") || !str_append_span(out, tv.name(node)) || !str_append_char(out, '(')) {
        return false;
    }
    if (!str_append_span(out, tv.meta_str(node, PRISM_META_DEF_ARGS_UNP)) || !str_append_char(out, ')')) {
        return false;
    }
    uint32_t ret = tv.first_role(node, PRISM_ROLE_RETURNS);
    if (ret != PRISM_NONE_U32) {
        if (!str_append_cstr(out, " -> ") || !str_append_span(out, tv.meta_str(ret, PRISM_META_UNPARSE))) {
            return false;
        }
    }
    ByteSpan doc = tv.meta_str(node, PRISM_META_DOC_FIRST);
    if (doc.len > 0) {
        if (!clip_doc_first_96(doc, dclip)) return false;
        if (!str_append_cstr(out, "  # ") || !str_append_bytes(out, dclip.data, dclip.len)) return false;
    }
    return true;
}

inline bool build_class_sig(const TapeView& tv, uint32_t node, Buf<uint8_t>& dclip, Buf<uint8_t>& out) noexcept {
    out.clear();
    bool any_dec = false;
    bool ok = true;
    tv.each_role(node, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept {
        if (!ok) return;
        if (any_dec) ok = ok && str_append_char(out, ' ');
        ok = ok && str_append_char(out, '@');
        ok = ok && str_append_span(out, tv.meta_str(d, PRISM_META_UNPARSE));
        any_dec = true;
    });
    if (!ok) return false;
    if (any_dec && !str_append_char(out, ' ')) return false;
    if (!str_append_cstr(out, "class ") || !str_append_span(out, tv.name(node))) return false;
    bool any_base = false;
    tv.each_role(node, PRISM_ROLE_BASES, [&](uint32_t b) noexcept {
        if (!ok) return;
        if (!any_base) ok = ok && str_append_char(out, '(');
        else ok = ok && str_append_cstr(out, ", ");
        ok = ok && str_append_span(out, tv.meta_str(b, PRISM_META_UNPARSE));
        any_base = true;
    });
    tv.each_role(node, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept {
        if (!ok) return;
        if (!any_base) ok = ok && str_append_char(out, '(');
        else ok = ok && str_append_cstr(out, ", ");
        ok = ok && str_append_span(out, tv.meta_str(kw, PRISM_META_UNPARSE));
        any_base = true;
    });
    if (!ok) return false;
    if (any_base && !str_append_char(out, ')')) return false;
    ByteSpan doc = tv.meta_str(node, PRISM_META_DOC_FIRST);
    if (doc.len > 0) {
        if (!clip_doc_first_96(doc, dclip)) return false;
        if (!str_append_cstr(out, "  # ") || !str_append_bytes(out, dclip.data, dclip.len)) return false;
    }
    return true;
}

inline ByteSpan strip_parens(ByteSpan s) noexcept {
    size_t lo = 0, hi = s.len;
    while (lo < hi && (s.ptr[lo] == '(' || s.ptr[lo] == ')')) ++lo;
    while (hi > lo && (s.ptr[hi - 1u] == '(' || s.ptr[hi - 1u] == ')')) --hi;
    return ByteSpan{s.ptr + lo, hi - lo};
}

inline bool is_docstring_stmt(const TapeView& tv, uint32_t node) noexcept {
    if (tv.kind(node) != PRISM_AST_EXPR) return false;
    uint32_t v = tv.first_role(node, PRISM_ROLE_VALUE);
    return v != PRISM_NONE_U32 && tv.is_const_str(v);
}

inline bool is_main_guard_node(const TapeView& tv, uint32_t test) noexcept {
    if (test == PRISM_NONE_U32 || tv.kind(test) != PRISM_AST_COMPARE) return false;
    uint32_t left = tv.first_role(test, PRISM_ROLE_LEFT);
    if (left == PRISM_NONE_U32 || !tv.is_name_eq(left, "__name__")) return false;
    if (tv.count_role(test, PRISM_ROLE_OPS) != 1u || tv.count_role(test, PRISM_ROLE_COMPARATORS) != 1u) return false;
    uint32_t op = tv.first_role(test, PRISM_ROLE_OPS);
    if (op == PRISM_NONE_U32 || tv.kind(op) != PRISM_AST_CMP_OP || tv.extra(op) != PRISM_CMPOP_EQ) return false;
    uint32_t cmp = tv.first_role(test, PRISM_ROLE_COMPARATORS);
    ByteSpan s{};
    return cmp != PRISM_NONE_U32 && tv.is_const_str(cmp, &s) && span_eq_cstr(s, "__main__");
}

struct SkelSeenSlot {
    uint64_t hash;
    uint32_t off;
    uint32_t len;
    uint32_t gen;
};

struct SkelEventScratch {
    prism::skel::PathBandInfo path_info;
    prism::skel::NoveltyScratch novelty;
    prism::skel::TermsScratch terms;
    prism::llm::LlmBandScratch llm;
    bool llm_eligible = false;
    Buf<uint8_t> body;
    Buf<uint8_t> sig_low;
    Buf<uint8_t> tbuf;
    Buf<uint8_t> tmp_line;
    Buf<uint8_t> tmp_doc;
    Buf<uint8_t> tmp_name;
    Buf<uint32_t> tmp_targets;
    Buf<uint32_t> root_body;
    Buf<uint8_t> root_seen_arena;
    Buf<SkelSeenSlot> root_seen_tbl;
    uint32_t root_seen_gen = 0u;
    Buf<uint8_t> root_sig_buf;
    Buf<uint8_t> root_eid_buf;
};

// Single-pass fused body scanner for novelty_crest + LLM content hits when body[0..min(len,3500)) is pure ASCII.
// Exact parity with novelty_crest_bytes_scratch(body) + count_llm_content_hits_ascii_ci(body, min(len,3500)).
inline double scan_body_novelty_and_llm_ascii(
    ByteSpan src,
    prism::skel::NoveltyScratch& nov_sc,
    uint32_t out_cc[12],
    bool* ok
) noexcept {
    *ok = true;
    prism::rt::mem_set(out_cc, 0, 12u * sizeof(uint32_t));
    if (src.len == 0) return 0.0;
    if (!nov_sc.reset_gen()) { *ok = false; return 0.0; }

    const uint8_t* p = src.ptr;
    const size_t slen = src.len;
    const size_t llm_lim = slen > 3500u ? 3500u : slen;

    size_t mask = nov_sc.cap - 1u;
    size_t total_kept = 0;
    size_t long_kept = 0;
    size_t unique_kept = 0;
    size_t res_skip_until = 0;
    uint8_t stack_w[128];

    auto starts_ci = [&](size_t off, size_t wlen, const char* lit, size_t ll) noexcept -> bool {
        if (wlen < ll) return false;
        for (size_t k = 0; k < ll; ++k) {
            if (prism::llm::kAsciiWordFoldTbl.v[p[off + k]] != static_cast<uint8_t>(lit[k])) return false;
        }
        return true;
    };

    auto nov_insert_slice = [&](size_t s0, size_t s1) noexcept -> bool {
        const size_t wlen = s1 - s0;
        if (wlen < 3u) return true;
        if (wlen <= 8u) {
            uint64_t packed = 0;
            for (size_t k = 0; k < wlen; ++k) {
                const uint8_t lc = prism::skel::kNovLowerTbl.v[p[s0 + k]];
                stack_w[k] = lc;
                packed |= static_cast<uint64_t>(lc) << (k * 8u);
            }
            if (wlen <= 6u && prism::skel::is_common_stop(ByteSpan{stack_w, wlen})) return true;
            total_kept += 1u;
            if (wlen == 8u) long_kept += 1u;
            if ((unique_kept + 1u) * 10u >= nov_sc.cap * 7u) {
                if (!nov_sc.grow()) return false;
                mask = nov_sc.cap - 1u;
            }
            const uint64_t sh = (packed * 0x9E3779B97F4A7C15ULL) ^ (packed >> 32u);
            size_t slot = static_cast<size_t>(sh) & mask;
            while (nov_sc.table[slot].gen == nov_sc.cur_gen) {
                if (nov_sc.table[slot].off == UINT32_MAX && nov_sc.table[slot].hash == packed) return true;
                slot = (slot + 1u) & mask;
            }
            nov_sc.table[slot] = prism::skel::NoveltyScratch::HashSlot{packed, UINT32_MAX, static_cast<uint32_t>(wlen), nov_sc.cur_gen};
            unique_kept += 1u;
            return true;
        }
        uint8_t* wp = stack_w;
        if (wlen > sizeof(stack_w)) {
            if (!nov_sc.heap_w.reserve(wlen)) return false;
            wp = nov_sc.heap_w.data;
        }
        for (size_t k = 0; k < wlen; ++k) wp[k] = prism::skel::kNovLowerTbl.v[p[s0 + k]];
        uint64_t h = prism::ds::fnv1a_bytes(wp, wlen);
        total_kept += 1u;
        long_kept += 1u;
        if ((unique_kept + 1u) * 10u >= nov_sc.cap * 7u) {
            if (!nov_sc.grow()) return false;
            mask = nov_sc.cap - 1u;
        }
        size_t slot = static_cast<size_t>(h) & mask;
        while (nov_sc.table[slot].gen == nov_sc.cur_gen) {
            if (nov_sc.table[slot].off != UINT32_MAX && nov_sc.table[slot].hash == h && nov_sc.table[slot].len == wlen &&
                prism::rt::mem_cmp(nov_sc.arena.data + nov_sc.table[slot].off, wp, wlen) == 0) {
                return true;
            }
            slot = (slot + 1u) & mask;
        }
        if (wlen > static_cast<size_t>(UINT32_MAX) ||
            nov_sc.arena.len > static_cast<size_t>(UINT32_MAX) - wlen) {
            return false;
        }
        const uint32_t off = static_cast<uint32_t>(nov_sc.arena.len);
        if (!nov_sc.arena.reserve(nov_sc.arena.len + wlen)) return false;
        prism::rt::mem_copy(nov_sc.arena.data + off, wp, wlen);
        nov_sc.arena.len += wlen;
        nov_sc.table[slot] = prism::skel::NoveltyScratch::HashSlot{h, off, static_cast<uint32_t>(wlen), nov_sc.cur_gen};
        unique_kept += 1u;
        return true;
    };

    size_t i = 0;
    while (i < slen) {
        const uint8_t lc0 = prism::skel::kNovLowerTbl.v[p[i]];
        if (!lc0) { ++i; continue; }
        if (lc0 <= static_cast<uint8_t>('9')) {
            // Digit-led run: skip for llm_band (no keyword/prefix/residual starts with digit);
            // for novelty_crest, scan for first [A-Za-z_] inside the run.
            size_t j = i + 1u;
            size_t alpha_pos = slen;
            while (j < slen) {
                const uint8_t lc = prism::skel::kNovLowerTbl.v[p[j]];
                if (!lc) break;
                if (alpha_pos == slen && lc > static_cast<uint8_t>('9')) alpha_pos = j;
                ++j;
            }
            if (alpha_pos < j && j - alpha_pos >= 3u) {
                if (!nov_insert_slice(alpha_pos, j)) { *ok = false; return 0.0; }
            }
            i = j;
            continue;
        }

        // [A-Za-z_]-led word: process BOTH novelty_crest (full [i..j)) and llm_band (when i < llm_lim)
        stack_w[0] = lc0;
        uint64_t packed = static_cast<uint64_t>(lc0);
        size_t j = i + 1u;
        size_t wlen = 1u;
        while (j < slen && wlen < 8u) {
            const uint8_t lc = prism::skel::kNovLowerTbl.v[p[j]];
            if (!lc) break;
            stack_w[wlen] = lc;
            packed |= static_cast<uint64_t>(lc) << (wlen * 8u);
            ++wlen;
            ++j;
        }
        const bool short_w = (j == slen || prism::skel::kNovLowerTbl.v[p[j]] == 0u);
        if (short_w) {
            if (wlen >= 3u && (wlen > 6u || !prism::skel::is_common_stop(ByteSpan{stack_w, wlen}))) {
                total_kept += 1u;
                if (wlen == 8u) long_kept += 1u;
                if ((unique_kept + 1u) * 10u >= nov_sc.cap * 7u) {
                    if (!nov_sc.grow()) { *ok = false; return 0.0; }
                    mask = nov_sc.cap - 1u;
                }
                const uint64_t sh = (packed * 0x9E3779B97F4A7C15ULL) ^ (packed >> 32u);
                size_t slot = static_cast<size_t>(sh) & mask;
                bool found = false;
                while (nov_sc.table[slot].gen == nov_sc.cur_gen) {
                    if (nov_sc.table[slot].off == UINT32_MAX && nov_sc.table[slot].hash == packed) {
                        found = true;
                        break;
                    }
                    slot = (slot + 1u) & mask;
                }
                if (!found) {
                    nov_sc.table[slot] = prism::skel::NoveltyScratch::HashSlot{packed, UINT32_MAX, static_cast<uint32_t>(wlen), nov_sc.cur_gen};
                    unique_kept += 1u;
                }
            }
        } else {
            while (j < slen && wlen < sizeof(stack_w)) {
                const uint8_t lc = prism::skel::kNovLowerTbl.v[p[j]];
                if (!lc) break;
                stack_w[wlen++] = lc;
                ++j;
            }
            uint8_t* wp = stack_w;
            if (j < slen && prism::skel::kNovLowerTbl.v[p[j]] != 0u) {
                while (j < slen && prism::skel::kNovLowerTbl.v[p[j]] != 0u) ++j;
                wlen = j - i;
                if (!nov_sc.heap_w.reserve(wlen)) { *ok = false; return 0.0; }
                wp = nov_sc.heap_w.data;
                prism::rt::mem_copy(wp, stack_w, sizeof(stack_w));
                for (size_t k = sizeof(stack_w); k < wlen; ++k) {
                    wp[k] = prism::skel::kNovLowerTbl.v[p[i + k]];
                }
            }
            uint64_t h = prism::ds::fnv1a_bytes(wp, wlen);
            total_kept += 1u;
            long_kept += 1u;
            if ((unique_kept + 1u) * 10u >= nov_sc.cap * 7u) {
                if (!nov_sc.grow()) { *ok = false; return 0.0; }
                mask = nov_sc.cap - 1u;
            }
            size_t slot = static_cast<size_t>(h) & mask;
            bool found = false;
            while (nov_sc.table[slot].gen == nov_sc.cur_gen) {
                if (nov_sc.table[slot].off != UINT32_MAX && nov_sc.table[slot].hash == h && nov_sc.table[slot].len == wlen &&
                    prism::rt::mem_cmp(nov_sc.arena.data + nov_sc.table[slot].off, wp, wlen) == 0) {
                    found = true;
                    break;
                }
                slot = (slot + 1u) & mask;
            }
            if (!found) {
                if (wlen > static_cast<size_t>(UINT32_MAX) ||
                    nov_sc.arena.len > static_cast<size_t>(UINT32_MAX) - wlen) {
                    *ok = false; return 0.0;
                }
                const uint32_t off = static_cast<uint32_t>(nov_sc.arena.len);
                if (!nov_sc.arena.reserve(nov_sc.arena.len + wlen)) { *ok = false; return 0.0; }
                prism::rt::mem_copy(nov_sc.arena.data + off, wp, wlen);
                nov_sc.arena.len += wlen;
                nov_sc.table[slot] = prism::skel::NoveltyScratch::HashSlot{h, off, static_cast<uint32_t>(wlen), nov_sc.cur_gen};
                unique_kept += 1u;
            }
        }

        if (i < llm_lim) {
            const size_t j_llm = (j <= llm_lim) ? j : llm_lim;
            const size_t lw = j_llm - i;
            if (lw >= 3u && lw <= 23u) {
                if ((prism::llm::kWordFilter.len_mask[lc0] & (1u << lw)) != 0u) {
                    const uint8_t wc1 = stack_w[1];
                    if ((prism::llm::kWordFilter.second_mask[lc0] & (1ULL << prism::llm::kWordFilter.char37[wc1])) != 0ULL) {
                        uint32_t h32 = (2166136261u ^ lc0) * 16777619u;
                        h32 = (h32 ^ wc1) * 16777619u;
                        for (size_t k = 2u; k < lw; ++k) {
                            h32 = (h32 ^ stack_w[k]) * 16777619u;
                        }
                        int bi = prism::llm::lookup_word_band_folded_hashed(stack_w, lw, h32);
                        if (bi >= 0) out_cc[bi] += 1u;
                    }
                }
            }
            if (lw >= 6u && (lc0 == 'q' || lc0 == 'd' || lc0 == 'r')) {
                for (const auto& pr : prism::llm_data::kContentPrefixes) {
                    if (starts_ci(i, lw, pr.prefix, pr.len)) {
                        out_cc[pr.band_idx] += 1u;
                        break;
                    }
                }
            }
            if (i >= res_skip_until) {
                bool maybe_res = false;
                switch (lc0) {
                case 'p': maybe_res = (lw == 4u && j_llm < llm_lim && p[j_llm] == '@' && starts_ci(i, lw, "pass", 4)); break;
                case 's': maybe_res = (lw >= 3u && starts_ci(i, lw, "swe", 3)); break;
                case 'h': maybe_res = (lw == 9u && starts_ci(i, lw, "humaneval", 9)); break;
                case 'm': maybe_res = (lw == 4u && starts_ci(i, lw, "mbpp", 4)); break;
                case 'r': maybe_res = (lw == 4u && starts_ci(i, lw, "role", 4)) || (lw >= 3u && starts_ci(i, lw, "red", 3)); break;
                case 'j': maybe_res = (lw == 5u && starts_ci(i, lw, "jsonl", 5)); break;
                case 't': maybe_res = (lw == 6u && starts_ci(i, lw, "triton", 6)); break;
                case 'a': maybe_res = (lw == 6u && starts_ci(i, lw, "apache", 6)); break;
                case 'c': maybe_res = (lw == 2u && starts_ci(i, lw, "cc", 2)); break;
                default: break;
                }
                if (maybe_res) {
                    int band = -1;
                    size_t end = prism::llm::match_residual_at_impl<true>(p, llm_lim, i, &band);
                    if (end > i && band >= 0) {
                        out_cc[band] += 1u;
                        res_skip_until = end;
                    }
                }
            }
        }
        i = j;
    }

    if (total_kept == 0) return 0.0;
    const double n = static_cast<double>(total_kept);
    const double unique_ratio = static_cast<double>(unique_kept) / n;
    const double long_ratio = static_cast<double>(long_kept) / n;
    double val = 0.65 * unique_ratio + 0.35 * long_ratio;
    if (val > 1.0) val = 1.0;
    return prism::rt::round_ndigits(val, 4);
}

inline size_t u32_dec_len(uint32_t v) noexcept {
    if (v < 10u) return 1u;
    if (v < 100u) return 2u;
    if (v < 1000u) return 3u;
    if (v < 10000u) return 4u;
    if (v < 100000u) return 5u;
    if (v < 1000000u) return 6u;
    if (v < 10000000u) return 7u;
    if (v < 100000000u) return 8u;
    if (v < 1000000000u) return 9u;
    return 10u;
}

static_assert(sizeof(PrismSkelItem) == 80u, "PrismSkelItem ABI layout mismatch");
static_assert(offsetof(PrismSkelItem, container_end_line) == 60u, "PrismSkelItem.container_end_line offset mismatch");
static_assert(offsetof(PrismSkelItem, novelty_crest) == 64u, "PrismSkelItem.novelty_crest offset mismatch");

inline bool make_event_raw(
    ByteSpan path,
    ByteSpan src,
    const Buf<LineSpan>& src_lines,
    bool src_all_lf,
    bool has_explicit_band,
    uint8_t explicit_band_id,
    ByteSpan eid,
    ByteSpan kind,
    uint32_t start,
    uint32_t end,
    ByteSpan sig,
    uint32_t container_end_line,
    uint32_t eid_len_for_toks,
    uint32_t options,
    SkelEventScratch& sc,
    Buf<PrismSkelItem>& items,
    Buf<uint8_t>& pool
) noexcept {
    // Build body = "\n".join(lines[start-1 : end]); zero-copy slice when source is pure LF.
    ByteSpan body_sp{nullptr, 0};
    size_t nlines = src_lines.len;
    if (start >= 1u && static_cast<size_t>(start) <= nlines) {
        size_t lo_idx = static_cast<size_t>(start) - 1u;
        size_t hi_idx = end < nlines ? static_cast<size_t>(end) : nlines;
        if (lo_idx < hi_idx) {
            if (src_all_lf) {
                size_t s0 = src_lines.data[lo_idx].start;
                size_t s1 = src_lines.data[hi_idx - 1u].end;
                body_sp = ByteSpan{src.ptr + s0, s1 - s0};
            } else {
                sc.body.clear();
                for (size_t li = lo_idx; li < hi_idx; ++li) {
                    if (li > lo_idx && !sc.body.push('\n')) return false;
                    LineSpan ls = src_lines.data[li];
                    if (!str_append_bytes(sc.body, src.ptr + ls.start, ls.end - ls.start)) return false;
                }
                body_sp = ByteSpan{sc.body.data, sc.body.len};
            }
        }
    }
    uint8_t band_id = 0;
    if (has_explicit_band) {
        band_id = explicit_band_id < 12u ? explicit_band_id : 0u;
    } else {
        bool ok = true;
        band_id = prism::skel::infer_se_band_with_path(sc.path_info, sig, sc.sig_low, &ok);
        if (!ok) return false;
    }
    ByteSpan band_nm = prism::ds::cspan(kBandNames[band_id]);
    uint32_t raw_toks = prism::skel::estimate_tokens_len(body_sp.len);

    // Exact byte lengths of `[<band>:addr|stub|full] <eid> (L<start>-L<end>)[: <sig>]` without materializing strings.
    const size_t tok_eid_len = (eid_len_for_toks > 0u) ? static_cast<size_t>(eid_len_for_toks) : eid.len;
    const size_t addr_len = 14u + band_nm.len + tok_eid_len + u32_dec_len(start) + u32_dec_len(end);
    const size_t stub_len = addr_len + (sig.len > 0 ? (2u + sig.len) : 0u);
    const size_t full_bytes = 2u + addr_len + body_sp.len;
    const uint32_t full_toks = prism::skel::estimate_tokens_len(full_bytes);

    bool ok_crest = true;
    double crest = 0.0;
    uint32_t fused_cc[12]{};
    bool has_fused_cc = false;
    if (sc.llm_eligible && body_sp.len > 0) {
        const size_t llm_lim = body_sp.len > 3500u ? 3500u : body_sp.len;
        if (prism::llm::is_all_ascii_swar(body_sp.ptr, llm_lim)) {
            crest = scan_body_novelty_and_llm_ascii(body_sp, sc.novelty, fused_cc, &ok_crest);
            has_fused_cc = true;
        } else {
            crest = prism::skel::novelty_crest_bytes_scratch(body_sp, sc.novelty, &ok_crest);
        }
    } else {
        crest = prism::skel::novelty_crest_bytes_scratch(body_sp, sc.novelty, &ok_crest);
    }
    if (!ok_crest) return false;
    double prog = prism::rt::round_ndigits(
        static_cast<double>(start > 0 ? start - 1u : 0u) / static_cast<double>(nlines > 0 ? nlines : 1u), 3);

    PrismSkelItem item{};
    item.start_line = start;
    item.end_line = end;
    item.raw_tokens = raw_toks;
    item.stub_tokens = prism::skel::estimate_tokens_len(stub_len);
    item.addr_tokens = prism::skel::estimate_tokens_len(addr_len);
    item.full_tokens = full_toks;
    item.band_id = band_id;
    item.container_end_line = container_end_line;
    item.novelty_crest = crest;
    item.section_progress = prog;

    if (!str_append_str_pool(pool, eid, &item.event_id_off, &item.event_id_len)) return false;
    if (!str_append_str_pool(pool, kind, &item.kind_off, &item.kind_len)) return false;
    if (!str_append_str_pool(pool, sig, &item.sig_off, &item.sig_len)) return false;

    if (sc.llm_eligible) {
        uint8_t llm_bid = 0u;
        if (prism::llm::infer_llm_band_one_scratch(
                path, body_sp, sig, ByteSpan{nullptr, 0}, sc.llm, &llm_bid,
                has_fused_cc ? fused_cc : nullptr) != PRISM_OK) {
            return false;
        }
        item.reserved[0] = static_cast<uint8_t>(llm_bid + 1u);
    }
    if ((options & PRISM_SKEL_OPT_COMPUTE_TERMS) != 0u && body_sp.len > 0) {
        PrismStatus st = prism::skel::extract_terms_scratch(body_sp, sc.terms, sc.tbuf);
        if (st == PRISM_ERR_UNSUPPORTED) {
            item.reserved[1] = 1u;
        } else if (st != PRISM_OK) {
            return false;
        } else {
            if (!str_append_str_pool(pool, ByteSpan{sc.tbuf.data, sc.tbuf.len}, &item.terms_off, &item.terms_len)) return false;
        }
    }
    return items.push(item);
}

inline bool make_event(
    const TapeView& tv,
    ByteSpan eid,
    ByteSpan kind,
    uint32_t start,
    uint32_t end,
    ByteSpan sig,
    uint32_t options,
    SkelEventScratch& sc,
    Buf<PrismSkelItem>& items,
    Buf<uint8_t>& pool
) noexcept {
    return make_event_raw(
        tv.path(), tv.src(), tv.src_lines, tv.src_all_lf,
        (tv.t->flags & PRISM_TAPE_F_HAS_EXPLICIT_BAND) != 0u,
        static_cast<uint8_t>(tv.t->explicit_band_id < 12u ? tv.t->explicit_band_id : 0u),
        eid, kind, start, end, sig, 0u, 0u, options, sc, items, pool
    );
}

inline bool statement_events(
    const TapeView& tv,
    const Buf<uint32_t>& body,
    ByteSpan prefix,
    uint32_t floor_line,
    uint32_t options,
    uint32_t depth,
    SkelEventScratch& sc,
    Buf<PrismSkelItem>& items,
    Buf<uint8_t>& pool
) noexcept {
    if (depth > 256u) return false;
    Buf<uint8_t> local_seen_arena;
    Buf<SkelSeenSlot> local_seen_tbl;
    Buf<uint8_t> local_sig_buf, local_eid_buf;
    Buf<uint8_t>& seen_arena = (depth == 0u) ? sc.root_seen_arena : local_seen_arena;
    Buf<SkelSeenSlot>& seen_tbl = (depth == 0u) ? sc.root_seen_tbl : local_seen_tbl;
    Buf<uint8_t>& sig_buf = (depth == 0u) ? sc.root_sig_buf : local_sig_buf;
    Buf<uint8_t>& eid_buf = (depth == 0u) ? sc.root_eid_buf : local_eid_buf;
    seen_arena.clear();
    uint32_t seen_gen = 1u;
    if (depth == 0u) {
        if (seen_tbl.cap == 0u) {
            if (!seen_tbl.resize_zero(64u)) return false;
            sc.root_seen_gen = 1u;
        } else {
            ++sc.root_seen_gen;
            if (sc.root_seen_gen == 0u) {
                prism::rt::mem_set(seen_tbl.data, 0, seen_tbl.cap * sizeof(SkelSeenSlot));
                sc.root_seen_gen = 1u;
            }
        }
        seen_gen = sc.root_seen_gen;
    }
    struct OffsetLen { uint32_t off; uint32_t len; };
    size_t seen_count = 0;
    auto seen_grow = [&]() noexcept -> bool {
        size_t ncap = seen_tbl.cap ? seen_tbl.cap * 2u : 64u;
        Buf<SkelSeenSlot> nt;
        if (!nt.resize_zero(ncap)) return false;
        size_t mask = ncap - 1u;
        for (size_t k = 0; k < seen_tbl.cap; ++k) {
            if (seen_tbl.data[k].gen != seen_gen) continue;
            size_t s = static_cast<size_t>(seen_tbl.data[k].hash) & mask;
            while (nt.data[s].gen == seen_gen) s = (s + 1u) & mask;
            nt.data[s] = seen_tbl.data[k];
        }
        seen_tbl = static_cast<Buf<SkelSeenSlot>&&>(nt);
        return true;
    };
    auto has_seen = [&](ByteSpan s) noexcept -> bool {
        if (seen_tbl.cap == 0 || seen_count == 0) return false;
        uint64_t h = prism::ds::fnv1a_bytes(s.ptr, s.len);
        size_t mask = seen_tbl.cap - 1u;
        size_t slot = static_cast<size_t>(h) & mask;
        while (seen_tbl.data[slot].gen == seen_gen) {
            const auto& e = seen_tbl.data[slot];
            if (e.hash == h && e.len == s.len &&
                (s.len == 0 || prism::rt::mem_cmp(seen_arena.data + e.off, s.ptr, s.len) == 0)) {
                return true;
            }
            slot = (slot + 1u) & mask;
        }
        return false;
    };
    auto mark_seen = [&](uint32_t off, uint32_t len) noexcept -> bool {
        if ((seen_count + 1u) * 10u >= seen_tbl.cap * 7u && !seen_grow()) return false;
        uint64_t h = prism::ds::fnv1a_bytes(seen_arena.data + off, len);
        size_t mask = seen_tbl.cap - 1u;
        size_t slot = static_cast<size_t>(h) & mask;
        while (seen_tbl.data[slot].gen == seen_gen) {
            const auto& e = seen_tbl.data[slot];
            if (e.hash == h && e.len == len &&
                (len == 0 || prism::rt::mem_cmp(seen_arena.data + e.off, seen_arena.data + off, len) == 0)) {
                return true;
            }
            slot = (slot + 1u) & mask;
        }
        seen_tbl.data[slot] = SkelSeenSlot{h, off, len, seen_gen};
        ++seen_count;
        return true;
    };
    auto add_ev = [&](ByteSpan name, ByteSpan kind, uint32_t start, uint32_t end, ByteSpan sig, Buf<uint8_t>& out_eid) -> bool {
        out_eid.clear();
        if (!str_append_span(out_eid, tv.path()) || !str_append_cstr(out_eid, "::") ||
            !str_append_span(out_eid, prefix) || !str_append_span(out_eid, name)) {
            return false;
        }
        if (has_seen(ByteSpan{out_eid.data, out_eid.len})) {
            if (!str_append_cstr(out_eid, "@L") || !str_append_u32_dec(out_eid, start)) return false;
        }
        uint32_t off = static_cast<uint32_t>(seen_arena.len);
        if (!str_append_bytes(seen_arena, out_eid.data, out_eid.len)) return false;
        if (!mark_seen(off, static_cast<uint32_t>(out_eid.len))) return false;
        return make_event(tv, ByteSpan{out_eid.data, out_eid.len}, kind, start, end, sig, options, sc, items, pool);
    };

    size_t i = 0;
    uint32_t floor = floor_line;
    while (i < body.len) {
        uint32_t node = body.data[i];
        uint32_t start = span_start(tv, node, floor);
        uint32_t end = tv.end_line(node);
        if (start <= floor) {
            if (end <= floor) {
                ++i;
                continue;
            }
            start = floor + 1u;
        }
        uint8_t nk = tv.kind(node);
        if (nk == PRISM_AST_IMPORT || nk == PRISM_AST_IMPORT_FROM) {
            size_t j = i;
            while (j + 1u < body.len) {
                uint8_t mk = tv.kind(body.data[j + 1u]);
                if (mk == PRISM_AST_IMPORT || mk == PRISM_AST_IMPORT_FROM) ++j;
                else break;
            }
            // Collect unique module names in insertion order
            Buf<uint8_t> mods_arena;
            Buf<OffsetLen> mods_list;
            auto add_mod = [&](ByteSpan m) -> bool {
                for (size_t k = 0; k < mods_list.len; ++k) {
                    if (ByteSpan{mods_arena.data + mods_list.data[k].off, mods_list.data[k].len} == m) return true;
                }
                uint32_t off = static_cast<uint32_t>(mods_arena.len);
                if (!str_append_span(mods_arena, m)) return false;
                return mods_list.push(OffsetLen{off, static_cast<uint32_t>(m.len)});
            };
            Buf<uint8_t> tmp_mod;
            bool ok = true;
            for (size_t k = i; k <= j; ++k) {
                uint32_t imp = body.data[k];
                if (tv.kind(imp) == PRISM_AST_IMPORT) {
                    tv.each_role(imp, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        if (!ok) return;
                        ok = add_mod(tv.name(al));
                    });
                } else {
                    tmp_mod.clear();
                    uint32_t lvl = tv.extra(imp);
                    for (uint32_t d = 0; d < lvl; ++d) ok = ok && tmp_mod.push('.');
                    ok = ok && str_append_span(tmp_mod, tv.name(imp));
                    if (ok) ok = add_mod(ByteSpan{tmp_mod.data, tmp_mod.len});
                }
                if (!ok) return false;
            }
            Buf<uint8_t> joined;
            if (!str_append_cstr(joined, "imports: ")) return false;
            for (size_t k = 0; k < mods_list.len; ++k) {
                if (k > 0 && !str_append_cstr(joined, ", ")) return false;
                if (!str_append_bytes(joined, mods_arena.data + mods_list.data[k].off, mods_list.data[k].len)) return false;
            }
            if (!clip_sig(ByteSpan{joined.data, joined.len}, sig_buf)) return false;
            floor = tv.end_line(body.data[j]);
            if (!add_ev(prism::ds::cspan("imports"), prism::ds::cspan("imports"), start, floor, ByteSpan{sig_buf.data, sig_buf.len}, eid_buf)) {
                return false;
            }
            i = j + 1u;
            continue;
        }
        ++i;
        floor = end;
        if (nk == PRISM_AST_FUNCTION_DEF || nk == PRISM_AST_ASYNC_FUNCTION_DEF) {
            const char* kstr = (prefix.len > 0) ? "method" : (nk == PRISM_AST_ASYNC_FUNCTION_DEF ? "async_func" : "func");
            if (!build_def_sig(tv, node, sc.tmp_doc, sig_buf)) return false;
            if (!add_ev(tv.name(node), prism::ds::cspan(kstr), start, end, ByteSpan{sig_buf.data, sig_buf.len}, eid_buf)) {
                return false;
            }
        } else if (nk == PRISM_AST_CLASS_DEF) {
            Buf<uint32_t> cbody;
            if (!tv.role_children(node, PRISM_ROLE_BODY, cbody)) return false;
            size_t first_idx = cbody.len;
            for (size_t k = 0; k < cbody.len; ++k) {
                uint8_t mk = tv.kind(cbody.data[k]);
                if (mk == PRISM_AST_FUNCTION_DEF || mk == PRISM_AST_ASYNC_FUNCTION_DEF || mk == PRISM_AST_CLASS_DEF) {
                    first_idx = k;
                    break;
                }
            }
            uint32_t head_end = end;
            uint32_t member_floor = tv.line(node);
            bool has_members = (first_idx < cbody.len);
            if (has_members) {
                if (first_idx > 0) {
                    member_floor = tv.end_line(cbody.data[first_idx - 1u]);
                }
                uint32_t ms = span_start(tv, cbody.data[first_idx], member_floor);
                head_end = (ms > 0 && ms - 1u > start) ? (ms - 1u) : start;
                while (head_end > start && tv.line_text(head_end).len == 0) --head_end;
                if (head_end > member_floor) member_floor = head_end;
            }
            if (!build_class_sig(tv, node, sc.tmp_doc, sig_buf)) return false;
            if (!add_ev(tv.name(node), prism::ds::cspan("class"), start, head_end, ByteSpan{sig_buf.data, sig_buf.len}, eid_buf)) {
                return false;
            }
            if (has_members) {
                // name = cls_id.split("::", 1)[1]
                ByteSpan cid{eid_buf.data, eid_buf.len};
                size_t sep = cid.len;
                for (size_t k = 0; k + 1u < cid.len; ++k) {
                    if (cid.ptr[k] == ':' && cid.ptr[k + 1u] == ':') { sep = k + 2u; break; }
                }
                Buf<uint8_t> sub_prefix;
                if (!str_append_bytes(sub_prefix, cid.ptr + sep, cid.len - sep) || !sub_prefix.push('.')) return false;
                Buf<uint32_t> tail;
                for (size_t k = first_idx; k < cbody.len; ++k) {
                    if (!tail.push(cbody.data[k])) return false;
                }
                if (!statement_events(tv, tail, ByteSpan{sub_prefix.data, sub_prefix.len}, member_floor, options, depth + 1u, sc, items, pool)) {
                    return false;
                }
            }
        } else if (prefix.len == 0 && i == 1u && is_docstring_stmt(tv, node)) {
            ByteSpan doc = tv.meta_str(node, PRISM_META_DOC_FIRST);
            if (doc.len == 0) doc = prism::ds::cspan("\"\"\"");
            if (!clip_sig(doc, sig_buf)) return false;
            if (!add_ev(prism::ds::cspan("__doc__"), prism::ds::cspan("doc"), start, end, ByteSpan{sig_buf.data, sig_buf.len}, eid_buf)) {
                return false;
            }
        } else if (nk == PRISM_AST_ASSIGN || nk == PRISM_AST_ANN_ASSIGN || nk == PRISM_AST_AUG_ASSIGN) {
            sc.tmp_targets.clear();
            auto push_targets = [&](uint32_t asn) -> bool {
                if (tv.kind(asn) == PRISM_AST_ASSIGN) {
                    bool ok = true;
                    tv.each_role(asn, PRISM_ROLE_TARGETS, [&](uint32_t tg) noexcept {
                        if (!ok) return;
                        ok = sc.tmp_targets.push(tg);
                    });
                    return ok;
                }
                uint32_t tg = tv.first_role(asn, PRISM_ROLE_TARGET);
                return tg == PRISM_NONE_U32 || sc.tmp_targets.push(tg);
            };
            if (!push_targets(node)) return false;
            while (i < body.len) {
                uint32_t nxt = body.data[i];
                uint8_t xk = tv.kind(nxt);
                if ((xk == PRISM_AST_ASSIGN || xk == PRISM_AST_ANN_ASSIGN || xk == PRISM_AST_AUG_ASSIGN) &&
                    tv.line(nxt) <= end) {
                    if (!push_targets(nxt)) return false;
                    uint32_t ne = tv.end_line(nxt);
                    if (ne > end) end = ne;
                    ++i;
                } else {
                    break;
                }
            }
            floor = end;
            sc.tmp_name.clear();
            for (size_t k = 0; k < sc.tmp_targets.len; ++k) {
                if (k > 0 && !str_append_cstr(sc.tmp_name, ", ")) return false;
                ByteSpan u = strip_parens(tv.meta_str(sc.tmp_targets.data[k], PRISM_META_UNPARSE));
                if (!str_append_span(sc.tmp_name, u)) return false;
            }
            if (!first_line_sig(tv, node, sc.tmp_line, sig_buf)) return false;
            if (!add_ev(ByteSpan{sc.tmp_name.data, sc.tmp_name.len}, prism::ds::cspan("const"), start, end, ByteSpan{sig_buf.data, sig_buf.len}, eid_buf)) {
                return false;
            }
        } else if (nk == PRISM_AST_IF && is_main_guard_node(tv, tv.first_role(node, PRISM_ROLE_TEST))) {
            if (!first_line_sig(tv, node, sc.tmp_line, sig_buf)) return false;
            if (!add_ev(prism::ds::cspan("__main__"), prism::ds::cspan("block"), start, end, ByteSpan{sig_buf.data, sig_buf.len}, eid_buf)) {
                return false;
            }
        } else {
            sc.tmp_name.clear();
            const char* kl = stmt_kind_lower(nk, tv.name(node));
            if (nk == PRISM_AST_OTHER && tv.name(node).len > 0) {
                if (!str_append_span(sc.tmp_name, tv.name(node))) return false;
            } else {
                if (!str_append_cstr(sc.tmp_name, kl)) return false;
            }
            if (!str_append_cstr(sc.tmp_name, "@L") || !str_append_u32_dec(sc.tmp_name, tv.line(node))) return false;
            if (!first_line_sig(tv, node, sc.tmp_line, sig_buf)) return false;
            if (!add_ev(ByteSpan{sc.tmp_name.data, sc.tmp_name.len}, prism::ds::cspan("block"), start, end, ByteSpan{sig_buf.data, sig_buf.len}, eid_buf)) {
                return false;
            }
        }
    }
    return true;
}

inline PrismStatus extract_python_skeleton_tape_reused(
    const PrismAstTape* tape,
    uint32_t options,
    bool trusted,
    TapeView& tv,
    SkelEventScratch& sc,
    PrismSkelBatchOut* out
) noexcept {
    if (!out || out->struct_size < sizeof(PrismSkelBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr;
    out->count = 0;
    out->str_buf = nullptr;
    out->str_len = 0;
    if (!tape) return PRISM_ERR_INVALID_ARG;
    if (tape->struct_size < sizeof(PrismAstTape)) return PRISM_ERR_ABI_MISMATCH;
    bool tv_oom = false;
    if (!tv.init_ex(tape, !trusted, false, &tv_oom)) return tv_oom ? PRISM_ERR_NOMEM : PRISM_ERR_INVALID_ARG;
    if (tv.src_lines.len == 0) return PRISM_OK;

    sc.llm_eligible = ((options & PRISM_SKEL_OPT_LLM_BAND) != 0u) && !tv.src_has_extra_delim;
    if (!(tv.t->flags & PRISM_TAPE_F_HAS_EXPLICIT_BAND)) {
        if (!prism::skel::init_path_band_info(tv.path(), &sc.path_info)) return PRISM_ERR_NOMEM;
    }
    Buf<PrismSkelItem> items;
    Buf<uint8_t> pool;
    sc.root_body.clear();
    if (!tv.role_children(tv.t->root_node, PRISM_ROLE_BODY, sc.root_body)) return PRISM_ERR_NOMEM;
    if (sc.root_body.len > 0) {
        size_t item_hint = sc.root_body.len < 65536u ? (sc.root_body.len + 4u) : 65536u;
        size_t pool_hint = sc.root_body.len < 65536u ? (sc.root_body.len * 64u + 128u) : 4194304u;
        if (!items.reserve(item_hint)) return PRISM_ERR_NOMEM;
        if (!pool.reserve(pool_hint)) return PRISM_ERR_NOMEM;
    }
    if (!statement_events(tv, sc.root_body, ByteSpan{nullptr, 0}, 0u, options, 0u, sc, items, pool)) return PRISM_ERR_NOMEM;

    if (items.len == 0) {
        size_t first_nb = tv.src_lines.len, last_nb = 0;
        for (size_t i = 0; i < tv.src_lines.len; ++i) {
            ByteSpan tr = trim_py_space(ByteSpan{tv.src().ptr + tv.src_lines.data[i].start, tv.src_lines.data[i].end - tv.src_lines.data[i].start});
            if (tr.len > 0) {
                if (first_nb == tv.src_lines.len) first_nb = i;
                last_nb = i;
            }
        }
        if (first_nb < tv.src_lines.len) {
            Buf<uint8_t> eid, sig;
            if (!str_append_span(eid, tv.path()) || !str_append_cstr(eid, "::__comments__")) return PRISM_ERR_NOMEM;
            ByteSpan fl = trim_py_space(ByteSpan{tv.src().ptr + tv.src_lines.data[first_nb].start, tv.src_lines.data[first_nb].end - tv.src_lines.data[first_nb].start});
            if (!clip_sig(fl, sig)) return PRISM_ERR_NOMEM;
            if (!make_event(tv, ByteSpan{eid.data, eid.len}, prism::ds::cspan("doc"),
                            static_cast<uint32_t>(first_nb + 1u), static_cast<uint32_t>(last_nb + 1u),
                            ByteSpan{sig.data, sig.len}, options, sc, items, pool)) {
                return PRISM_ERR_NOMEM;
            }
        }
    }

    if (items.len > 0) {
        out->items = items.data;
        out->count = items.len;
        items.data = nullptr; items.len = 0; items.cap = 0;
    }
    if (pool.len > 0) {
        out->str_buf = pool.data;
        out->str_len = pool.len;
        pool.data = nullptr; pool.len = 0; pool.cap = 0;
    }
    return PRISM_OK;
}

inline PrismStatus extract_python_skeleton_tape(
    const PrismAstTape* tape,
    uint32_t options,
    PrismSkelBatchOut* out
) noexcept {
    TapeView tv;
    SkelEventScratch sc;
    return extract_python_skeleton_tape_reused(tape, options, false, tv, sc, out);
}

// ================================================================
// AST Seam-Edge Extractor (extract_ast_seam_edges Python subset)
// ================================================================

struct StrStrMap {
    SpanMap<ByteSpan> map;
    size_t live_ = 0;

    void clear() noexcept {
        if (map.table && map.cap) {
            prism::rt::mem_set(map.table, 0, map.cap * sizeof(SpanMap<ByteSpan>::Entry));
        }
        map.count = 0;
        live_ = 0;
    }
    bool set(ByteSpan k, ByteSpan v) noexcept {
        ByteSpan* slot = map.upsert(k.ptr, k.len);
        if (!slot) return false;
        if (slot->ptr == nullptr && slot->len == 0) ++live_;
        *slot = v;
        return true;
    }
    bool erase(ByteSpan k) noexcept {
        if (map.cap == 0) return false;
        uint64_t h = prism::ds::fnv1a_bytes(k.ptr, k.len);
        size_t s = static_cast<size_t>(h) & map.mask;
        while (map.table[s].used) {
            auto& e = map.table[s];
            if (e.hash == h && e.len == k.len && (k.len == 0 || prism::rt::mem_cmp(e.ptr, k.ptr, k.len) == 0)) {
                if (e.val.ptr != nullptr || e.val.len != 0) {
                    e.val = ByteSpan{nullptr, 0};
                    --live_;
                    return true;
                }
                return false;
            }
            s = (s + 1u) & map.mask;
        }
        return false;
    }
    bool get(ByteSpan k, ByteSpan* out) const noexcept {
        const ByteSpan* v = map.find(k.ptr, k.len);
        if (!v || (v->ptr == nullptr && v->len == 0)) return false;
        if (out) *out = *v;
        return true;
    }
    bool copy_from(const StrStrMap& o) noexcept {
        clear();
        for (size_t i = 0; i < o.map.cap; ++i) {
            const auto& e = o.map.table[i];
            if (e.used && (e.val.ptr != nullptr || e.val.len != 0)) {
                if (!set(ByteSpan{e.ptr, e.len}, e.val)) return false;
            }
        }
        return true;
    }
    void swap_with(StrStrMap& o) noexcept {
        auto* tt = map.table; map.table = o.map.table; o.map.table = tt;
        size_t tm = map.mask; map.mask = o.map.mask; o.map.mask = tm;
        size_t tc = map.count; map.count = o.map.count; o.map.count = tc;
        size_t tp = map.cap; map.cap = o.map.cap; o.map.cap = tp;
        size_t tl = live_; live_ = o.live_; o.live_ = tl;
    }
    bool update_from(const StrStrMap& o) noexcept {
        for (size_t i = 0; i < o.map.cap; ++i) {
            const auto& e = o.map.table[i];
            if (e.used && (e.val.ptr != nullptr || e.val.len != 0)) {
                if (!set(ByteSpan{e.ptr, e.len}, e.val)) return false;
            }
        }
        return true;
    }
};

struct SymAliasVal {
    ByteSpan target_path;
    ByteSpan orig_name;
    uint8_t valid = 0;
};

struct SymAliasMap {
    SpanMap<SymAliasVal> map;

    void clear() noexcept {
        if (map.table && map.cap) {
            prism::rt::mem_set(map.table, 0, map.cap * sizeof(SpanMap<SymAliasVal>::Entry));
        }
        map.count = 0;
    }
    bool set(ByteSpan k, ByteSpan tp, ByteSpan orig) noexcept {
        SymAliasVal* v = map.upsert(k.ptr, k.len);
        if (!v) return false;
        v->target_path = tp;
        v->orig_name = orig;
        v->valid = 1u;
        return true;
    }
    void erase(ByteSpan k) noexcept {
        if (map.cap == 0) return;
        uint64_t h = prism::ds::fnv1a_bytes(k.ptr, k.len);
        size_t s = static_cast<size_t>(h) & map.mask;
        while (map.table[s].used) {
            auto& e = map.table[s];
            if (e.hash == h && e.len == k.len && (k.len == 0 || prism::rt::mem_cmp(e.ptr, k.ptr, k.len) == 0)) {
                e.val.valid = 0u;
                return;
            }
            s = (s + 1u) & map.mask;
        }
    }
    bool get(ByteSpan k, ByteSpan* tp, ByteSpan* orig) const noexcept {
        const SymAliasVal* v = map.find(k.ptr, k.len);
        if (!v || !v->valid) return false;
        if (tp) *tp = v->target_path;
        if (orig) *orig = v->orig_name;
        return true;
    }
    void swap_with(SymAliasMap& o) noexcept {
        auto* tt = map.table; map.table = o.map.table; o.map.table = tt;
        size_t tm = map.mask; map.mask = o.map.mask; o.map.mask = tm;
        size_t tc = map.count; map.count = o.map.count; o.map.count = tc;
        size_t tp = map.cap; map.cap = o.map.cap; o.map.cap = tp;
    }
    bool copy_from(const SymAliasMap& o) noexcept {
        clear();
        for (size_t i = 0; i < o.map.cap; ++i) {
            const auto& e = o.map.table[i];
            if (e.used && e.val.valid) {
                if (!set(ByteSpan{e.ptr, e.len}, e.val.target_path, e.val.orig_name)) return false;
            }
        }
        return true;
    }
    bool update_from(const SymAliasMap& o) noexcept {
        for (size_t i = 0; i < o.map.cap; ++i) {
            const auto& e = o.map.table[i];
            if (e.used && e.val.valid) {
                if (!set(ByteSpan{e.ptr, e.len}, e.val.target_path, e.val.orig_name)) return false;
            }
        }
        return true;
    }
};

struct SeamScopeState {
    StrStrMap mods;
    SymAliasMap syms;
    StrStrMap ext_mods;
    StrStrMap ext_syms;
    StrSet shadowed;

    bool copy_from(const SeamScopeState& o) noexcept {
        return mods.copy_from(o.mods) && syms.copy_from(o.syms) &&
               ext_mods.copy_from(o.ext_mods) && ext_syms.copy_from(o.ext_syms) &&
               shadowed.copy_from(o.shadowed);
    }
};

struct SeamCtx {
    Buf<ByteSpan> sorted_paths;
    StrSet known_paths;
    StrSet stdlib_mods;
    // Key: path + '\0' + short_name -> event_idx
    Buf<uint8_t> key_arena;
    SpanMap<uint32_t> by_path_name; // val = ev_idx + 1 (0 absent)
    const PrismSeamEventIn* events = nullptr;
    Buf<uint8_t> str_arena; // owns synthesized dot-joined strings, resolved prefixes, etc.
    // Note: keep all arena buffers stable by storing offsets OR pre-sizing?
    // Better: allocate small chunks in a linked slab pool so pointers NEVER invalidate!
    struct Slab {
        Slab* next;
        size_t cap;
        size_t used;
        uint8_t data[1];
    };
    Slab* slabs = nullptr;

    ~SeamCtx() noexcept {
        Slab* s = slabs;
        while (s) {
            Slab* nx = s->next;
            prism::rt::free_bytes(s);
            s = nx;
        }
    }

    ByteSpan intern_copy(const uint8_t* p, size_t n) noexcept {
        if (n == 0) return ByteSpan{reinterpret_cast<const uint8_t*>(""), 0};
        if (!slabs || slabs->cap - slabs->used < n) {
            size_t cap = n > 65536u ? n : 65536u;
            if (cap > size_t(-1) - sizeof(Slab)) return ByteSpan{nullptr, 0};
            Slab* ns = static_cast<Slab*>(prism::rt::alloc_bytes(sizeof(Slab) + cap));
            if (!ns) return ByteSpan{nullptr, 0};
            ns->next = slabs;
            ns->cap = cap;
            ns->used = 0;
            slabs = ns;
        }
        uint8_t* dst = slabs->data + slabs->used;
        prism::rt::mem_copy(dst, p, n);
        slabs->used += n;
        return ByteSpan{dst, n};
    }

    ByteSpan intern_buf(const Buf<uint8_t>& b) noexcept {
        return intern_copy(b.data, b.len);
    }

    ByteSpan norm_seam_path(ByteSpan p) noexcept {
        if (p.len == 0) return ByteSpan{reinterpret_cast<const uint8_t*>(""), 0};
        Buf<uint8_t> b;
        if (!b.reserve(p.len)) return ByteSpan{nullptr, 0};
        for (size_t i = 0; i < p.len; ++i) {
            b.data[i] = (p.ptr[i] == '\\') ? '/' : p.ptr[i];
        }
        b.len = p.len;
        size_t off = 0;
        while (b.len - off >= 2u && b.data[off] == '.' && b.data[off + 1u] == '/') {
            off += 2u;
        }
        size_t rem = b.len - off;
        if (rem >= 2u && b.data[off + 1u] == ':' && prism::ds::is_ascii_alpha(b.data[off])) {
            b.data[off] = prism::ds::ascii_lower(b.data[off]);
        }
        return intern_copy(b.data + off, rem);
    }

    uint32_t lookup_path_name(ByteSpan path, ByteSpan name, bool* out_oom = nullptr) const noexcept {
        Buf<uint8_t> k;
        if (!str_append_span(k, path) || !k.push(0) || !str_append_span(k, name)) {
            if (out_oom) *out_oom = true;
            return PRISM_NONE_U32;
        }
        const uint32_t* v = by_path_name.find(k.data, k.len);
        return (v && *v > 0) ? (*v - 1u) : PRISM_NONE_U32;
    }

    bool bind_path_name(ByteSpan path, ByteSpan name, uint32_t ev_idx) noexcept {
        Buf<uint8_t> k;
        if (!str_append_span(k, path) || !k.push(0) || !str_append_span(k, name)) return false;
        ByteSpan ik = intern_buf(k);
        if (!ik.ptr) return false;
        uint32_t* v = by_path_name.upsert(ik.ptr, ik.len);
        if (!v) return false;
        *v = ev_idx + 1u;
        return true;
    }

    ByteSpan resolve_rel_module(ByteSpan caller_path, ByteSpan mod, uint32_t level) noexcept {
        if (level == 0) {
            Buf<uint8_t> b;
            for (size_t i = 0; i < mod.len; ++i) {
                if (!b.push(mod.ptr[i] == '.' ? '/' : mod.ptr[i])) return ByteSpan{nullptr, 0};
            }
            return intern_buf(b);
        }
        // Normalize backslashes -> '/' and split parent directory like PurePosixPath.parent
        // (POSIX preserves exactly two leading slashes: "//foo" stays "//foo", "///foo" becomes "/foo").
        Buf<uint8_t> norm;
        for (size_t i = 0; i < caller_path.len; ++i) {
            if (!norm.push(caller_path.ptr[i] == '\\' ? '/' : caller_path.ptr[i])) return ByteSpan{nullptr, 0};
        }
        size_t lead_slashes = 0;
        if (norm.len >= 2u && norm.data[0] == '/' && norm.data[1] == '/' &&
            (norm.len == 2u || norm.data[2] != '/')) {
            lead_slashes = 2u;
        } else if (norm.len >= 1u && norm.data[0] == '/') {
            lead_slashes = 1u;
        }
        Buf<ByteSpan> parts;
        size_t pos = 0;
        while (pos < norm.len) {
            while (pos < norm.len && norm.data[pos] == '/') ++pos;
            size_t st = pos;
            while (pos < norm.len && norm.data[pos] != '/') ++pos;
            if (pos > st) {
                ByteSpan seg{norm.data + st, pos - st};
                if (!span_eq_cstr(seg, ".")) {
                    if (!parts.push(seg)) return ByteSpan{nullptr, 0};
                }
            }
        }
        // Drop filename to get parent
        if (parts.len > 0) --parts.len;
        // Pop level - 1 times
        uint32_t up = level > 1u ? level - 1u : 0u;
        while (up > 0 && parts.len > 0) {
            --parts.len;
            --up;
        }
        // Append mod segments
        size_t mpos = 0;
        while (mpos < mod.len) {
            size_t st = mpos;
            while (mpos < mod.len && mod.ptr[mpos] != '.') ++mpos;
            if (mpos > st) {
                if (!parts.push(ByteSpan{mod.ptr + st, mpos - st})) return ByteSpan{nullptr, 0};
            }
            if (mpos < mod.len) ++mpos;
        }
        if (parts.len == 0) {
            if (lead_slashes == 2u) return prism::ds::cspan("//");
            if (lead_slashes == 1u) return prism::ds::cspan("/");
            return ByteSpan{reinterpret_cast<const uint8_t*>(""), 0};
        }
        Buf<uint8_t> out;
        for (size_t s = 0; s < lead_slashes; ++s) {
            if (!out.push('/')) return ByteSpan{nullptr, 0};
        }
        for (size_t i = 0; i < parts.len; ++i) {
            if (i > 0 && !out.push('/')) return ByteSpan{nullptr, 0};
            if (!str_append_span(out, parts.data[i])) return ByteSpan{nullptr, 0};
        }
        return intern_buf(out);
    }

    ByteSpan match_corpus_path(ByteSpan rel_prefix, bool is_rel, ByteSpan top_root, bool* out_oom = nullptr) const noexcept {
        if (rel_prefix.len == 0) return ByteSpan{nullptr, 0};
        Buf<uint8_t> c_init, c_initw, c_py, c_pyw;
        if (!str_append_span(c_init, rel_prefix) || !str_append_cstr(c_init, "/__init__.py") ||
            !str_append_span(c_initw, rel_prefix) || !str_append_cstr(c_initw, "/__init__.pyw") ||
            !str_append_span(c_py, rel_prefix) || !str_append_cstr(c_py, ".py") ||
            !str_append_span(c_pyw, rel_prefix) || !str_append_cstr(c_pyw, ".pyw")) {
            if (out_oom) *out_oom = true;
            return ByteSpan{nullptr, 0};
        }
        const ByteSpan cands[4] = {
            ByteSpan{c_init.data, c_init.len},
            ByteSpan{c_initw.data, c_initw.len},
            ByteSpan{c_py.data, c_py.len},
            ByteSpan{c_pyw.data, c_pyw.len},
        };
        for (size_t ci = 0; ci < 4u; ++ci) {
            if (known_paths.contains(cands[ci])) {
                for (size_t i = 0; i < sorted_paths.len; ++i) {
                    if (sorted_paths.data[i] == cands[ci]) return sorted_paths.data[i];
                }
            }
        }
        if (!is_rel && top_root.len > 0 && stdlib_mods.contains(top_root)) {
            return ByteSpan{nullptr, 0};
        }
        if (rel_prefix.ptr[0] == '/') return ByteSpan{nullptr, 0};
        for (size_t ci = 0; ci < 4u; ++ci) {
            ByteSpan c = cands[ci];
            for (size_t i = 0; i < sorted_paths.len; ++i) {
                ByteSpan kp = sorted_paths.data[i];
                if (kp == c || (kp.len > c.len && kp.ptr[kp.len - c.len - 1u] == '/' &&
                                prism::rt::mem_cmp(kp.ptr + kp.len - c.len, c.ptr, c.len) == 0)) {
                    return kp;
                }
            }
        }
        return ByteSpan{nullptr, 0};
    }

    static ByteSpan first_dot_seg(ByteSpan s) noexcept {
        for (size_t i = 0; i < s.len; ++i) {
            if (s.ptr[i] == '.') return ByteSpan{s.ptr, i};
        }
        return s;
    }

    bool apply_import(const TapeView& tv, uint32_t nd, ByteSpan caller_path, SeamScopeState& st, bool clear_shadow) noexcept {
        uint8_t k = tv.kind(nd);
        if (k == PRISM_AST_IMPORT) {
            bool ok = true;
            tv.each_role(nd, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                if (!ok) return;
                ByteSpan aname = tv.name(al);
                ByteSpan aas = tv.aux(al);
                ByteSpan top_root = first_dot_seg(aname);
                ByteSpan local_key = aas.len > 0 ? aas : aname;
                ByteSpan bound_root = aas.len > 0 ? aas : top_root;
                if (clear_shadow) {
                    st.shadowed.erase(bound_root);
                    st.shadowed.erase(local_key);
                }
                Buf<uint8_t> slash;
                for (size_t i = 0; i < aname.len; ++i) {
                    if (!slash.push(aname.ptr[i] == '.' ? '/' : aname.ptr[i])) { ok = false; return; }
                }
                bool m_oom = false;
                ByteSpan matched = match_corpus_path(ByteSpan{slash.data, slash.len}, false, top_root, &m_oom);
                if (m_oom) { ok = false; return; }
                st.mods.erase(local_key);
                st.syms.erase(local_key);
                st.ext_mods.erase(local_key);
                st.ext_syms.erase(local_key);
                if (matched.ptr) ok = ok && st.mods.set(local_key, matched);
                else ok = ok && st.ext_mods.set(local_key, aname);
            });
            return ok;
        } else if (k == PRISM_AST_IMPORT_FROM) {
            uint32_t lvl = tv.extra(nd);
            bool is_rel = lvl > 0;
            ByteSpan mod = tv.name(nd);
            ByteSpan top_root = is_rel ? ByteSpan{nullptr, 0} : first_dot_seg(mod);
            ByteSpan prefix = resolve_rel_module(caller_path, mod, lvl);
            if (!prefix.ptr) return false;
            bool m_oom = false;
            ByteSpan mod_path = match_corpus_path(prefix, is_rel, top_root, &m_oom);
            if (m_oom) return false;
            Buf<uint8_t> ext_base_b;
            if (mod.len > 0) {
                if (!str_append_span(ext_base_b, mod)) return false;
            } else {
                for (uint32_t d = 0; d < lvl; ++d) {
                    if (!ext_base_b.push('.')) return false;
                }
            }
            ByteSpan ext_base{ext_base_b.data, ext_base_b.len};
            bool ok = true;
            tv.each_role(nd, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                if (!ok) return;
                ByteSpan aname = tv.name(al);
                if (span_eq_cstr(aname, "*")) return;
                ByteSpan aas = tv.aux(al);
                ByteSpan local_name = aas.len > 0 ? aas : aname;
                if (clear_shadow) st.shadowed.erase(local_name);
                st.mods.erase(local_name);
                st.syms.erase(local_name);
                st.ext_mods.erase(local_name);
                st.ext_syms.erase(local_name);
                Buf<uint8_t> sub_p;
                if (prefix.len > 0) {
                    if (!str_append_span(sub_p, prefix) || !sub_p.push('/')) { ok = false; return; }
                }
                if (!str_append_span(sub_p, aname)) { ok = false; return; }
                ByteSpan sub_root = top_root.len > 0 ? top_root : aname;
                bool sm_oom = false;
                ByteSpan sub_mod = match_corpus_path(ByteSpan{sub_p.data, sub_p.len}, is_rel, sub_root, &sm_oom);
                if (sm_oom) { ok = false; return; }
                if (sub_mod.ptr) ok = ok && st.mods.set(local_name, sub_mod);
                if (mod_path.ptr) ok = ok && st.syms.set(local_name, mod_path, aname);
                if (!sub_mod.ptr && !mod_path.ptr) {
                    Buf<uint8_t> ext_t;
                    if (!str_append_span(ext_t, ext_base)) { ok = false; return; }
                    if (ext_base.len > 0 && ext_base.ptr[ext_base.len - 1u] != '.') {
                        if (!ext_t.push('.')) { ok = false; return; }
                    }
                    if (!str_append_span(ext_t, aname)) { ok = false; return; }
                    ByteSpan iext = intern_buf(ext_t);
                    ok = ok && iext.ptr && st.ext_syms.set(local_name, iext) && st.ext_mods.set(local_name, iext);
                }
            });
            return ok;
        }
        return true;
    }
};

// Note: Trap 3 parity — matches skeleton.py:803 (`isinstance(st, ast.Try)` ONLY, NOT TryStar!)
inline bool collect_py_block_imports(const TapeView& tv, const Buf<uint32_t>& stmts, Buf<uint32_t>& out) noexcept {
    out.clear();
    Buf<uint32_t> stk;
    for (size_t i = stmts.len; i > 0; --i) {
        if (!stk.push(stmts.data[i - 1u])) return false;
    }
    Buf<uint32_t> tmp;
    auto push_rev = [&](uint32_t node, uint8_t role) -> bool {
        if (!tv.role_children(node, role, tmp)) return false;
        for (size_t i = tmp.len; i > 0; --i) {
            if (!stk.push(tmp.data[i - 1u])) return false;
        }
        return true;
    };
    while (stk.len > 0) {
        uint32_t st = stk.data[--stk.len];
        uint8_t k = tv.kind(st);
        if (k == PRISM_AST_IMPORT || k == PRISM_AST_IMPORT_FROM) {
            if (!out.push(st)) return false;
        } else if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
            continue;
        } else if (k == PRISM_AST_IF) {
            if (!push_rev(st, PRISM_ROLE_ORELSE) || !push_rev(st, PRISM_ROLE_BODY)) return false;
        } else if (k == PRISM_AST_TRY) {
            if (!push_rev(st, PRISM_ROLE_FINALBODY) || !push_rev(st, PRISM_ROLE_ORELSE)) return false;
            Buf<uint32_t> hs;
            if (!tv.role_children(st, PRISM_ROLE_HANDLERS, hs)) return false;
            for (size_t i = hs.len; i > 0; --i) {
                if (!push_rev(hs.data[i - 1u], PRISM_ROLE_BODY)) return false;
            }
            if (!push_rev(st, PRISM_ROLE_BODY)) return false;
        } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH || k == PRISM_AST_FOR ||
                   k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_WHILE) {
            // Note: matches skeleton.py:810 (body pushed before orelse -> orelse popped before body!).
            if (!push_rev(st, PRISM_ROLE_BODY) || !push_rev(st, PRISM_ROLE_ORELSE)) return false;
        }
    }
    return true;
}

inline bool extract_store_names_seam(const TapeView& tv, uint32_t target, StrSet& out) noexcept {
    Buf<uint32_t> stk;
    if (target == PRISM_NONE_U32) return true;
    if (!stk.push(target)) return false;
    while (stk.len > 0) {
        uint32_t nd = stk.data[--stk.len];
        uint8_t k = tv.kind(nd);
        if (k == PRISM_AST_NAME) {
            if (!out.insert(tv.name(nd))) return false;
        } else if (k == PRISM_AST_TUPLE || k == PRISM_AST_LIST) {
            bool ok = true;
            tv.each_role(nd, PRISM_ROLE_ELTS, [&](uint32_t e) noexcept { if (ok) ok = stk.push(e); });
            if (!ok) return false;
        } else if (k == PRISM_AST_STARRED) {
            uint32_t v = tv.first_role(nd, PRISM_ROLE_VALUE);
            if (v != PRISM_NONE_U32 && !stk.push(v)) return false;
        }
    }
    return true;
}

inline bool shadow_names_seam(SeamScopeState& st, const StrSet& names) noexcept {
    bool ok = true;
    names.for_each([&](ByteSpan nm) noexcept {
        if (!ok) return;
        ok = ok && st.shadowed.insert(nm);
        st.mods.erase(nm);
        st.syms.erase(nm);
        st.ext_mods.erase(nm);
        st.ext_syms.erase(nm);
    });
    return ok;
}

inline bool add_seam_edge(
    uint32_t src_idx, uint32_t dst_idx, ByteSpan reason, U32Set& seen,
    Buf<PrismSeamEdgeOut>& edges, Buf<uint8_t>& pool
) noexcept {
    if (dst_idx == PRISM_NONE_U32 || dst_idx == src_idx || seen.contains(dst_idx)) return true;
    if (!seen.insert(dst_idx)) return false;
    PrismSeamEdgeOut eo{};
    eo.src_ev_idx = src_idx;
    eo.dst_ev_idx = dst_idx;
    if (!str_append_str_pool(pool, reason, &eo.reason_off, &eo.reason_len)) return false;
    return edges.push(eo);
}

inline bool walk_seam_expr(
    const TapeView& tv,
    SeamCtx& ctx,
    ByteSpan caller_path,
    uint32_t src_idx,
    ByteSpan cls_target,
    const SeamScopeState& scope,
    uint32_t root_expr,
    StrSet& root_sh,
    U32Set& seen,
    uint32_t /*depth*/,
    Buf<PrismSeamEdgeOut>& edges,
    Buf<uint8_t>& pool
) noexcept {
    if (root_expr == PRISM_NONE_U32) return true;
    enum WorkKind : uint8_t { WK_VISIT = 0, WK_ADD_NAMED = 1, WK_ADD_COMP_TARGET = 2 };
    struct WorkItem { uint32_t node; uint32_t sh_idx; WorkKind kind; };
    Buf<WorkItem> stack;
    ObjBuf<StrSet> sh_pool;
    auto get_sh = [&](uint32_t idx) noexcept -> StrSet& {
        return (idx == 0u) ? root_sh : sh_pool[idx - 1u];
    };
    auto clone_sh = [&](uint32_t base_idx, uint32_t* out_idx) noexcept -> bool {
        StrSet copy;
        if (!copy.copy_from(get_sh(base_idx))) return false;
        if (!sh_pool.push_move(copy)) return false;
        if (sh_pool.len > 0xFFFFFFFFu) return false;
        *out_idx = static_cast<uint32_t>(sh_pool.len);
        return true;
    };
    if (!stack.push(WorkItem{root_expr, 0u, WK_VISIT})) return false;
    Buf<uint32_t> tmp, ks, vs, gens, ifs_buf;
    Buf<ByteSpan> chain;
    Buf<uint8_t> mk, r, full;

    while (stack.len > 0) {
        WorkItem it = stack.data[--stack.len];
        if (it.kind == WK_ADD_NAMED) {
            if (it.node != PRISM_NONE_U32 && tv.kind(it.node) == PRISM_AST_NAME) {
                if (!get_sh(it.sh_idx).insert(tv.name(it.node))) return false;
            }
            continue;
        }
        if (it.kind == WK_ADD_COMP_TARGET) {
            if (!extract_store_names_seam(tv, it.node, get_sh(it.sh_idx))) return false;
            continue;
        }
        uint32_t expr = it.node;
        if (expr == PRISM_NONE_U32) continue;
        uint8_t k = tv.kind(expr);
        if (k == PRISM_AST_LAMBDA) {
            uint32_t nsh_idx = 0;
            if (!clone_sh(it.sh_idx, &nsh_idx)) return false;
            if (!tv.collect_fn_params(expr, get_sh(nsh_idx))) return false;
            uint32_t body = tv.first_role(expr, PRISM_ROLE_BODY);
            if (body != PRISM_NONE_U32 && !stack.push(WorkItem{body, nsh_idx, WK_VISIT})) return false;
            continue;
        }
        if (k == PRISM_AST_LIST_COMP || k == PRISM_AST_SET_COMP ||
            k == PRISM_AST_GENERATOR_EXP || k == PRISM_AST_DICT_COMP) {
            uint32_t csh_idx = 0;
            if (!clone_sh(it.sh_idx, &csh_idx)) return false;
            if (k == PRISM_AST_DICT_COMP) {
                uint32_t kv = tv.first_role(expr, PRISM_ROLE_VALUE);
                uint32_t kk = tv.first_role(expr, PRISM_ROLE_KEY);
                if (kv != PRISM_NONE_U32 && !stack.push(WorkItem{kv, csh_idx, WK_VISIT})) return false;
                if (kk != PRISM_NONE_U32 && !stack.push(WorkItem{kk, csh_idx, WK_VISIT})) return false;
            } else {
                uint32_t elt = tv.first_role(expr, PRISM_ROLE_ELT);
                if (elt != PRISM_NONE_U32 && !stack.push(WorkItem{elt, csh_idx, WK_VISIT})) return false;
            }
            if (!tv.role_children(expr, PRISM_ROLE_GENERATORS, gens)) return false;
            for (size_t gi = gens.len; gi > 0; --gi) {
                uint32_t g = gens.data[gi - 1u];
                if (!tv.role_children(g, PRISM_ROLE_IFS, ifs_buf)) return false;
                for (size_t ii = ifs_buf.len; ii > 0; --ii) {
                    if (!stack.push(WorkItem{ifs_buf.data[ii - 1u], csh_idx, WK_VISIT})) return false;
                }
                uint32_t tg = tv.first_role(g, PRISM_ROLE_TARGET);
                if (tg != PRISM_NONE_U32 && !stack.push(WorkItem{tg, csh_idx, WK_ADD_COMP_TARGET})) return false;
                uint32_t iter = tv.first_role(g, PRISM_ROLE_ITER);
                if (iter != PRISM_NONE_U32 && !stack.push(WorkItem{iter, csh_idx, WK_VISIT})) return false;
            }
            continue;
        }
        if (k == PRISM_AST_NAMED_EXPR) {
            uint32_t tgt = tv.first_role(expr, PRISM_ROLE_TARGET);
            if (tgt != PRISM_NONE_U32 && !stack.push(WorkItem{tgt, it.sh_idx, WK_ADD_NAMED})) return false;
            uint32_t val = tv.first_role(expr, PRISM_ROLE_VALUE);
            if (val != PRISM_NONE_U32 && !stack.push(WorkItem{val, it.sh_idx, WK_VISIT})) return false;
            continue;
        }
        if (k == PRISM_AST_CALL) {
            const StrSet& sh = get_sh(it.sh_idx);
            uint32_t fn = tv.first_role(expr, PRISM_ROLE_FUNC);
            if (fn != PRISM_NONE_U32) {
                uint8_t fk = tv.kind(fn);
                if (fk == PRISM_AST_NAME) {
                    ByteSpan fname = tv.name(fn);
                    if (!sh.contains(fname) && !scope.ext_syms.get(fname, nullptr)) {
                        ByteSpan tp, orig;
                        if (scope.syms.get(fname, &tp, &orig)) {
                            bool lk_oom = false;
                            uint32_t tid = ctx.lookup_path_name(tp, orig, &lk_oom);
                            if (lk_oom) return false;
                            if (tid != PRISM_NONE_U32) {
                                r.clear();
                                if (!str_append_cstr(r, "import_call:") || !str_append_span(r, orig)) return false;
                                if (!add_seam_edge(src_idx, tid, ByteSpan{r.data, r.len}, seen, edges, pool)) return false;
                            }
                        } else {
                            bool lk_oom = false;
                            uint32_t tid = ctx.lookup_path_name(caller_path, fname, &lk_oom);
                            if (lk_oom) return false;
                            if (tid != PRISM_NONE_U32) {
                                r.clear();
                                if (!str_append_cstr(r, "local_call:") || !str_append_span(r, fname)) return false;
                                if (!add_seam_edge(src_idx, tid, ByteSpan{r.data, r.len}, seen, edges, pool)) return false;
                            }
                        }
                    }
                } else if (fk == PRISM_AST_ATTRIBUTE) {
                    bool ac_oom = false;
                    if (!tv.attr_chain(fn, chain, &ac_oom)) {
                        if (ac_oom) return false;
                    } else if (chain.len >= 2u) {
                        ByteSpan root_id = chain.data[0];
                        bool root_is_self = span_eq_cstr(root_id, "self") || span_eq_cstr(root_id, "cls");
                        if (!(sh.contains(root_id) && !root_is_self)) {
                            mk.clear();
                            for (size_t i = 0; i + 1u < chain.len; ++i) {
                                if (i > 0 && !mk.push('.')) return false;
                                if (!str_append_span(mk, chain.data[i])) return false;
                            }
                            ByteSpan mod_key{mk.data, mk.len};
                            ByteSpan attr = chain.data[chain.len - 1u];
                            if (!scope.ext_mods.get(mod_key, nullptr)) {
                                ByteSpan tp;
                                if (scope.mods.get(mod_key, &tp)) {
                                    bool lk_oom = false;
                                    uint32_t tid = ctx.lookup_path_name(tp, attr, &lk_oom);
                                    if (lk_oom) return false;
                                    if (tid != PRISM_NONE_U32) {
                                        r.clear();
                                        if (!str_append_cstr(r, "mod_call:") || !str_append_span(r, mod_key) ||
                                            !r.push('.') || !str_append_span(r, attr)) return false;
                                        if (!add_seam_edge(src_idx, tid, ByteSpan{r.data, r.len}, seen, edges, pool)) return false;
                                    }
                                } else if (chain.len == 2u && root_is_self && cls_target.len > 0) {
                                    full.clear();
                                    if (!str_append_span(full, cls_target) || !full.push('.') || !str_append_span(full, attr)) return false;
                                    bool lk_oom = false;
                                    uint32_t tid = ctx.lookup_path_name(caller_path, ByteSpan{full.data, full.len}, &lk_oom);
                                    if (lk_oom) return false;
                                    if (tid != PRISM_NONE_U32) {
                                        r.clear();
                                        if (!str_append_cstr(r, "self_call:") || !str_append_span(r, attr)) return false;
                                        if (!add_seam_edge(src_idx, tid, ByteSpan{r.data, r.len}, seen, edges, pool)) return false;
                                    }
                                }
                            }
                        }
                    }
                }
            }
            tmp.clear();
            if (fn != PRISM_NONE_U32 && !tmp.push(fn)) return false;
            bool ok = true;
            tv.each_role(expr, PRISM_ROLE_ARGS, [&](uint32_t a) noexcept {
                if (ok) ok = tmp.push(a);
            });
            tv.each_role(expr, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept {
                uint32_t kv = tv.first_role(kw, PRISM_ROLE_VALUE);
                if (ok && kv != PRISM_NONE_U32) ok = tmp.push(kv);
            });
            if (!ok) return false;
            for (size_t i = tmp.len; i > 0; --i) {
                if (!stack.push(WorkItem{tmp.data[i - 1u], it.sh_idx, WK_VISIT})) return false;
            }
            continue;
        }
        if (k == PRISM_AST_DICT) {
            if (!tv.role_children(expr, PRISM_ROLE_KEYS, ks) || !tv.role_children(expr, PRISM_ROLE_VALUES, vs)) return false;
            size_t m = ks.len < vs.len ? ks.len : vs.len;
            for (size_t i = m; i > 0; --i) {
                if (!stack.push(WorkItem{vs.data[i - 1u], it.sh_idx, WK_VISIT})) return false;
                if (tv.kind(ks.data[i - 1u]) != PRISM_AST_NONE_SLOT) {
                    if (!stack.push(WorkItem{ks.data[i - 1u], it.sh_idx, WK_VISIT})) return false;
                }
            }
            continue;
        }
        tmp.clear();
        bool ok = true;
        tv.each_child(expr, [&](uint32_t ch, uint8_t) noexcept {
            if (!ok) return;
            uint8_t ck = tv.kind(ch);
            if (ck == PRISM_AST_IDENT_STR || ck == PRISM_AST_NONE_SLOT || ck == PRISM_AST_CMP_OP) return;
            ok = tmp.push(ch);
        });
        if (!ok) return false;
        for (size_t i = tmp.len; i > 0; --i) {
            if (!stack.push(WorkItem{tmp.data[i - 1u], it.sh_idx, WK_VISIT})) return false;
        }
    }
    return true;
}

inline bool walk_seam_stmts(
    const TapeView& tv,
    SeamCtx& ctx,
    ByteSpan caller_path,
    uint32_t src_idx,
    ByteSpan cls_target,
    const Buf<uint32_t>& stmts,
    SeamScopeState& cur,
    U32Set& seen,
    uint32_t depth,
    Buf<PrismSeamEdgeOut>& edges,
    Buf<uint8_t>& pool
) noexcept {
    if (depth > 256u) return false;
    Buf<uint32_t> tmp, tmp2;
    for (size_t i = 0; i < stmts.len; ++i) {
        uint32_t st = stmts.data[i];
        uint8_t k = tv.kind(st);
        if (k == PRISM_AST_IMPORT || k == PRISM_AST_IMPORT_FROM) {
            if (!ctx.apply_import(tv, st, caller_path, cur, true)) return false;
        } else if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
            StrSet nm;
            if (!nm.insert(tv.name(st)) || !shadow_names_seam(cur, nm)) return false;
        } else if (k == PRISM_AST_ASSIGN) {
            if (!walk_seam_expr(tv, ctx, caller_path, src_idx, cls_target, cur, tv.first_role(st, PRISM_ROLE_VALUE),
                                cur.shadowed, seen, depth + 1u, edges, pool)) return false;
            bool ok = true;
            tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t tg) noexcept {
                if (!ok) return;
                StrSet sn;
                ok = ok && extract_store_names_seam(tv, tg, sn) && shadow_names_seam(cur, sn);
            });
            if (!ok) return false;
        } else if (k == PRISM_AST_ANN_ASSIGN || k == PRISM_AST_AUG_ASSIGN) {
            uint32_t v = tv.first_role(st, PRISM_ROLE_VALUE);
            if (v != PRISM_NONE_U32) {
                if (!walk_seam_expr(tv, ctx, caller_path, src_idx, cls_target, cur, v,
                                    cur.shadowed, seen, depth + 1u, edges, pool)) return false;
            }
            StrSet sn;
            if (!extract_store_names_seam(tv, tv.first_role(st, PRISM_ROLE_TARGET), sn) ||
                !shadow_names_seam(cur, sn)) return false;
        } else if (k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR) {
            if (!walk_seam_expr(tv, ctx, caller_path, src_idx, cls_target, cur, tv.first_role(st, PRISM_ROLE_ITER),
                                cur.shadowed, seen, depth + 1u, edges, pool)) return false;
            StrSet sn;
            if (!extract_store_names_seam(tv, tv.first_role(st, PRISM_ROLE_TARGET), sn) ||
                !shadow_names_seam(cur, sn)) return false;
            if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                !walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp, cur, seen, depth + 1u, edges, pool)) return false;
            if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp2) ||
                !walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp2, cur, seen, depth + 1u, edges, pool)) return false;
        } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
            bool ok = true;
            tv.each_role(st, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                if (!ok) return;
                ok = ok && walk_seam_expr(tv, ctx, caller_path, src_idx, cls_target, cur,
                                          tv.first_role(wi, PRISM_ROLE_CONTEXT_EXPR), cur.shadowed, seen, depth + 1u, edges, pool);
                uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                if (ok && ov != PRISM_NONE_U32) {
                    StrSet sn;
                    ok = ok && extract_store_names_seam(tv, ov, sn) && shadow_names_seam(cur, sn);
                }
            });
            if (!ok || !tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                !walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp, cur, seen, depth + 1u, edges, pool)) return false;
        } else if (k == PRISM_AST_IF) {
            if (!walk_seam_expr(tv, ctx, caller_path, src_idx, cls_target, cur, tv.first_role(st, PRISM_ROLE_TEST),
                                cur.shadowed, seen, depth + 1u, edges, pool)) return false;
            if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) || !tv.role_children(st, PRISM_ROLE_ORELSE, tmp2)) return false;
            if (tmp2.len == 0) {
                if (!walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp, cur, seen, depth + 1u, edges, pool)) return false;
            } else {
                SeamScopeState b, e;
                if (!b.copy_from(cur) || !e.copy_from(cur)) return false;
                if (!walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp, b, seen, depth + 1u, edges, pool)) return false;
                if (!walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp2, e, seen, depth + 1u, edges, pool)) return false;
                if (!cur.mods.copy_from(e.mods) || !cur.mods.update_from(b.mods)) return false;
                if (!cur.syms.copy_from(e.syms) || !cur.syms.update_from(b.syms)) return false;
                if (!cur.ext_mods.copy_from(e.ext_mods) || !cur.ext_mods.update_from(b.ext_mods)) return false;
                if (!cur.ext_syms.copy_from(e.ext_syms) || !cur.ext_syms.update_from(b.ext_syms)) return false;
                StrSet merged_sh;
                bool merge_ok = true;
                b.shadowed.for_each([&](ByteSpan s) noexcept {
                    if (merge_ok && e.shadowed.contains(s) && !merged_sh.insert(s)) merge_ok = false;
                });
                if (!merge_ok) return false;
                cur.shadowed = static_cast<StrSet&&>(merged_sh);
            }
        } else if (k == PRISM_AST_WHILE) {
            if (!walk_seam_expr(tv, ctx, caller_path, src_idx, cls_target, cur, tv.first_role(st, PRISM_ROLE_TEST),
                                cur.shadowed, seen, depth + 1u, edges, pool)) return false;
            if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                !walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp, cur, seen, depth + 1u, edges, pool)) return false;
            if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp2) ||
                !walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp2, cur, seen, depth + 1u, edges, pool)) return false;
        } else if (k == PRISM_AST_TRY) {
            // Note: Trap 3 parity — matches skeleton.py:1109 (ast.Try ONLY, NOT TryStar!)
            SeamScopeState b;
            if (!b.copy_from(cur)) return false;
            if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                !walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp, b, seen, depth + 1u, edges, pool)) return false;
            if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp2) ||
                !walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp2, b, seen, depth + 1u, edges, pool)) return false;
            StrSet merged_sh;
            if (!merged_sh.copy_from(b.shadowed)) return false;
            Buf<uint32_t> handlers;
            if (!tv.role_children(st, PRISM_ROLE_HANDLERS, handlers)) return false;
            for (size_t hi = 0; hi < handlers.len; ++hi) {
                uint32_t h = handlers.data[hi];
                SeamScopeState hs;
                if (!hs.copy_from(cur)) return false;
                ByteSpan hn = tv.name(h);
                if (hn.len > 0 && !hs.shadowed.insert(hn)) return false;
                if (!tv.role_children(h, PRISM_ROLE_BODY, tmp) ||
                    !walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp, hs, seen, depth + 1u, edges, pool)) return false;
                // Python: b_mods = {**h_mods, **b_mods} (existing b entries win over h entries)
                StrStrMap nm, nem, nes;
                SymAliasMap ns;
                if (!nm.copy_from(hs.mods) || !nm.update_from(b.mods)) return false;
                if (!ns.copy_from(hs.syms) || !ns.update_from(b.syms)) return false;
                if (!nem.copy_from(hs.ext_mods) || !nem.update_from(b.ext_mods)) return false;
                if (!nes.copy_from(hs.ext_syms) || !nes.update_from(b.ext_syms)) return false;
                b.mods.swap_with(nm);
                b.syms.swap_with(ns);
                b.ext_mods.swap_with(nem);
                b.ext_syms.swap_with(nes);
                StrSet inter;
                bool inter_ok = true;
                merged_sh.for_each([&](ByteSpan s) noexcept {
                    if (inter_ok && hs.shadowed.contains(s) && !inter.insert(s)) inter_ok = false;
                });
                if (!inter_ok) return false;
                merged_sh = static_cast<StrSet&&>(inter);
            }
            if (!cur.mods.copy_from(b.mods) || !cur.syms.copy_from(b.syms) ||
                !cur.ext_mods.copy_from(b.ext_mods) || !cur.ext_syms.copy_from(b.ext_syms) ||
                !cur.shadowed.copy_from(merged_sh)) return false;
            if (!tv.role_children(st, PRISM_ROLE_FINALBODY, tmp) ||
                !walk_seam_stmts(tv, ctx, caller_path, src_idx, cls_target, tmp, cur, seen, depth + 1u, edges, pool)) return false;
        } else {
            bool ok = true;
            tv.each_child(st, [&](uint32_t ch, uint8_t) noexcept {
                if (!ok) return;
                uint8_t ck = tv.kind(ch);
                if (ck == PRISM_AST_IDENT_STR || ck == PRISM_AST_NONE_SLOT || ck == PRISM_AST_CMP_OP) return;
                ok = walk_seam_expr(tv, ctx, caller_path, src_idx, cls_target, cur, ch, cur.shadowed, seen, depth + 1u, edges, pool);
            });
            if (!ok) return false;
        }
    }
    return true;
}

inline PrismStatus extract_ast_seam_edges_tape(
    const PrismAstTape* tapes,
    size_t file_count,
    const PrismSeamEventIn* events,
    size_t event_count,
    const PrismBytes* stdlib_mod_names,
    size_t stdlib_count,
    PrismSeamEdgeBatchOut* out
) noexcept {
    if (!out || out->struct_size < sizeof(PrismSeamEdgeBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr;
    out->count = 0;
    out->str_buf = nullptr;
    out->str_len = 0;
    if (file_count == 0 || event_count == 0) return PRISM_OK;
    if (file_count > 0xFFFFFFFFu || event_count > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
    if (!tapes || !events) return PRISM_ERR_INVALID_ARG;
    if (stdlib_count > 0 && !stdlib_mod_names) return PRISM_ERR_INVALID_ARG;

    SeamCtx ctx;
    ctx.events = events;
    for (size_t i = 0; i < stdlib_count; ++i) {
        if (stdlib_mod_names[i].len > 0 && !stdlib_mod_names[i].ptr) return PRISM_ERR_INVALID_ARG;
        if (!ctx.stdlib_mods.insert(ByteSpan{stdlib_mod_names[i].ptr, stdlib_mod_names[i].len})) return PRISM_ERR_NOMEM;
    }
    Buf<ByteSpan> norm_paths;
    if (!norm_paths.reserve(file_count)) return PRISM_ERR_NOMEM;
    for (size_t fi = 0; fi < file_count; ++fi) {
        if (tapes[fi].struct_size < sizeof(PrismAstTape)) return PRISM_ERR_ABI_MISMATCH;
        ByteSpan p{tapes[fi].path.ptr, tapes[fi].path.len};
        if (p.len > 0 && !p.ptr) return PRISM_ERR_INVALID_ARG;
        ByteSpan np = ctx.norm_seam_path(p);
        if (!np.ptr) return PRISM_ERR_NOMEM;
        norm_paths.push(np);
        if ((tapes[fi].flags & PRISM_TAPE_F_NOT_IN_CORPUS) != 0u) continue;
        if (!ctx.known_paths.contains(np)) {
            if (!ctx.known_paths.insert(np) || !ctx.sorted_paths.push(np)) return PRISM_ERR_NOMEM;
        }
    }
    prism::ds::sort_span(ctx.sorted_paths.span(), [](ByteSpan a, ByteSpan b) noexcept {
        return prism::ds::cmp_bytes(a, b) < 0;
    });

    // Sort event indices by (path, start_line, event_id) to bind last callable definition identically.
    Buf<uint32_t> ev_order;
    if (!ev_order.reserve(event_count)) return PRISM_ERR_NOMEM;
    for (size_t i = 0; i < event_count; ++i) {
        if (events[i].file_index >= file_count) return PRISM_ERR_INVALID_ARG;
        if (events[i].event_id.len > 0 && !events[i].event_id.ptr) return PRISM_ERR_INVALID_ARG;
        if (events[i].short_name.len > 0 && !events[i].short_name.ptr) return PRISM_ERR_INVALID_ARG;
        ev_order.push(static_cast<uint32_t>(i));
    }
    prism::ds::sort_span(ev_order.span(), [&](uint32_t a, uint32_t b) noexcept {
        ByteSpan pa{tapes[events[a].file_index].path.ptr, tapes[events[a].file_index].path.len};
        ByteSpan pb{tapes[events[b].file_index].path.ptr, tapes[events[b].file_index].path.len};
        int cp = prism::ds::cmp_bytes(pa, pb);
        if (cp != 0) return cp < 0;
        if (events[a].start_line != events[b].start_line) return events[a].start_line < events[b].start_line;
        return prism::ds::cmp_bytes(
            ByteSpan{events[a].event_id.ptr, events[a].event_id.len},
            ByteSpan{events[b].event_id.ptr, events[b].event_id.len}) < 0;
    });

    for (size_t k = 0; k < ev_order.len; ++k) {
        uint32_t ei = ev_order.data[k];
        if (events[ei].is_callable) {
            ByteSpan ep = norm_paths.data[events[ei].file_index];
            if (!ctx.bind_path_name(ep, ByteSpan{events[ei].short_name.ptr, events[ei].short_name.len}, ei)) {
                return PRISM_ERR_NOMEM;
            }
        }
    }

    Buf<PrismSeamEdgeOut> edges;
    Buf<uint8_t> pool;

    // Group sorted event indices by file_index in O(file_count + event_count) CSR buckets.
    Buf<uint32_t> file_ev_offs, file_ev_cur, file_ev_idx;
    if (!file_ev_offs.resize_zero(file_count + 1u) || !file_ev_cur.resize_zero(file_count) ||
        !file_ev_idx.resize_zero(ev_order.len)) {
        return PRISM_ERR_NOMEM;
    }
    for (size_t k = 0; k < ev_order.len; ++k) {
        file_ev_offs.data[events[ev_order.data[k]].file_index + 1u] += 1u;
    }
    for (size_t fi = 0; fi < file_count; ++fi) {
        file_ev_offs.data[fi + 1u] += file_ev_offs.data[fi];
        file_ev_cur.data[fi] = file_ev_offs.data[fi];
    }
    for (size_t k = 0; k < ev_order.len; ++k) {
        uint32_t ei = ev_order.data[k];
        uint32_t fi = events[ei].file_index;
        file_ev_idx.data[file_ev_cur.data[fi]++] = ei;
    }

    Buf<uint32_t> file_order;
    if (!file_order.reserve(file_count)) return PRISM_ERR_NOMEM;
    for (size_t fi = 0; fi < file_count; ++fi) file_order.push(static_cast<uint32_t>(fi));
    prism::ds::sort_span(file_order.span(), [&](uint32_t a, uint32_t b) noexcept {
        int cn = prism::ds::cmp_bytes(norm_paths.data[a], norm_paths.data[b]);
        if (cn != 0) return cn < 0;
        return prism::ds::cmp_bytes(
            ByteSpan{tapes[a].path.ptr, tapes[a].path.len},
            ByteSpan{tapes[b].path.ptr, tapes[b].path.len}) < 0;
    });

    for (size_t fo = 0; fo < file_order.len; ++fo) {
        uint32_t fi = file_order.data[fo];
        if (tapes[fi].struct_size < sizeof(PrismAstTape)) return PRISM_ERR_ABI_MISMATCH;
        if (tapes[fi].node_count == 0) continue;
        TapeView tv;
        bool tv_oom = false;
        if (!tv.init(&tapes[fi], &tv_oom)) return tv_oom ? PRISM_ERR_NOMEM : PRISM_ERR_INVALID_ARG;
        ByteSpan path = norm_paths.data[fi];

        Buf<uint32_t> top_body, top_imps;
        if (!tv.role_children(tv.t->root_node, PRISM_ROLE_BODY, top_body)) return PRISM_ERR_NOMEM;
        if (!collect_py_block_imports(tv, top_body, top_imps)) return PRISM_ERR_NOMEM;
        SeamScopeState top_scope;
        for (size_t i = 0; i < top_imps.len; ++i) {
            if (!ctx.apply_import(tv, top_imps.data[i], path, top_scope, false)) return PRISM_ERR_NOMEM;
        }

        // Index all ClassDef / FunctionDef / AsyncFunctionDef matching skeleton.py:935-947 (LIFO stack!).
        struct AstDefRec { uint32_t lineno; ByteSpan qname; ByteSpan owner_cls; uint32_t node; };
        Buf<AstDefRec> ast_defs;
        struct StkItem { ByteSpan prefix; uint32_t node; };
        Buf<StkItem> stk;
        if (!stk.push(StkItem{ByteSpan{nullptr, 0}, tv.t->root_node})) return PRISM_ERR_NOMEM;
        Buf<uint8_t> vis;
        if (!vis.resize_zero(tv.t->node_count)) return PRISM_ERR_NOMEM;
        vis.data[tv.t->root_node] = 1u;
        while (stk.len > 0) {
            StkItem it = stk.data[--stk.len];
            bool ok = true;
            tv.each_child(it.node, [&](uint32_t ch, uint8_t) noexcept {
                if (!ok || vis.data[ch]) return;
                uint8_t ck = tv.kind(ch);
                if (ck == PRISM_AST_IDENT_STR || ck == PRISM_AST_NONE_SLOT || ck == PRISM_AST_CMP_OP) return;
                if (ck == PRISM_AST_CLASS_DEF || ck == PRISM_AST_FUNCTION_DEF || ck == PRISM_AST_ASYNC_FUNCTION_DEF) {
                    vis.data[ch] = 1u;
                    Buf<uint8_t> q;
                    if (it.prefix.len > 0) {
                        ok = ok && str_append_span(q, it.prefix) && q.push('.');
                    }
                    ok = ok && str_append_span(q, tv.name(ch));
                    ByteSpan iq = ctx.intern_buf(q);
                    if (!iq.ptr) { ok = false; return; }
                    ok = ok && ast_defs.push(AstDefRec{tv.line(ch), iq, it.prefix, ch});
                    ok = ok && stk.push(StkItem{iq, ch});
                } else {
                    vis.data[ch] = 1u;
                    ok = ok && stk.push(StkItem{it.prefix, ch});
                }
            });
            if (!ok) return PRISM_ERR_NOMEM;
        }

        auto leaf_of = [](ByteSpan s) -> ByteSpan {
            for (size_t i = s.len; i > 0; --i) {
                if (s.ptr[i - 1u] == '.') return ByteSpan{s.ptr + i, s.len - i};
            }
            return s;
        };

        uint32_t ev_beg = file_ev_offs.data[fi];
        uint32_t ev_end = file_ev_offs.data[fi + 1u];
        for (uint32_t k = ev_beg; k < ev_end; ++k) {
            uint32_t ei = file_ev_idx.data[k];
            const auto& ev = events[ei];
            if (!ev.is_callable) continue;
            ByteSpan ev_short{ev.short_name.ptr, ev.short_name.len};
            ByteSpan ev_leaf = leaf_of(ev_short);

            const AstDefRec* matched = nullptr;
            for (size_t di = 0; di < ast_defs.len; ++di) {
                const auto& d = ast_defs.data[di];
                if (ev.start_line <= d.lineno && d.lineno <= ev.end_line &&
                    (d.qname == ev_short || leaf_of(d.qname) == ev_leaf)) {
                    bool node_is_cls = (tv.kind(d.node) == PRISM_AST_CLASS_DEF);
                    if ((ev.is_class != 0) == node_is_cls) {
                        matched = &d;
                        break;
                    }
                }
            }
            if (!matched) continue;
            U32Set seen;
            if (tv.kind(matched->node) == PRISM_AST_CLASS_DEF) {
                // 1) Base classes in module scope
                bool ok = true;
                tv.each_role(matched->node, PRISM_ROLE_BASES, [&](uint32_t base) noexcept {
                    if (!ok) return;
                    Buf<ByteSpan> chain;
                    bool ac_oom = false;
                    if (!tv.attr_chain(base, chain, &ac_oom)) { if (ac_oom) ok = false; return; }
                    if (chain.len == 0) return;
                    if (chain.len == 1u) {
                        ByteSpan bn = chain.data[0];
                        if (top_scope.ext_syms.get(bn, nullptr)) return;
                        ByteSpan tp, orig;
                        if (top_scope.syms.get(bn, &tp, &orig)) {
                            bool lk_oom = false;
                            uint32_t tid = ctx.lookup_path_name(tp, orig, &lk_oom);
                            if (lk_oom) { ok = false; return; }
                            if (tid != PRISM_NONE_U32) {
                                Buf<uint8_t> r;
                                ok = ok && str_append_cstr(r, "base_class:") && str_append_span(r, orig) &&
                                     add_seam_edge(ei, tid, ByteSpan{r.data, r.len}, seen, edges, pool);
                            }
                        } else {
                            bool lk_oom = false;
                            uint32_t tid = ctx.lookup_path_name(path, bn, &lk_oom);
                            if (lk_oom) { ok = false; return; }
                            if (tid != PRISM_NONE_U32) {
                                Buf<uint8_t> r;
                                ok = ok && str_append_cstr(r, "base_class:") && str_append_span(r, bn) &&
                                     add_seam_edge(ei, tid, ByteSpan{r.data, r.len}, seen, edges, pool);
                            }
                        }
                    } else {
                        Buf<uint8_t> mk;
                        for (size_t i = 0; i + 1u < chain.len; ++i) {
                            if (i > 0 && !mk.push('.')) { ok = false; return; }
                            if (!str_append_span(mk, chain.data[i])) { ok = false; return; }
                        }
                        ByteSpan bmod_key{mk.data, mk.len};
                        ByteSpan battr = chain.data[chain.len - 1u];
                        ByteSpan tp;
                        if (top_scope.mods.get(bmod_key, &tp)) {
                            bool lk_oom = false;
                            uint32_t tid = ctx.lookup_path_name(tp, battr, &lk_oom);
                            if (lk_oom) { ok = false; return; }
                            if (tid != PRISM_NONE_U32) {
                                Buf<uint8_t> r;
                                ok = ok && str_append_cstr(r, "base_class:") && str_append_span(r, bmod_key) &&
                                     r.push('.') && str_append_span(r, battr) &&
                                     add_seam_edge(ei, tid, ByteSpan{r.data, r.len}, seen, edges, pool);
                            }
                        }
                    }
                });
                if (!ok) return PRISM_ERR_NOMEM;
                // 2) Class non-method statements, then each direct method in isolated scope
                Buf<uint32_t> cbody, non_m;
                if (!tv.role_children(matched->node, PRISM_ROLE_BODY, cbody)) return PRISM_ERR_NOMEM;
                for (size_t ci = 0; ci < cbody.len; ++ci) {
                    uint8_t ck = tv.kind(cbody.data[ci]);
                    if (ck != PRISM_AST_FUNCTION_DEF && ck != PRISM_AST_ASYNC_FUNCTION_DEF) {
                        if (!non_m.push(cbody.data[ci])) return PRISM_ERR_NOMEM;
                    }
                }
                SeamScopeState cls_scope;
                if (!cls_scope.copy_from(top_scope)) return PRISM_ERR_NOMEM;
                if (!walk_seam_stmts(tv, ctx, path, ei, ev_short, non_m, cls_scope, seen, 0u, edges, pool)) {
                    return PRISM_ERR_NOMEM;
                }
                for (size_t ci = 0; ci < cbody.len; ++ci) {
                    uint32_t mn = cbody.data[ci];
                    uint8_t mk = tv.kind(mn);
                    if (mk == PRISM_AST_FUNCTION_DEF || mk == PRISM_AST_ASYNC_FUNCTION_DEF) {
                        SeamScopeState m_scope;
                        if (!m_scope.copy_from(top_scope) || !tv.collect_fn_params(mn, m_scope.shadowed)) return PRISM_ERR_NOMEM;
                        Buf<uint32_t> mb;
                        if (!tv.role_children(mn, PRISM_ROLE_BODY, mb)) return PRISM_ERR_NOMEM;
                        if (!walk_seam_stmts(tv, ctx, path, ei, ev_short, mb, m_scope, seen, 0u, edges, pool)) {
                            return PRISM_ERR_NOMEM;
                        }
                    }
                }
            } else {
                SeamScopeState fn_scope;
                if (!fn_scope.copy_from(top_scope) || !tv.collect_fn_params(matched->node, fn_scope.shadowed)) return PRISM_ERR_NOMEM;
                Buf<uint32_t> fb;
                if (!tv.role_children(matched->node, PRISM_ROLE_BODY, fb)) return PRISM_ERR_NOMEM;
                if (!walk_seam_stmts(tv, ctx, path, ei, matched->owner_cls, fb, fn_scope, seen, 0u, edges, pool)) {
                    return PRISM_ERR_NOMEM;
                }
            }
        }
    }

    if (edges.len > 0) {
        out->items = edges.data;
        out->count = edges.len;
        edges.data = nullptr; edges.len = 0; edges.cap = 0;
    }
    if (pool.len > 0) {
        out->str_buf = pool.data;
        out->str_len = pool.len;
        pool.data = nullptr; pool.len = 0; pool.cap = 0;
    }
    return PRISM_OK;
}

} // namespace prism::ast_skel

#endif // PRISM_NATIVE_KERNELS_AST_SKELETON_HPP
