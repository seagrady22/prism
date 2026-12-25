// Stage 2 Leaf Kernel 1: skeleton_types.py helpers (libc-only C++20, -fno-exceptions -fno-rtti).
#ifndef PRISM_NATIVE_KERNELS_SKELETON_LEAF_HPP
#define PRISM_NATIVE_KERNELS_SKELETON_LEAF_HPP

#include <stddef.h>
#include <stdint.h>
#include "common_ds.hpp"
#include "prism_kernels.h"
#include "wasm_rt.hpp"

namespace prism::skel {

using prism::ds::Buf;
using prism::ds::ByteSpan;
using prism::ds::SpanMap;

inline uint32_t estimate_tokens_len(size_t nbytes) noexcept {
    size_t q = nbytes >> 2u;
    size_t r = nbytes & 3u;
    if (r == 3u || (r == 2u && (q & 1u) != 0u)) ++q;
    if (q <= 1u) return 1u;
    if (q >= static_cast<size_t>(UINT32_MAX)) return UINT32_MAX;
    return static_cast<uint32_t>(q);
}

inline uint32_t estimate_tokens_bytes(ByteSpan src) noexcept {
    return estimate_tokens_len(src.len);
}

// Strict CRLF / LF / CR splitting matching split_source_lines(text, keepends=False).
// If out_starts/out_ends are non-null, writes up to cap spans; always reports exact count.
inline PrismStatus split_lines_lf(
    ByteSpan src,
    size_t* out_starts,
    size_t* out_ends,
    size_t cap,
    size_t* out_count
) noexcept {
    if (!out_count) return PRISM_ERR_INVALID_ARG;
    if (src.len == 0) {
        *out_count = 0;
        return PRISM_OK;
    }
    if (!src.ptr) return PRISM_ERR_INVALID_ARG;

    size_t count = 0;
    size_t line_start = 0;
    size_t i = 0;
    bool ended_with_break = false;
    while (i < src.len) {
        const uint8_t c = src.ptr[i];
        if (c == '\r' || c == '\n') {
            if (out_starts && out_ends && count < cap) {
                out_starts[count] = line_start;
                out_ends[count] = i;
            }
            ++count;
            if (c == '\r' && i + 1 < src.len && src.ptr[i + 1] == '\n') {
                i += 2;
            } else {
                i += 1;
            }
            line_start = i;
            ended_with_break = true;
        } else {
            ++i;
            ended_with_break = false;
        }
    }
    if (!ended_with_break) {
        if (out_starts && out_ends && count < cap) {
            out_starts[count] = line_start;
            out_ends[count] = src.len;
        }
        ++count;
    }
    *out_count = count;
    if (out_starts && out_ends && count > cap) {
        return PRISM_ERR_BUFFER_TOO_SMALL;
    }
    return PRISM_OK;
}

inline bool is_common_stop(ByteSpan w) noexcept {
    if (w.len < 3u || w.len > 6u) return false;
    const uint8_t c0 = w.ptr[0];
    switch (w.len) {
    case 3:
        switch (c0) {
        case 'a': return (w.ptr[1] == 'n' && w.ptr[2] == 'd') || (w.ptr[1] == 'r' && w.ptr[2] == 'e');
        case 'd': return w.ptr[1] == 'e' && w.ptr[2] == 'f';
        case 'f': return w.ptr[1] == 'o' && w.ptr[2] == 'r';
        case 'n': return w.ptr[1] == 'o' && w.ptr[2] == 't';
        case 't': return w.ptr[1] == 'h' && w.ptr[2] == 'e';
        case 'w': return w.ptr[1] == 'a' && w.ptr[2] == 's';
        default: return false;
        }
    case 4:
        switch (c0) {
        case 'e': return (w.ptr[1] == 'l' && ((w.ptr[2] == 's' && w.ptr[3] == 'e') || (w.ptr[2] == 'i' && w.ptr[3] == 'f')));
        case 'f': return w.ptr[1] == 'r' && w.ptr[2] == 'o' && w.ptr[3] == 'm';
        case 'n': return w.ptr[1] == 'o' && w.ptr[2] == 'n' && w.ptr[3] == 'e';
        case 's': return w.ptr[1] == 'e' && w.ptr[2] == 'l' && w.ptr[3] == 'f';
        case 't': return (w.ptr[1] == 'h' && ((w.ptr[2] == 'a' && w.ptr[3] == 't') || (w.ptr[2] == 'i' && w.ptr[3] == 's'))) ||
                         (w.ptr[1] == 'r' && w.ptr[2] == 'u' && w.ptr[3] == 'e');
        case 'w': return w.ptr[1] == 'i' && w.ptr[2] == 't' && w.ptr[3] == 'h';
        default: return false;
        }
    case 5:
        if (c0 == 'c') return prism::rt::mem_cmp(w.ptr, "class", 5) == 0;
        if (c0 == 'f') return prism::rt::mem_cmp(w.ptr, "false", 5) == 0;
        return false;
    case 6:
        if (c0 == 'i') return prism::rt::mem_cmp(w.ptr, "import", 6) == 0;
        if (c0 == 'r') return prism::rt::mem_cmp(w.ptr, "return", 6) == 0;
        return false;
    default:
        return false;
    }
}

inline bool is_task_stop(ByteSpan w) noexcept {
    if (is_common_stop(w)) return true;
    static constexpr const char* kStops[] = {
        "add", "all", "any", "can", "did", "does", "fix", "get", "how", "its", "make", "new",
        "set", "should", "than", "then", "there", "use", "what", "when", "where", "which", "why",
        "will", "would", "into", "onto", "about", "code", "file", "files", "function", "method",
    };
    for (const char* s : kStops) {
        if (w == prism::ds::cspan(s)) return true;
    }
    return false;
}

// Exact port of prism.skeleton_types._stem(word).
// Operates on UTF-8 bytes; suffix matching is ASCII so UTF-8 codepoint lengths are
// only needed if non-ASCII bytes exist!
inline size_t cp_len_of_bytes(const uint8_t* p, size_t n) noexcept {
    return prism::ds::utf8_codepoint_len(p, n);
}

inline bool stem_word_buf(ByteSpan word, uint8_t* out_buf, size_t out_cap, size_t* out_len) noexcept {
    if (!out_len) return false;
    if (word.len > out_cap) return false;
    if (word.len > 0) prism::rt::mem_copy(out_buf, word.ptr, word.len);
    size_t cur_len = word.len;

    struct Rule { const char* suf; size_t slen; const char* rep; size_t rlen; };
    static constexpr Rule kRules[7] = {
        {"ies", 3, "y", 1},
        {"ing", 3, "", 0},
        {"ion", 3, "", 0},
        {"ed", 2, "", 0},
        {"es", 2, "", 0},
        {"e", 1, "", 0},
        {"s", 1, "", 0},
    };

    const bool ascii = prism::ds::is_all_ascii(out_buf, cur_len);
    for (int iter = 0; iter < 3; ++iter) {
        bool changed = false;
        for (const Rule& r : kRules) {
            if (cur_len < r.slen) continue;
            if (prism::rt::mem_cmp(out_buf + cur_len - r.slen, r.suf, r.slen) != 0) continue;
            if (r.slen == 1 && r.suf[0] == 's' && cur_len >= 2 &&
                out_buf[cur_len - 2] == 's' && out_buf[cur_len - 1] == 's') {
                continue;
            }
            const size_t base_len = cur_len - r.slen;
            const size_t stem_cps = ascii ? (base_len + r.rlen) : (cp_len_of_bytes(out_buf, base_len) + r.rlen);
            if (stem_cps >= 3u) {
                if (base_len + r.rlen > out_cap) return false;
                if (r.rlen > 0) prism::rt::mem_copy(out_buf + base_len, r.rep, r.rlen);
                cur_len = base_len + r.rlen;
                changed = true;
                break;
            }
        }
        if (!changed) break;
    }
    *out_len = cur_len;
    return true;
}

struct NoveltyScratch {
    struct HashSlot {
        uint64_t hash;
        uint32_t off;
        uint32_t len;
        uint32_t gen;
    };
    HashSlot* table = nullptr;
    size_t cap = 0;
    uint32_t cur_gen = 0;
    Buf<uint8_t> arena;
    Buf<uint8_t> heap_w;

    ~NoveltyScratch() noexcept {
        if (table) prism::rt::free_bytes(table);
    }

    bool reset_gen() noexcept {
        if (cap == 0) {
            cap = 256u;
            table = static_cast<HashSlot*>(prism::rt::alloc_bytes(cap * sizeof(HashSlot)));
            if (!table) { cap = 0; return false; }
            prism::rt::mem_set(table, 0, cap * sizeof(HashSlot));
            cur_gen = 1u;
        } else {
            ++cur_gen;
            if (cur_gen == 0u) {
                prism::rt::mem_set(table, 0, cap * sizeof(HashSlot));
                cur_gen = 1u;
            }
        }
        arena.clear();
        return true;
    }

    bool grow() noexcept {
        size_t ncap = cap * 2u;
        if (ncap <= cap || ncap > (size_t(-1) / sizeof(HashSlot))) return false;
        HashSlot* nt = static_cast<HashSlot*>(prism::rt::alloc_bytes(ncap * sizeof(HashSlot)));
        if (!nt) return false;
        prism::rt::mem_set(nt, 0, ncap * sizeof(HashSlot));
        size_t nmask = ncap - 1u;
        for (size_t s = 0; s < cap; ++s) {
            if (table[s].gen != cur_gen) continue;
            uint64_t sh = (table[s].off == UINT32_MAX)
                ? ((table[s].hash * 0x9E3779B97F4A7C15ULL) ^ (table[s].hash >> 32u))
                : table[s].hash;
            size_t slot = static_cast<size_t>(sh) & nmask;
            while (nt[slot].gen == cur_gen) slot = (slot + 1u) & nmask;
            nt[slot] = table[s];
        }
        prism::rt::free_bytes(table);
        table = nt;
        cap = ncap;
        return true;
    }
};

struct NovLowerTable {
    uint8_t v[256]{};
};

static constexpr NovLowerTable kNovLowerTbl = []() constexpr {
    NovLowerTable t{};
    for (int c = '0'; c <= '9'; ++c) t.v[c] = static_cast<uint8_t>(c);
    for (int c = 'a'; c <= 'z'; ++c) t.v[c] = static_cast<uint8_t>(c);
    for (int c = 'A'; c <= 'Z'; ++c) t.v[c] = static_cast<uint8_t>(c + 32);
    t.v[static_cast<uint8_t>('_')] = static_cast<uint8_t>('_');
    return t;
}();

inline double novelty_crest_bytes_scratch(ByteSpan src, NoveltyScratch& sc, bool* ok) noexcept {
    *ok = true;
    if (src.len == 0) return 0.0;
    if (!sc.reset_gen()) { *ok = false; return 0.0; }
    size_t mask = sc.cap - 1u;
    size_t total_kept = 0;
    size_t long_kept = 0;
    size_t unique_kept = 0;
    uint8_t stack_w[128];
    const uint8_t* p = src.ptr;
    const size_t slen = src.len;
    size_t i = 0;
    while (i < slen) {
        const uint8_t lc0 = kNovLowerTbl.v[p[i]];
        if (lc0 > static_cast<uint8_t>('9')) {
            stack_w[0] = lc0;
            uint64_t packed = static_cast<uint64_t>(lc0);
            size_t j = i + 1u;
            size_t wlen = 1u;
            while (j < slen && wlen < 8u) {
                const uint8_t lc = kNovLowerTbl.v[p[j]];
                if (!lc) break;
                stack_w[wlen] = lc;
                packed |= static_cast<uint64_t>(lc) << (wlen * 8u);
                ++wlen;
                ++j;
            }
            if (j == slen || kNovLowerTbl.v[p[j]] == 0u) {
                // Fast inline path: wlen <= 8 (packed uniquely encodes characters + length; zero arena copy/memcmp)
                if (wlen >= 3u && (wlen > 6u || !is_common_stop(ByteSpan{stack_w, wlen}))) {
                    total_kept += 1u;
                    if (wlen == 8u) long_kept += 1u;
                    if ((unique_kept + 1u) * 10u >= sc.cap * 7u) {
                        if (!sc.grow()) { *ok = false; return 0.0; }
                        mask = sc.cap - 1u;
                    }
                    const uint64_t sh = (packed * 0x9E3779B97F4A7C15ULL) ^ (packed >> 32u);
                    size_t slot = static_cast<size_t>(sh) & mask;
                    bool found = false;
                    while (sc.table[slot].gen == sc.cur_gen) {
                        if (sc.table[slot].off == UINT32_MAX && sc.table[slot].hash == packed) {
                            found = true;
                            break;
                        }
                        slot = (slot + 1u) & mask;
                    }
                    if (!found) {
                        sc.table[slot] = NoveltyScratch::HashSlot{packed, UINT32_MAX, static_cast<uint32_t>(wlen), sc.cur_gen};
                        unique_kept += 1u;
                    }
                }
            } else {
                // Long word path: wlen >= 9 (never a stop word since max stop len == 6)
                while (j < slen && wlen < sizeof(stack_w)) {
                    const uint8_t lc = kNovLowerTbl.v[p[j]];
                    if (!lc) break;
                    stack_w[wlen++] = lc;
                    ++j;
                }
                uint8_t* wp = stack_w;
                if (j < slen && kNovLowerTbl.v[p[j]] != 0u) {
                    while (j < slen && kNovLowerTbl.v[p[j]] != 0u) ++j;
                    wlen = j - i;
                    if (!sc.heap_w.reserve(wlen)) { *ok = false; return 0.0; }
                    wp = sc.heap_w.data;
                    prism::rt::mem_copy(wp, stack_w, sizeof(stack_w));
                    for (size_t k = sizeof(stack_w); k < wlen; ++k) {
                        wp[k] = kNovLowerTbl.v[p[i + k]];
                    }
                }
                uint64_t h = prism::ds::fnv1a_bytes(wp, wlen);
                total_kept += 1u;
                long_kept += 1u;
                if ((unique_kept + 1u) * 10u >= sc.cap * 7u) {
                    if (!sc.grow()) { *ok = false; return 0.0; }
                    mask = sc.cap - 1u;
                }
                size_t slot = static_cast<size_t>(h) & mask;
                bool found = false;
                while (sc.table[slot].gen == sc.cur_gen) {
                    if (sc.table[slot].off != UINT32_MAX && sc.table[slot].hash == h && sc.table[slot].len == wlen &&
                        prism::rt::mem_cmp(sc.arena.data + sc.table[slot].off, wp, wlen) == 0) {
                        found = true;
                        break;
                    }
                    slot = (slot + 1u) & mask;
                }
                if (!found) {
                    if (wlen > static_cast<size_t>(UINT32_MAX) ||
                        sc.arena.len > static_cast<size_t>(UINT32_MAX) - wlen) {
                        *ok = false; return 0.0;
                    }
                    const uint32_t off = static_cast<uint32_t>(sc.arena.len);
                    if (!sc.arena.reserve(sc.arena.len + wlen)) { *ok = false; return 0.0; }
                    prism::rt::mem_copy(sc.arena.data + off, wp, wlen);
                    sc.arena.len += wlen;
                    sc.table[slot] = NoveltyScratch::HashSlot{h, off, static_cast<uint32_t>(wlen), sc.cur_gen};
                    unique_kept += 1u;
                }
            }
            i = j;
        } else {
            ++i;
        }
    }
    if (total_kept == 0) return 0.0;
    const double n = static_cast<double>(total_kept);
    const double unique_ratio = static_cast<double>(unique_kept) / n;
    const double long_ratio = static_cast<double>(long_kept) / n;
    double val = 0.65 * unique_ratio + 0.35 * long_ratio;
    if (val > 1.0) val = 1.0;
    return prism::rt::round_ndigits(val, 4);
}

inline double novelty_crest_bytes(ByteSpan src, bool* ok) noexcept {
    NoveltyScratch sc;
    return novelty_crest_bytes_scratch(src, sc, ok);
}

struct TermsScratch {
    struct IdentSlot { uint64_t hash; const uint8_t* ptr; size_t len; uint32_t gen; };
    struct TermSlot { uint64_t hash; size_t off; size_t len; uint32_t gen; };
    struct Slice { size_t off; size_t len; };

    IdentSlot* id_table = nullptr;
    size_t id_cap = 0;
    size_t id_count = 0;
    TermSlot* t_table = nullptr;
    size_t t_cap = 0;
    size_t t_count = 0;
    uint32_t cur_gen = 0;
    Buf<uint8_t> arena;
    Buf<Slice> term_slices;
    Buf<uint8_t> tmp;
    Buf<ByteSpan> sorted;

    ~TermsScratch() noexcept {
        if (id_table) prism::rt::free_bytes(id_table);
        if (t_table) prism::rt::free_bytes(t_table);
    }

    bool reset_gen() noexcept {
        if (id_cap == 0) {
            id_cap = 64u;
            id_table = static_cast<IdentSlot*>(prism::rt::alloc_bytes(id_cap * sizeof(IdentSlot)));
            if (!id_table) { id_cap = 0; return false; }
            prism::rt::mem_set(id_table, 0, id_cap * sizeof(IdentSlot));
        }
        if (t_cap == 0) {
            t_cap = 64u;
            t_table = static_cast<TermSlot*>(prism::rt::alloc_bytes(t_cap * sizeof(TermSlot)));
            if (!t_table) { t_cap = 0; return false; }
            prism::rt::mem_set(t_table, 0, t_cap * sizeof(TermSlot));
        }
        ++cur_gen;
        if (cur_gen == 0u) {
            prism::rt::mem_set(id_table, 0, id_cap * sizeof(IdentSlot));
            prism::rt::mem_set(t_table, 0, t_cap * sizeof(TermSlot));
            cur_gen = 1u;
        }
        id_count = 0;
        t_count = 0;
        arena.clear();
        term_slices.clear();
        sorted.clear();
        return true;
    }

    bool grow_idents() noexcept {
        size_t ncap = id_cap * 2u;
        if (ncap <= id_cap || ncap > (size_t(-1) / sizeof(IdentSlot))) return false;
        IdentSlot* nt = static_cast<IdentSlot*>(prism::rt::alloc_bytes(ncap * sizeof(IdentSlot)));
        if (!nt) return false;
        prism::rt::mem_set(nt, 0, ncap * sizeof(IdentSlot));
        size_t nmask = ncap - 1u;
        for (size_t s = 0; s < id_cap; ++s) {
            if (id_table[s].gen != cur_gen) continue;
            size_t slot = static_cast<size_t>(id_table[s].hash) & nmask;
            while (nt[slot].gen == cur_gen) slot = (slot + 1u) & nmask;
            nt[slot] = id_table[s];
        }
        prism::rt::free_bytes(id_table);
        id_table = nt;
        id_cap = ncap;
        return true;
    }

    bool grow_terms() noexcept {
        size_t ncap = t_cap * 2u;
        if (ncap <= t_cap || ncap > (size_t(-1) / sizeof(TermSlot))) return false;
        TermSlot* nt = static_cast<TermSlot*>(prism::rt::alloc_bytes(ncap * sizeof(TermSlot)));
        if (!nt) return false;
        prism::rt::mem_set(nt, 0, ncap * sizeof(TermSlot));
        size_t nmask = ncap - 1u;
        for (size_t s = 0; s < t_cap; ++s) {
            if (t_table[s].gen != cur_gen) continue;
            size_t slot = static_cast<size_t>(t_table[s].hash) & nmask;
            while (nt[slot].gen == cur_gen) slot = (slot + 1u) & nmask;
            nt[slot] = t_table[s];
        }
        prism::rt::free_bytes(t_table);
        t_table = nt;
        t_cap = ncap;
        return true;
    }
};

// Extract sorted unique newline-separated terms matching prism.skeleton_types._terms(),
// reusing heap scratch buffers across events.
inline PrismStatus extract_terms_scratch(ByteSpan src, TermsScratch& sc, Buf<uint8_t>& out_buf) noexcept {
    out_buf.clear();
    if (src.len == 0) return PRISM_OK;
    if (!src.ptr) return PRISM_ERR_INVALID_ARG;
    if (src.len > (static_cast<size_t>(-1) - 64u) / 2u) return PRISM_ERR_OVERFLOW;
    if (!prism::ds::is_all_ascii(src.ptr, src.len)) return PRISM_ERR_UNSUPPORTED;
    if (!sc.reset_gen()) return PRISM_ERR_NOMEM;
    if (!sc.tmp.reserve(256u)) return PRISM_ERR_NOMEM;

    auto seen_or_insert_ident = [&](const uint8_t* ptr, size_t len, bool* was_seen) noexcept -> bool {
        uint64_t h = prism::ds::fnv1a_bytes(ptr, len);
        size_t mask = sc.id_cap - 1u;
        size_t slot = static_cast<size_t>(h) & mask;
        while (sc.id_table[slot].gen == sc.cur_gen) {
            if (sc.id_table[slot].hash == h && sc.id_table[slot].len == len &&
                prism::rt::mem_cmp(sc.id_table[slot].ptr, ptr, len) == 0) {
                *was_seen = true;
                return true;
            }
            slot = (slot + 1u) & mask;
        }
        *was_seen = false;
        if ((sc.id_count + 1u) * 10u >= sc.id_cap * 7u) {
            if (!sc.grow_idents()) return false;
            mask = sc.id_cap - 1u;
            slot = static_cast<size_t>(h) & mask;
            while (sc.id_table[slot].gen == sc.cur_gen) slot = (slot + 1u) & mask;
        }
        sc.id_table[slot] = TermsScratch::IdentSlot{h, ptr, len, sc.cur_gen};
        ++sc.id_count;
        return true;
    };

    auto add_candidate = [&](const uint8_t* ptr, size_t len) noexcept -> bool {
        while (len > 0 && ptr[0] == '_') { ++ptr; --len; }
        while (len > 0 && ptr[len - 1] == '_') { --len; }
        if (len < 3u) return true;
        if (!sc.tmp.reserve(len + 4u)) return false;
        for (size_t k = 0; k < len; ++k) sc.tmp.data[k] = prism::ds::ascii_lower(ptr[k]);
        ByteSpan lw{sc.tmp.data, len};
        if (is_task_stop(lw)) return true;

        size_t st_len = 0;
        const size_t base_off = sc.arena.len;
        if (base_off > static_cast<size_t>(-1) - (len + 4u)) return false;
        if (!sc.arena.reserve(base_off + len + 4u)) return false;
        if (!stem_word_buf(lw, sc.arena.data + base_off, len + 4u, &st_len)) return false;
        const uint64_t h = prism::ds::fnv1a_bytes(sc.arena.data + base_off, st_len);
        size_t mask = sc.t_cap - 1u;
        size_t slot = static_cast<size_t>(h) & mask;
        while (sc.t_table[slot].gen == sc.cur_gen) {
            if (sc.t_table[slot].hash == h && sc.t_table[slot].len == st_len &&
                (st_len == 0 || prism::rt::mem_cmp(sc.arena.data + sc.t_table[slot].off, sc.arena.data + base_off, st_len) == 0)) {
                return true;
            }
            slot = (slot + 1u) & mask;
        }
        if ((sc.t_count + 1u) * 10u >= sc.t_cap * 7u) {
            if (!sc.grow_terms()) return false;
            mask = sc.t_cap - 1u;
            slot = static_cast<size_t>(h) & mask;
            while (sc.t_table[slot].gen == sc.cur_gen) slot = (slot + 1u) & mask;
        }
        sc.t_table[slot] = TermsScratch::TermSlot{h, base_off, st_len, sc.cur_gen};
        ++sc.t_count;
        sc.arena.len = base_off + st_len;
        return sc.term_slices.push(TermsScratch::Slice{base_off, st_len});
    };

    size_t i = 0;
    while (i < src.len) {
        const uint8_t c = src.ptr[i];
        if (prism::ds::is_ascii_alpha(c)) {
            size_t j = i + 1;
            while (j < src.len && prism::ds::is_ascii_word(src.ptr[j])) ++j;
            const size_t ilen = j - i;
            bool was_seen = false;
            if (!seen_or_insert_ident(src.ptr + i, ilen, &was_seen)) return PRISM_ERR_NOMEM;
            if (!was_seen) {
                if (!add_candidate(src.ptr + i, ilen)) return PRISM_ERR_NOMEM;
                size_t p_start = i;
                size_t k = i;
                while (k < j) {
                    if (src.ptr[k] == '_') {
                        if (!add_candidate(src.ptr + p_start, k - p_start)) return PRISM_ERR_NOMEM;
                        while (k < j && src.ptr[k] == '_') ++k;
                        p_start = k;
                    } else if (k > p_start &&
                               (prism::ds::is_ascii_lower(src.ptr[k - 1]) || prism::ds::is_ascii_digit(src.ptr[k - 1])) &&
                               prism::ds::is_ascii_upper(src.ptr[k])) {
                        if (!add_candidate(src.ptr + p_start, k - p_start)) return PRISM_ERR_NOMEM;
                        p_start = k;
                        ++k;
                    } else {
                        ++k;
                    }
                }
                if (p_start < j) {
                    if (!add_candidate(src.ptr + p_start, j - p_start)) return PRISM_ERR_NOMEM;
                }
            }
            i = j;
        } else {
            ++i;
        }
    }

    if (sc.term_slices.len == 0) return PRISM_OK;
    if (!sc.sorted.reserve(sc.term_slices.len)) return PRISM_ERR_NOMEM;
    for (size_t idx = 0; idx < sc.term_slices.len; ++idx) {
        sc.sorted.push(ByteSpan{sc.arena.data + sc.term_slices[idx].off, sc.term_slices[idx].len});
    }
    prism::ds::sort_span(sc.sorted.span(), [](ByteSpan a, ByteSpan b) {
        return prism::ds::cmp_bytes(a, b) < 0;
    });

    size_t needed = 0;
    for (size_t idx = 0; idx < sc.sorted.len; ++idx) {
        if (idx > 0) ++needed;
        needed += sc.sorted[idx].len;
    }
    if (!out_buf.reserve(needed)) return PRISM_ERR_NOMEM;
    size_t pos = 0;
    for (size_t idx = 0; idx < sc.sorted.len; ++idx) {
        if (idx > 0) out_buf.data[pos++] = '\n';
        if (sc.sorted[idx].len > 0) {
            prism::rt::mem_copy(out_buf.data + pos, sc.sorted[idx].ptr, sc.sorted[idx].len);
            pos += sc.sorted[idx].len;
        }
    }
    out_buf.len = pos;
    return PRISM_OK;
}

// Extract sorted unique newline-separated terms matching prism.skeleton_types._terms().
inline PrismStatus extract_terms(ByteSpan src, PrismOutBuf* out) noexcept {
    if (!out) return PRISM_ERR_INVALID_ARG;
    if (src.len == 0) {
        out->len = 0;
        return PRISM_OK;
    }
    if (!src.ptr) return PRISM_ERR_INVALID_ARG;
    TermsScratch sc;
    Buf<uint8_t> buf;
    PrismStatus st = extract_terms_scratch(src, sc, buf);
    if (st != PRISM_OK) return st;
    out->len = buf.len;
    if (!out->ptr || out->cap < buf.len) {
        return PRISM_ERR_BUFFER_TOO_SMALL;
    }
    if (buf.len > 0) {
        prism::rt::mem_copy(out->ptr, buf.data, buf.len);
    }
    return PRISM_OK;
}

// Helper for infer_se_band: exact match with prism.skeleton_types._path_has(words, keys).
inline bool words_has_any(prism::ds::Span<const ByteSpan> words, prism::ds::Span<const char* const> keys) noexcept {
    for (ByteSpan w : words) {
        for (const char* k : keys) {
            ByteSpan ks = prism::ds::cspan(k);
            if (w == ks) return true;
            if (ks.len >= 4u && w.len >= ks.len && prism::rt::mem_cmp(w.ptr, ks.ptr, ks.len) == 0) return true;
        }
    }
    return false;
}

inline bool span_in(ByteSpan s, prism::ds::Span<const char* const> items) noexcept {
    for (const char* k : items) {
        if (s == prism::ds::cspan(k)) return true;
    }
    return false;
}

inline bool dirs_intersect(prism::ds::Span<const ByteSpan> dirs, prism::ds::Span<const char* const> items) noexcept {
    for (ByteSpan d : dirs) {
        if (span_in(d, items)) return true;
    }
    return false;
}

struct PathBandInfo {
    uint8_t base_band = PRISM_BAND_MODEL;
    bool fixed = false;
};

inline bool init_path_band_info(ByteSpan path, PathBandInfo* out) noexcept {
    *out = PathBandInfo{};
    Buf<uint8_t> low_buf;
    if (!low_buf.reserve(path.len)) return false;
    for (size_t i = 0; i < path.len; ++i) {
        uint8_t c = path.ptr[i];
        if (c == '\\') c = '/';
        low_buf.data[i] = prism::ds::ascii_lower(c);
    }
    low_buf.len = path.len;
    ByteSpan low{low_buf.data, low_buf.len};

    Buf<ByteSpan> parts;
    size_t ps = 0;
    for (size_t i = 0; i <= low.len; ++i) {
        if (i == low.len || low.ptr[i] == '/') {
            if (!parts.push(ByteSpan{low.ptr + ps, i - ps})) return false;
            ps = i + 1;
        }
    }
    Buf<ByteSpan> words;
    size_t wi = 0;
    while (wi < low.len) {
        const uint8_t c = low.ptr[wi];
        if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
            size_t wj = wi + 1;
            while (wj < low.len && ((low.ptr[wj] >= 'a' && low.ptr[wj] <= 'z') || (low.ptr[wj] >= '0' && low.ptr[wj] <= '9'))) ++wj;
            if (!words.push(ByteSpan{low.ptr + wi, wj - wi})) return false;
            wi = wj;
        } else {
            ++wi;
        }
    }

    if (low.ends_with(".md", 3) || low.ends_with(".markdown", 9)) {
        static constexpr const char* kDevops[] = {"deploy", "infra", "ci", "devops"};
        static constexpr const char* kProc[] = {"backlog", "process", "agreement", "agents", "skill"};
        static constexpr const char* kInter[] = {"frontend", "design", "ui"};
        out->fixed = true;
        if (words_has_any(words.span(), kDevops)) out->base_band = PRISM_BAND_DEVOPS;
        else if (words_has_any(words.span(), kProc)) out->base_band = PRISM_BAND_PROCESS;
        else if (words_has_any(words.span(), kInter)) out->base_band = PRISM_BAND_INTERACTION;
        else out->base_band = PRISM_BAND_ARCH;
        return true;
    }
    if (low.ends_with(".sql", 4)) {
        out->fixed = true;
        out->base_band = PRISM_BAND_TYPES;
        return true;
    }

    ByteSpan name = parts[parts.len - 1];
    prism::ds::Span<const ByteSpan> dirs(parts.data, parts.len > 0 ? parts.len - 1 : 0);
    static constexpr const char* kTestNames[] = {"tests.py", "test.py", "conftest.py"};
    static constexpr const char* kTestDirs[] = {"tests", "test", "__tests__"};
    bool is_test =
        span_in(name, kTestNames) ||
        name.starts_with("test_", 5) ||
        name.ends_with("_test.py", 8) ||
        name.ends_with("_test.rs", 8) ||
        name.ends_with("_test.cpp", 9) ||
        name.ends_with("_test.cc", 8) ||
        name.ends_with("_test.h", 7) ||
        name.ends_with("_test.hpp", 9) ||
        name.ends_with(".test.ts", 8) ||
        name.ends_with(".test.tsx", 9) ||
        name.ends_with(".test.js", 8) ||
        name.ends_with(".test.mjs", 9) ||
        name.ends_with(".spec.ts", 8) ||
        name.ends_with(".spec.tsx", 9) ||
        name.ends_with(".spec.js", 8) ||
        name.ends_with(".spec.mjs", 9) ||
        dirs_intersect(dirs, kTestDirs);
    if (is_test) {
        static constexpr const char* kInt[] = {"e2e", "smoke", "integration"};
        out->fixed = true;
        out->base_band = words_has_any(words.span(), kInt) ? PRISM_BAND_INTEGRATION : PRISM_BAND_UNIT;
        return true;
    }

    static constexpr const char* kTypes[] = {"schema", "types", "contract", "protocol", "typedef"};
    if (words_has_any(words.span(), kTypes)) {
        out->fixed = true;
        out->base_band = PRISM_BAND_TYPES;
        return true;
    }

    static constexpr const char* kContract[] = {"router", "route", "endpoint", "openapi"};
    static constexpr const char* kViewDirs[] = {"ui", "web", "frontend"};
    static constexpr const char* kArchDirs[] = {
        "security", "auth", "crypto", "sandbox", "isolation", "isolation_provider",
        "policy", "policies", "guardrails", "validators", "middleware"
    };
    static constexpr const char* kArchWords[] = {
        "security", "sandbox", "isolation", "guardrail", "policy", "validator", "auth", "crypto", "seccomp"
    };
    static constexpr const char* kArchNames[] = {"jwt.py", "jws.py", "jwk.py", "oauth.py", "oauth2.py", "tls.py", "ssl.py"};
    static constexpr const char* kCtrlDirs[] = {"api", "server", "bin", "cli", "cmd", "commands"};
    static constexpr const char* kCtrlNames[] = {"cli.py", "__main__.py", "server.py"};
    static constexpr const char* kDevDirs[] = {".github", "ci", "deploy", "infra", "packaging", "scripts", "hooks"};

    if (words_has_any(words.span(), kContract)) out->base_band = PRISM_BAND_CONTRACT;
    else if (dirs_intersect(dirs, kViewDirs) || low.ends_with(".tsx", 4) || low.ends_with(".jsx", 4)) out->base_band = PRISM_BAND_VIEW;
    else if (dirs_intersect(dirs, kArchDirs) || words_has_any(words.span(), kArchWords) || span_in(name, kArchNames)) out->base_band = PRISM_BAND_ARCH;
    else if (dirs_intersect(dirs, kCtrlDirs) || span_in(name, kCtrlNames)) out->base_band = PRISM_BAND_CONTROLLER;
    else if (dirs_intersect(dirs, kDevDirs) || name == prism::ds::cspan("setup.py")) out->base_band = PRISM_BAND_DEVOPS;
    else out->base_band = PRISM_BAND_MODEL;
    return true;
}

inline uint8_t infer_se_band_with_path(const PathBandInfo& pinfo, ByteSpan sig, Buf<uint8_t>& sig_low, bool* ok) noexcept {
    *ok = true;
    if (pinfo.fixed || sig.len == 0) return pinfo.base_band;
    sig_low.clear();
    if (!sig_low.reserve(sig.len)) { *ok = false; return pinfo.base_band; }
    for (size_t i = 0; i < sig.len; ++i) sig_low.data[i] = prism::ds::ascii_lower(sig.ptr[i]);
    ByteSpan sl{sig_low.data, sig.len};
    if (sl.contains("dataclass", 9) || sl.contains("typeddict", 9) || sl.contains("namedtuple", 10)) {
        return PRISM_BAND_TYPES;
    }
    if (sl.contains("@router.", 8)) {
        return PRISM_BAND_CONTRACT;
    }
    return pinfo.base_band;
}

inline uint8_t infer_se_band_one(ByteSpan path, ByteSpan sig, bool* ok) noexcept {
    PathBandInfo pinfo;
    if (!init_path_band_info(path, &pinfo)) { *ok = false; return PRISM_BAND_MODEL; }
    Buf<uint8_t> sig_low;
    return infer_se_band_with_path(pinfo, sig, sig_low, ok);
}

} // namespace prism::skel

#endif // PRISM_NATIVE_KERNELS_SKELETON_LEAF_HPP
