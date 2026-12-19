// Stage 2 Leaf Kernel 3: LLM 12-band classifier (`prism/llm_anatomy.py`).
// Exact parity for Turkish İ/ı, long-s ſ, prefix rules, 12 residual regexes, path delimiter
// consumption, 3500-codepoint slice, weight/cap rules, and tie-break order.
#ifndef PRISM_NATIVE_KERNELS_LLM_BAND_HPP
#define PRISM_NATIVE_KERNELS_LLM_BAND_HPP

#include <stddef.h>
#include <stdint.h>

#include "common_ds.hpp"
#include "llm_rules_data.hpp"
#include "prism_kernels.h"
#include "wasm_rt.hpp"

namespace prism::llm {

using prism::ds::Buf;
using prism::ds::ByteSpan;
using prism::ds::SpanMap;

struct WordHashSlot {
    uint32_t hash;
    uint16_t idx;
    uint8_t len;      // 0 = empty slot
    uint8_t band_idx;
};

static constexpr size_t kWordTblSize = 1024u;
static constexpr size_t kWordTblMask = kWordTblSize - 1u;

constexpr uint32_t fnv1a_32_cstr(const char* s, size_t n) noexcept {
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < n; ++i) {
        h ^= static_cast<uint8_t>(s[i]);
        h *= 16777619u;
    }
    return h;
}

struct WordHashTable {
    WordHashSlot slots[kWordTblSize]{};
};

static constexpr WordHashTable kWordHashTbl = []() constexpr {
    WordHashTable tbl{};
    constexpr size_t kN = sizeof(prism::llm_data::kContentWords) / sizeof(prism::llm_data::kContentWords[0]);
    for (size_t i = 0; i < kN; ++i) {
        const auto& e = prism::llm_data::kContentWords[i];
        uint32_t h = fnv1a_32_cstr(e.word, e.len);
        size_t slot = static_cast<size_t>(h) & kWordTblMask;
        while (tbl.slots[slot].len != 0u) slot = (slot + 1u) & kWordTblMask;
        tbl.slots[slot] = WordHashSlot{h, static_cast<uint16_t>(i), e.len, e.band_idx};
    }
    return tbl;
}();

static_assert([]() constexpr {
    constexpr size_t kN = sizeof(prism::llm_data::kContentWords) / sizeof(prism::llm_data::kContentWords[0]);
    for (size_t i = 0; i < kN; ++i) {
        const auto& e = prism::llm_data::kContentWords[i];
        if (e.len < 3u || e.len > 23u) return false;
        const uint8_t c0 = static_cast<uint8_t>(e.word[0]);
        if (!(c0 == '_' || (c0 >= 'a' && c0 <= 'z'))) return false;
        for (size_t k = 0; k < e.len; ++k) {
            const uint8_t ck = static_cast<uint8_t>(e.word[k]);
            if (!(ck == '_' || (ck >= 'a' && ck <= 'z') || (ck >= '0' && ck <= '9'))) return false;
        }
        uint32_t h = fnv1a_32_cstr(e.word, e.len);
        size_t slot = static_cast<size_t>(h) & kWordTblMask;
        bool found = false;
        while (kWordHashTbl.slots[slot].len != 0u) {
            const auto& s = kWordHashTbl.slots[slot];
            if (s.hash == h && s.len == e.len && s.idx == i && s.band_idx == e.band_idx) {
                found = true;
                break;
            }
            slot = (slot + 1u) & kWordTblMask;
        }
        if (!found) return false;
    }
    return true;
}(), "kWordHashTbl compile-time verification failed");

struct AsciiWordFoldTable {
    uint8_t v[256]{};
};

static constexpr AsciiWordFoldTable kAsciiWordFoldTbl = []() constexpr {
    AsciiWordFoldTable t{};
    for (int c = 'a'; c <= 'z'; ++c) t.v[c] = static_cast<uint8_t>(c);
    for (int c = 'A'; c <= 'Z'; ++c) t.v[c] = static_cast<uint8_t>(c + 32);
    for (int c = '0'; c <= '9'; ++c) t.v[c] = static_cast<uint8_t>(c);
    t.v[static_cast<uint8_t>('_')] = static_cast<uint8_t>('_');
    return t;
}();

struct WordPreFilter {
    uint32_t len_mask[256]{};
    uint64_t second_mask[256]{};
    uint8_t char37[256]{};
};

static constexpr WordPreFilter kWordFilter = []() constexpr {
    WordPreFilter f{};
    for (int i = 0; i < 256; ++i) f.char37[i] = 63u;
    for (int c = 'a'; c <= 'z'; ++c) f.char37[c] = static_cast<uint8_t>(c - 'a');
    for (int c = '0'; c <= '9'; ++c) f.char37[c] = static_cast<uint8_t>(26 + (c - '0'));
    f.char37[static_cast<uint8_t>('_')] = 36u;
    constexpr size_t kN = sizeof(prism::llm_data::kContentWords) / sizeof(prism::llm_data::kContentWords[0]);
    for (size_t i = 0; i < kN; ++i) {
        const auto& e = prism::llm_data::kContentWords[i];
        const uint8_t c0 = static_cast<uint8_t>(e.word[0]);
        const uint8_t c1 = static_cast<uint8_t>(e.word[1]);
        f.len_mask[c0] |= (1u << e.len);
        f.second_mask[c0] |= (1ULL << f.char37[c1]);
    }
    return f;
}();

static_assert([]() constexpr {
    constexpr size_t kN = sizeof(prism::llm_data::kContentWords) / sizeof(prism::llm_data::kContentWords[0]);
    for (size_t i = 0; i < kN; ++i) {
        const auto& e = prism::llm_data::kContentWords[i];
        const uint8_t c0 = static_cast<uint8_t>(e.word[0]);
        const uint8_t c1 = static_cast<uint8_t>(e.word[1]);
        if ((kWordFilter.len_mask[c0] & (1u << e.len)) == 0u) return false;
        if (kWordFilter.char37[c1] >= 37u) return false;
        if ((kWordFilter.second_mask[c0] & (1ULL << kWordFilter.char37[c1])) == 0ULL) return false;
    }
    return true;
}(), "kWordFilter compile-time verification failed");

inline bool is_all_ascii_swar(const uint8_t* p, size_t n) noexcept {
    size_t i = 0;
    while (i + 8u <= n) {
        uint64_t w = 0;
        prism::rt::mem_copy(&w, p + i, 8u);
        if ((w & 0x8080808080808080ULL) != 0ULL) return false;
        i += 8u;
    }
    while (i < n) {
        if (p[i] >= 0x80u) return false;
        ++i;
    }
    return true;
}

inline int lookup_word_band_folded_hashed(const uint8_t* p, size_t len, uint32_t h) noexcept {
    if (len < 3u || len > 23u) return -1;
    size_t slot = static_cast<size_t>(h) & kWordTblMask;
    while (true) {
        const WordHashSlot& s = kWordHashTbl.slots[slot];
        if (s.len == 0u) return -1;
        if (s.hash == h && s.len == len &&
            prism::rt::mem_cmp(prism::llm_data::kContentWords[s.idx].word, p, len) == 0) {
            return static_cast<int>(s.band_idx);
        }
        slot = (slot + 1u) & kWordTblMask;
    }
}

inline int lookup_word_band_ascii_ci_hashed(const uint8_t* p, size_t len, uint32_t h) noexcept {
    if (len < 3u || len > 23u) return -1;
    size_t slot = static_cast<size_t>(h) & kWordTblMask;
    while (true) {
        const WordHashSlot& s = kWordHashTbl.slots[slot];
        if (s.len == 0u) return -1;
        if (s.hash == h && s.len == len) {
            const char* w = prism::llm_data::kContentWords[s.idx].word;
            bool eq = true;
            for (size_t k = 0; k < len; ++k) {
                if (kAsciiWordFoldTbl.v[p[k]] != static_cast<uint8_t>(w[k])) { eq = false; break; }
            }
            if (eq) return static_cast<int>(s.band_idx);
        }
        slot = (slot + 1u) & kWordTblMask;
    }
}

inline int bsearch_word_band(ByteSpan w) noexcept {
    if (w.len < 3u || w.len > 23u) return -1;
    const uint8_t c0 = w.ptr[0];
    if (!(c0 == '_' || (c0 >= 'a' && c0 <= 'z'))) return -1;
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < w.len; ++i) {
        h ^= w.ptr[i];
        h *= 16777619u;
    }
    return lookup_word_band_folded_hashed(w.ptr, w.len, h);
}

// Lowercase UTF-8 with `_RE_ICASE_NONASCII_TRANS` (İ/ı -> i, ſ -> s) plus common Unicode case folds.
// See `prism::ds::fold_py_llm_char` for exact supported code-point blocks.
inline bool fold_utf8(ByteSpan src, Buf<uint8_t>& out, size_t max_codepoints = 0) noexcept {
    out.clear();
    if (!out.reserve(src.len)) return false;
    const uint8_t* p = src.ptr;
    const size_t n = src.len;
    size_t pos = 0;
    size_t cps = 0;
    if (max_codepoints == 0) {
        while (pos < n) {
            const uint8_t b = p[pos];
            if (b < 0x80u) {
                out.data[out.len++] = (b >= 'A' && b <= 'Z') ? static_cast<uint8_t>(b + 32u) : b;
                ++pos;
            } else {
                uint32_t cp = prism::ds::utf8_next(p, n, pos);
                if (!prism::ds::utf8_append(out, prism::ds::fold_py_llm_char(cp))) return false;
                const size_t rem = n - pos;
                if (rem > static_cast<size_t>(-1) - out.len || !out.reserve(out.len + rem)) return false;
            }
        }
    } else {
        while (pos < n && cps < max_codepoints) {
            const uint8_t b = p[pos];
            if (b < 0x80u) {
                out.data[out.len++] = (b >= 'A' && b <= 'Z') ? static_cast<uint8_t>(b + 32u) : b;
                ++pos;
            } else {
                uint32_t cp = prism::ds::utf8_next(p, n, pos);
                if (!prism::ds::utf8_append(out, prism::ds::fold_py_llm_char(cp))) return false;
                const size_t rem = n - pos;
                if (rem > static_cast<size_t>(-1) - out.len || !out.reserve(out.len + rem)) return false;
            }
            ++cps;
        }
    }
    return true;
}

inline bool is_word_at_utf8(const uint8_t* p, size_t len, size_t pos) noexcept {
    if (pos >= len) return false;
    if (p[pos] < 0x80u) return prism::ds::is_ascii_word(p[pos]);
    size_t tmp = pos;
    return prism::ds::is_py_word_cp(prism::ds::utf8_next(p, len, tmp));
}

inline bool is_word_before_utf8(const uint8_t* p, size_t len, size_t pos) noexcept {
    (void)len;
    if (pos == 0) return false;
    if (p[pos - 1] < 0x80u) return prism::ds::is_ascii_word(p[pos - 1]);
    size_t st = pos - 1;
    while (st > 0 && (p[st] & 0xC0u) == 0x80u) --st;
    size_t tmp = st;
    return prism::ds::is_py_word_cp(prism::ds::utf8_next(p, len, tmp));
}

// Match a residual pattern at position `pos`; when AsciiCI==true, `p[0..len)` is verified pure ASCII
// and compared case-insensitively without copying; when AsciiCI==false, `p` is already UTF-8 folded.
template <bool AsciiCI>
inline size_t match_residual_at_impl(const uint8_t* p, size_t len, size_t pos, int* out_band) noexcept {
    auto is_w_at = [&](size_t idx) noexcept -> bool {
        if constexpr (AsciiCI) {
            return idx < len && kAsciiWordFoldTbl.v[p[idx]] != 0u;
        } else {
            return is_word_at_utf8(p, len, idx);
        }
    };
    auto is_w_before = [&](size_t idx) noexcept -> bool {
        if constexpr (AsciiCI) {
            return idx > 0 && kAsciiWordFoldTbl.v[p[idx - 1u]] != 0u;
        } else {
            return is_word_before_utf8(p, len, idx);
        }
    };
    if (is_w_before(pos)) return 0;
    const size_t rem = len - pos;
    auto eq = [&](size_t off, const char* lit, size_t l) noexcept -> bool {
        if (off + l > len) return false;
        if constexpr (!AsciiCI) {
            return prism::rt::mem_cmp(p + off, lit, l) == 0;
        } else {
            for (size_t k = 0; k < l; ++k) {
                if (prism::ds::ascii_lower(p[off + k]) != static_cast<uint8_t>(lit[k])) return false;
            }
            return true;
        }
    };
    auto check_b_end = [&](size_t end) noexcept -> bool {
        return !is_w_at(end);
    };

    const uint8_t c = AsciiCI ? prism::ds::ascii_lower(p[pos]) : p[pos];
    if (c == 'p' && rem >= 6) {
        if (eq(pos, "pass@10", 7) && check_b_end(pos + 7)) { *out_band = 1; return pos + 7; }
        if (eq(pos, "pass@1", 6) && check_b_end(pos + 6)) { *out_band = 1; return pos + 6; }
        if (eq(pos, "pass@k", 6) && check_b_end(pos + 6)) { *out_band = 0; return pos + 6; }
    } else if (c == 's' && rem >= 8 && eq(pos, "swe", 3)) {
        size_t q = pos + 3;
        if (q < len && (p[q] == '-' || p[q] == '_' || p[q] == ' ')) ++q;
        if (eq(q, "bench", 5) && check_b_end(q + 5)) { *out_band = 1; return q + 5; }
    } else if (c == 'h' && rem >= 9 && eq(pos, "humaneval", 9)) {
        // Optional '+' followed by \b: matches "humaneval+" ONLY if followed by \w (rare),
        // else backtracks to "humaneval" if followed by non-\w!
        if (pos + 9 < len && p[pos + 9] == '+' && is_w_at(pos + 10)) {
            *out_band = 1; return pos + 10;
        }
        if (check_b_end(pos + 9)) { *out_band = 1; return pos + 9; }
    } else if (c == 'm' && rem >= 4 && eq(pos, "mbpp", 4)) {
        if (pos + 4 < len && p[pos + 4] == '+' && is_w_at(pos + 5)) {
            *out_band = 1; return pos + 5;
        }
        if (check_b_end(pos + 4)) { *out_band = 1; return pos + 4; }
    } else if (c == 'r' && eq(pos, "role", 4)) {
        size_t q = pos + 4;
        while (q < len) {
            if constexpr (AsciiCI) {
                if (prism::ds::is_py_space(p[q])) ++q;
                else break;
            } else {
                if (p[q] < 0x80u) {
                    if (prism::ds::is_py_space(p[q])) ++q;
                    else break;
                } else {
                    size_t tmp = q;
                    if (prism::ds::is_py_space(prism::ds::utf8_next(p, len, tmp))) q = tmp;
                    else break;
                }
            }
        }
        if (q < len && (p[q] == ':' || p[q] == '=')) {
            ++q;
            while (q < len) {
                if constexpr (AsciiCI) {
                    if (prism::ds::is_py_space(p[q])) ++q;
                    else break;
                } else {
                    if (p[q] < 0x80u) {
                        if (prism::ds::is_py_space(p[q])) ++q;
                        else break;
                    } else {
                        size_t tmp = q;
                        if (prism::ds::is_py_space(prism::ds::utf8_next(p, len, tmp))) q = tmp;
                        else break;
                    }
                }
            }
            if (q + 8 <= len && (p[q] == '\'' || p[q] == '"') &&
                eq(q + 1, "system", 6) && (p[q + 7] == '\'' || p[q + 7] == '"')) {
                // \b after quote requires next char IS a word char.
                if (is_w_at(q + 8)) {
                    *out_band = 4; return q + 8;
                }
            }
        }
    } else if (c == 'j' && rem >= 8 && eq(pos, "jsonl.gz", 8) && check_b_end(pos + 8)) {
        *out_band = 5; return pos + 8;
    } else if (c == 't' && rem >= 10 && eq(pos, "triton.jit", 10) && check_b_end(pos + 10)) {
        *out_band = 8; return pos + 10;
    } else if (c == 'a' && rem >= 10 && eq(pos, "apache", 6)) {
        if (pos + 10 <= len && (p[pos + 6] == '-' || p[pos + 6] == ' ') &&
            eq(pos + 7, "2.0", 3) && check_b_end(pos + 10)) {
            *out_band = 10; return pos + 10;
        }
    } else if (c == 'c' && rem >= 5 && eq(pos, "cc", 2)) {
        if ((p[pos + 2] == '-' || p[pos + 2] == ' ') && eq(pos + 3, "by", 2) && check_b_end(pos + 5)) {
            *out_band = 10; return pos + 5;
        }
    }
    if (c == 'r' && rem >= 7 && eq(pos, "red", 3)) {
        size_t q = pos + 3;
        if (q < len && (p[q] == '-' || p[q] == ' ')) ++q;
        if (eq(q, "team", 4) && check_b_end(q + 4)) { *out_band = 10; return q + 4; }
    }
    return 0;
}

inline size_t match_residual_at(const uint8_t* p, size_t len, size_t pos, int* out_band) noexcept {
    return match_residual_at_impl<false>(p, len, pos, out_band);
}

inline void count_llm_content_hits_folded(ByteSpan ls, uint32_t out_counts[12]) noexcept {
    prism::rt::mem_set(out_counts, 0, 12 * sizeof(uint32_t));
    if (ls.len == 0) return;

    size_t res_skip_until = 0;
    size_t i = 0;
    while (i < ls.len) {
        size_t next = i;
        uint8_t b0 = ls.ptr[i];
        bool word_ascii = true;
        if (b0 < 0x80u) {
            next = i + 1u;
            if (!prism::ds::is_ascii_word(b0)) { i = next; continue; }
        } else {
            uint32_t cp = prism::ds::utf8_next(ls.ptr, ls.len, next);
            if (!prism::ds::is_py_word_cp(cp)) { i = next; continue; }
            word_ascii = false;
        }
        size_t j = next;
        while (j < ls.len) {
            uint8_t bj = ls.ptr[j];
            if (bj < 0x80u) {
                if (!prism::ds::is_ascii_word(bj)) break;
                ++j;
            } else {
                size_t jn = j;
                uint32_t cj = prism::ds::utf8_next(ls.ptr, ls.len, jn);
                if (!prism::ds::is_py_word_cp(cj)) break;
                word_ascii = false;
                j = jn;
            }
        }
        ByteSpan w{ls.ptr + i, j - i};
        const uint8_t wc0 = w.ptr[0];
        if (word_ascii && w.len >= 3u && w.len <= 23u) {
            if ((kWordFilter.len_mask[wc0] & (1u << w.len)) != 0u) {
                const uint8_t wc1 = w.ptr[1];
                if ((kWordFilter.second_mask[wc0] & (1ULL << kWordFilter.char37[wc1])) != 0ULL) {
                    uint32_t h = (2166136261u ^ wc0) * 16777619u;
                    h = (h ^ wc1) * 16777619u;
                    for (size_t k = 2u; k < w.len; ++k) h = (h ^ w.ptr[k]) * 16777619u;
                    int bi = lookup_word_band_folded_hashed(w.ptr, w.len, h);
                    if (bi >= 0) out_counts[bi] += 1u;
                }
            }
        }
        if (w.len >= 6u && (wc0 == 'q' || wc0 == 'd' || wc0 == 'r')) {
            for (const auto& pr : prism::llm_data::kContentPrefixes) {
                if (w.starts_with(pr.prefix, pr.len)) {
                    out_counts[pr.band_idx] += 1u;
                    break;
                }
            }
        }
        if (i >= res_skip_until) {
            bool maybe_res = false;
            switch (wc0) {
            case 'p': maybe_res = (w.len == 4u && j < ls.len && ls.ptr[j] == '@' && w.starts_with("pass", 4)); break;
            case 's': maybe_res = (w.len >= 3u && w.starts_with("swe", 3)); break;
            case 'h': maybe_res = (w.len == 9u && w.starts_with("humaneval", 9)); break;
            case 'm': maybe_res = (w.len == 4u && w.starts_with("mbpp", 4)); break;
            case 'r': maybe_res = (w.len == 4u && w.starts_with("role", 4)) || (w.len >= 3u && w.starts_with("red", 3)); break;
            case 'j': maybe_res = (w.len == 5u && w.starts_with("jsonl", 5)); break;
            case 't': maybe_res = (w.len == 6u && w.starts_with("triton", 6)); break;
            case 'a': maybe_res = (w.len == 6u && w.starts_with("apache", 6)); break;
            case 'c': maybe_res = (w.len == 2u && w.starts_with("cc", 2)); break;
            default: break;
            }
            if (maybe_res) {
                int band = -1;
                size_t end = match_residual_at_impl<false>(ls.ptr, ls.len, i, &band);
                if (end > i && band >= 0) {
                    out_counts[band] += 1u;
                    res_skip_until = end;
                }
            }
        }
        i = j;
    }
}

inline void count_llm_content_hits_ascii_ci(const uint8_t* p, size_t n, uint32_t out_counts[12]) noexcept {
    prism::rt::mem_set(out_counts, 0, 12 * sizeof(uint32_t));
    if (n == 0) return;

    auto starts_ci = [&](size_t off, size_t wlen, const char* lit, size_t ll) noexcept -> bool {
        if (wlen < ll) return false;
        for (size_t k = 0; k < ll; ++k) {
            if (kAsciiWordFoldTbl.v[p[off + k]] != static_cast<uint8_t>(lit[k])) return false;
        }
        return true;
    };

    size_t res_skip_until = 0;
    size_t i = 0;
    while (i < n) {
        uint8_t wc0 = kAsciiWordFoldTbl.v[p[i]];
        if (!wc0) { ++i; continue; }
        size_t j = i + 1u;
        while (j < n && kAsciiWordFoldTbl.v[p[j]] != 0u) ++j;
        const size_t wlen = j - i;
        if (wlen >= 3u && wlen <= 23u) {
            if ((kWordFilter.len_mask[wc0] & (1u << wlen)) != 0u) {
                const uint8_t wc1 = kAsciiWordFoldTbl.v[p[i + 1u]];
                if ((kWordFilter.second_mask[wc0] & (1ULL << kWordFilter.char37[wc1])) != 0ULL) {
                    uint32_t h = (2166136261u ^ wc0) * 16777619u;
                    h = (h ^ wc1) * 16777619u;
                    for (size_t k = i + 2u; k < j; ++k) {
                        h = (h ^ kAsciiWordFoldTbl.v[p[k]]) * 16777619u;
                    }
                    int bi = lookup_word_band_ascii_ci_hashed(p + i, wlen, h);
                    if (bi >= 0) out_counts[bi] += 1u;
                }
            }
        }
        if (wlen >= 6u && (wc0 == 'q' || wc0 == 'd' || wc0 == 'r')) {
            for (const auto& pr : prism::llm_data::kContentPrefixes) {
                if (starts_ci(i, wlen, pr.prefix, pr.len)) {
                    out_counts[pr.band_idx] += 1u;
                    break;
                }
            }
        }
        if (i >= res_skip_until) {
            bool maybe_res = false;
            switch (wc0) {
            case 'p': maybe_res = (wlen == 4u && j < n && p[j] == '@' && starts_ci(i, wlen, "pass", 4)); break;
            case 's': maybe_res = (wlen >= 3u && starts_ci(i, wlen, "swe", 3)); break;
            case 'h': maybe_res = (wlen == 9u && starts_ci(i, wlen, "humaneval", 9)); break;
            case 'm': maybe_res = (wlen == 4u && starts_ci(i, wlen, "mbpp", 4)); break;
            case 'r': maybe_res = (wlen == 4u && starts_ci(i, wlen, "role", 4)) || (wlen >= 3u && starts_ci(i, wlen, "red", 3)); break;
            case 'j': maybe_res = (wlen == 5u && starts_ci(i, wlen, "jsonl", 5)); break;
            case 't': maybe_res = (wlen == 6u && starts_ci(i, wlen, "triton", 6)); break;
            case 'a': maybe_res = (wlen == 6u && starts_ci(i, wlen, "apache", 6)); break;
            case 'c': maybe_res = (wlen == 2u && starts_ci(i, wlen, "cc", 2)); break;
            default: break;
            }
            if (maybe_res) {
                int band = -1;
                size_t end = match_residual_at_impl<true>(p, n, i, &band);
                if (end > i && band >= 0) {
                    out_counts[band] += 1u;
                    res_skip_until = end;
                }
            }
        }
        i = j;
    }
}

inline PrismStatus count_llm_content_hits_scratch(
    ByteSpan src,
    uint32_t out_counts[12],
    size_t max_codepoints,
    Buf<uint8_t>& low
) noexcept {
    if (src.len == 0) {
        prism::rt::mem_set(out_counts, 0, 12 * sizeof(uint32_t));
        return PRISM_OK;
    }
    if (!src.ptr) return PRISM_ERR_INVALID_ARG;

    const size_t limit = (max_codepoints > 0 && src.len > max_codepoints) ? max_codepoints : src.len;
    if (is_all_ascii_swar(src.ptr, limit)) {
        count_llm_content_hits_ascii_ci(src.ptr, limit, out_counts);
        return PRISM_OK;
    }
    if (!fold_utf8(src, low, max_codepoints)) return PRISM_ERR_NOMEM;
    count_llm_content_hits_folded(ByteSpan{low.data, low.len}, out_counts);
    return PRISM_OK;
}

inline PrismStatus count_llm_content_hits(ByteSpan src, uint32_t out_counts[12], size_t max_codepoints = 0) noexcept {
    Buf<uint8_t> low;
    return count_llm_content_hits_scratch(src, out_counts, max_codepoints, low);
}

// Helper for exact `_LLM_PATH_RXS` delimiter checks: `(?:^|[/_.-])(?:...)(?:[/_.-]|$)`.
inline bool is_path_delim(uint8_t c) noexcept {
    return c == '/' || c == '_' || c == '.' || c == '-';
}

inline size_t match_alt_word_star(const uint8_t* p, size_t len, size_t pos, const char* stem, size_t slen) noexcept {
    if (pos + slen > len || prism::rt::mem_cmp(p + pos, stem, slen) != 0) return 0;
    size_t q = pos + slen;
    while (q < len) {
        size_t qn = q;
        uint32_t cp = (p[q] < 0x80u) ? (qn = q + 1, p[q]) : prism::ds::utf8_next(p, len, qn);
        if (!prism::ds::is_py_word_cp(cp)) break;
        q = qn;
    }
    return q;
}

// Match inner body of path rule `band_idx` starting at `pos`; returns match end if trailing delim/$ holds.
inline size_t match_path_inner(const uint8_t* p, size_t len, size_t pos, int band_idx) noexcept {
    auto try_lit = [&](const char* s) noexcept -> size_t {
        const size_t sl = prism::rt::c_strlen(s);
        if (pos + sl <= len && prism::rt::mem_cmp(p + pos, s, sl) == 0) {
            const size_t end = pos + sl;
            if (end == len || is_path_delim(p[end])) return (end == len) ? end : end + 1;
        }
        return 0;
    };
    auto try_opt_s = [&](const char* s) noexcept -> size_t {
        const size_t sl = prism::rt::c_strlen(s);
        if (pos + sl <= len && prism::rt::mem_cmp(p + pos, s, sl) == 0) {
            size_t e1 = pos + sl + (pos + sl < len && p[pos + sl] == 's' ? 1 : 0);
            if (e1 == len || is_path_delim(p[e1])) return (e1 == len) ? e1 : e1 + 1;
            size_t e0 = pos + sl;
            if (e0 == len || is_path_delim(p[e0])) return (e0 == len) ? e0 : e0 + 1;
        }
        return 0;
    };
    auto try_opt_u = [&](const char* a, const char* b) noexcept -> size_t {
        const size_t al = prism::rt::c_strlen(a), bl = prism::rt::c_strlen(b);
        if (pos + al <= len && prism::rt::mem_cmp(p + pos, a, al) == 0) {
            size_t q = pos + al;
            if (q < len && p[q] == '_') ++q;
            if (q + bl <= len && prism::rt::mem_cmp(p + q, b, bl) == 0) {
                size_t end = q + bl;
                if (end == len || is_path_delim(p[end])) return (end == len) ? end : end + 1;
            }
        }
        return 0;
    };
    auto try_wstar = [&](const char* stem) noexcept -> size_t {
        size_t slen = prism::rt::c_strlen(stem);
        size_t end = match_alt_word_star(p, len, pos, stem, slen);
        if (end == 0) return 0;
        // Backtrack `\w*` just like Python's regex engine to find the rightmost delimiter or $.
        size_t cur = end;
        while (cur >= pos + slen) {
            if (cur == len || is_path_delim(p[cur])) return (cur == len) ? cur : cur + 1;
            if (cur == pos + slen) break;
            --cur;
            while (cur > pos + slen && p[cur] >= 0x80u && (p[cur] & 0xC0u) == 0x80u) --cur;
        }
        return 0;
    };
    auto try_opt_suf = [&](const char* a, const char* s1, const char* s2) noexcept -> size_t {
        const size_t al = prism::rt::c_strlen(a);
        if (pos + al <= len && prism::rt::mem_cmp(p + pos, a, al) == 0) {
            const char* sufs[2] = {s1, s2};
            for (const char* s : sufs) {
                if (!s) continue;
                const size_t sl = prism::rt::c_strlen(s);
                if (pos + al + sl <= len && prism::rt::mem_cmp(p + pos + al, s, sl) == 0) {
                    size_t end = pos + al + sl;
                    if (end == len || is_path_delim(p[end])) return (end == len) ? end : end + 1;
                }
            }
        }
        return 0;
    };

    size_t r = 0;
    switch (band_idx) {
    case 0: // UNIT
        if ((r = try_opt_suf("grad", "er", "ing"))) return r;
        if ((r = try_opt_suf("scor", "er", "ing"))) return r;
        if ((r = try_opt_s("metric"))) return r;
        if ((r = try_opt_suf("verif", "y", "ier"))) return r;
        if ((r = try_lit("sandbox"))) return r;
        if ((r = try_lit("exec_eval"))) return r;
        if ((r = try_lit("pass_at_k"))) return r;
        if ((r = try_lit("decontaminat"))) return r;
        if ((r = try_lit("canary"))) return r;
        if ((r = try_lit("test_"))) return r;
        if ((r = try_lit("_test.py"))) return r;
        if ((r = try_opt_s("test"))) return r;
        break;
    case 1: // INTEGRATION
        if ((r = try_opt_s("eval"))) return r;
        if ((r = try_opt_s("benchmark"))) return r;
        if ((r = try_lit("harness"))) return r;
        if ((r = try_opt_s("task"))) return r;
        if ((r = try_lit("lm_eval"))) return r;
        if ((r = try_lit("simple_evals"))) return r;
        if ((r = try_lit("swebench"))) return r;
        if ((r = try_lit("swe_bench"))) return r;
        if ((r = try_lit("livecodebench"))) return r;
        if ((r = try_lit("evalplus"))) return r;
        if ((r = try_lit("humaneval"))) return r;
        if ((r = try_lit("mbpp"))) return r;
        if ((r = try_lit("mmlu"))) return r;
        if ((r = try_lit("gsm8k"))) return r;
        if ((r = try_lit("inspect_ai"))) return r;
        break;
    case 2: // TYPES
        if ((r = try_wstar("tokeniz"))) return r;
        if ((r = try_lit("vocab"))) return r;
        if ((r = try_lit("bpe"))) return r;
        if ((r = try_lit("sentencepiece"))) return r;
        if ((r = try_lit("tiktoken"))) return r;
        if ((r = try_wstar("quant"))) return r;
        if ((r = try_lit("gguf"))) return r;
        if ((r = try_opt_s("dtype"))) return r;
        if ((r = try_opt_s("config"))) return r;
        if ((r = try_lit("schema"))) return r;
        if ((r = try_opt_s("type"))) return r;
        break;
    case 3: // MODEL
        if ((r = try_lit("modeling"))) return r;
        if ((r = try_lit("model"))) return r;
        if ((r = try_lit("attention"))) return r;
        if ((r = try_lit("moe"))) return r;
        if ((r = try_lit("rope"))) return r;
        if ((r = try_lit("rotary"))) return r;
        if ((r = try_lit("transformer"))) return r;
        if ((r = try_opt_s("layer"))) return r;
        if ((r = try_lit("mlp"))) return r;
        if ((r = try_lit("swiglu"))) return r;
        if ((r = try_lit("rmsnorm"))) return r;
        if ((r = try_lit("losses"))) return r;
        if ((r = try_lit("loss"))) return r;
        if ((r = try_lit("rlhf"))) return r;
        if ((r = try_lit("dpo"))) return r;
        if ((r = try_lit("grpo"))) return r;
        if ((r = try_lit("ppo"))) return r;
        if ((r = try_lit("sft"))) return r;
        if ((r = try_lit("reward"))) return r;
        if ((r = try_opt_suf("train", "er", "ing"))) return r;
        if ((r = try_lit("train"))) return r;
        if ((r = try_lit("matmul"))) return r;
        if ((r = try_lit("softmax"))) return r;
        if ((r = try_opt_u("flash", "attn"))) return r;
        if ((r = try_lit("layernorm"))) return r;
        if ((r = try_opt_u("cross", "entropy"))) return r;
        break;
    case 4: // CONTRACT
        if ((r = try_opt_s("prompt"))) return r;
        if ((r = try_opt_u("chat", "template"))) return r;
        if ((r = try_opt_s("template"))) return r;
        if ((r = try_opt_u("tool", "call"))) return r;
        if ((r = try_opt_u("tool", "use"))) return r;
        if ((r = try_opt_u("function", "call"))) return r;
        if ((r = try_opt_suf("format", "ter", "ting"))) return r;
        if ((r = try_lit("format"))) return r;
        if ((r = try_lit("protocol"))) return r;
        if ((r = try_lit("openai_api"))) return r;
        if ((r = try_lit("wire"))) return r;
        if ((r = try_lit("codec"))) return r;
        break;
    case 5: // CONTROLLER
        if ((r = try_opt_suf("data", "set", "loader"))) return r;
        if ((r = try_lit("datatrove"))) return r;
        if ((r = try_lit("data"))) return r;
        if ((r = try_lit("dolma"))) return r;
        if ((r = try_lit("pipeline"))) return r;
        if ((r = try_lit("tagger"))) return r;
        if ((r = try_opt_s("filter"))) return r;
        if ((r = try_lit("dedup"))) return r;
        if ((r = try_lit("minhash"))) return r;
        if ((r = try_lit("bloom"))) return r;
        if ((r = try_lit("mixer"))) return r;
        if ((r = try_lit("mixing"))) return r;
        if ((r = try_lit("sampler"))) return r;
        if ((r = try_lit("ingest"))) return r;
        if ((r = try_lit("crawler"))) return r;
        if ((r = try_opt_suf("clean", "er", "ing"))) return r;
        if ((r = try_lit("clean"))) return r;
        if ((r = try_lit("preprocess"))) return r;
        if ((r = try_opt_suf("shard", "er", "ing"))) return r;
        if ((r = try_lit("shard"))) return r;
        if ((r = try_lit("redpajama"))) return r;
        if ((r = try_lit("fineweb"))) return r;
        if ((r = try_lit("stack"))) return r;
        break;
    case 6: { // VIEW
        static constexpr const char* kView[] = {"vision", "visual", "multimodal", "vlm", "image", "video", "audio",
                              "speech", "ocr", "siglip", "clip", "vit", "patch_embed", "projector", "vcot", "render"};
        for (const char* w : kView) {
            if ((r = try_lit(w))) return r;
        }
        break;
    }
    case 7: // INTERACTION
        if ((r = try_lit("agentic"))) return r;
        if ((r = try_opt_s("agent"))) return r;
        if ((r = try_lit("solver"))) return r;
        if ((r = try_opt_u("multi", "turn"))) return r;
        if ((r = try_lit("dialogue"))) return r;
        if ((r = try_lit("dialog"))) return r;
        if ((r = try_lit("conversation"))) return r;
        if ((r = try_lit("environment"))) return r;
        if ((r = try_lit("env"))) return r;
        if ((r = try_lit("trajectory"))) return r;
        if ((r = try_lit("rollout"))) return r;
        if ((r = try_lit("repl"))) return r;
        if ((r = try_lit("browser"))) return r;
        if ((r = try_lit("computer_use"))) return r;
        break;
    case 8: { // ARCH
        static constexpr const char* kArch[] = {"distributed", "parallel", "fsdp", "deepspeed", "megatron", "tensor_parallel",
                              "pipeline_parallel", "expert_parallel", "cuda", "ggml", "backend", "arch",
                              "topology", "allreduce", "nccl"};
        for (const char* w : kArch) {
            if ((r = try_lit(w))) return r;
        }
        if ((r = try_opt_u("kv", "cache"))) return r;
        if ((r = try_opt_u("paged", "attn"))) return r;
        if ((r = try_opt_s("kernel"))) return r;
        break;
    }
    case 9: { // DOMAIN
        static constexpr const char* kDomain[] = {"scaling", "chinchilla", "curriculum", "midtrain", "pretrain",
                              "posttrain", "scheduler", "schedule", "lr_schedule", "abstract", "overview", "theory"};
        for (const char* w : kDomain) {
            if ((r = try_lit(w))) return r;
        }
        if ((r = try_lit("annealing"))) return r;
        if ((r = try_lit("anneal"))) return r;
        break;
    }
    case 10: // PROCESS
        if ((r = try_wstar("licens"))) return r;
        if ((r = try_lit("license"))) return r;
        if ((r = try_lit("pii"))) return r;
        if ((r = try_lit("privacy"))) return r;
        if ((r = try_lit("safety"))) return r;
        if ((r = try_opt_u("red", "team"))) return r;
        if ((r = try_lit("guardrail"))) return r;
        if ((r = try_lit("policy"))) return r;
        if ((r = try_lit("governance"))) return r;
        if ((r = try_lit("ethics"))) return r;
        if ((r = try_lit("datasheet"))) return r;
        if ((r = try_lit("dataset_card"))) return r;
        if ((r = try_lit("model_card"))) return r;
        if ((r = try_lit("security"))) return r;
        if ((r = try_lit("contributing"))) return r;
        if ((r = try_lit("readme"))) return r;
        break;
    case 11: // DEVOPS
        if ((r = try_lit("checkpoint"))) return r;
        if ((r = try_lit("ckpt"))) return r;
        if ((r = try_wstar("reproduc"))) return r;
        if ((r = try_lit("dockerfile"))) return r;
        if ((r = try_lit("docker"))) return r;
        if ((r = try_lit("slurm"))) return r;
        if ((r = try_lit("k8s"))) return r;
        if ((r = try_lit("helm"))) return r;
        if ((r = try_lit("ci"))) return r;
        if ((r = try_lit("github"))) return r;
        if ((r = try_lit("workflow"))) return r;
        if ((r = try_lit("makefile"))) return r;
        if ((r = try_lit("cmake"))) return r;
        if ((r = try_lit("setup"))) return r;
        if ((r = try_lit("pyproject"))) return r;
        if ((r = try_opt_s("script"))) return r;
        if ((r = try_lit("infra"))) return r;
        if ((r = try_lit("cluster"))) return r;
        if ((r = try_lit("deploy"))) return r;
        break;
    default:
        break;
    }
    return 0;
}

inline uint16_t path_first_byte_mask(uint8_t c) noexcept {
    switch (c) {
    case 'a': return (1u<<3)|(1u<<6)|(1u<<7)|(1u<<8)|(1u<<9);
    case 'b': return (1u<<1)|(1u<<2)|(1u<<5)|(1u<<7)|(1u<<8);
    case 'c': return (1u<<0)|(1u<<2)|(1u<<3)|(1u<<4)|(1u<<5)|(1u<<6)|(1u<<7)|(1u<<8)|(1u<<9)|(1u<<10)|(1u<<11);
    case 'd': return (1u<<0)|(1u<<2)|(1u<<3)|(1u<<5)|(1u<<7)|(1u<<8)|(1u<<10)|(1u<<11);
    case 'e': return (1u<<0)|(1u<<1)|(1u<<7)|(1u<<8)|(1u<<10);
    case 'f': return (1u<<3)|(1u<<4)|(1u<<5)|(1u<<8);
    case 'g': return (1u<<0)|(1u<<1)|(1u<<2)|(1u<<3)|(1u<<8)|(1u<<10)|(1u<<11);
    case 'h': return (1u<<1)|(1u<<11);
    case 'i': return (1u<<1)|(1u<<5)|(1u<<6)|(1u<<11);
    case 'k': return (1u<<8)|(1u<<11);
    case 'l': return (1u<<1)|(1u<<3)|(1u<<9)|(1u<<10);
    case 'm': return (1u<<0)|(1u<<1)|(1u<<3)|(1u<<5)|(1u<<6)|(1u<<7)|(1u<<8)|(1u<<9)|(1u<<10)|(1u<<11);
    case 'n': return (1u<<8);
    case 'o': return (1u<<4)|(1u<<6)|(1u<<9);
    case 'p': return (1u<<0)|(1u<<3)|(1u<<4)|(1u<<5)|(1u<<6)|(1u<<8)|(1u<<9)|(1u<<10)|(1u<<11);
    case 'q': return (1u<<2);
    case 'r': return (1u<<3)|(1u<<5)|(1u<<6)|(1u<<7)|(1u<<10)|(1u<<11);
    case 's': return (1u<<0)|(1u<<1)|(1u<<2)|(1u<<3)|(1u<<5)|(1u<<6)|(1u<<7)|(1u<<9)|(1u<<10)|(1u<<11);
    case 't': return (1u<<0)|(1u<<1)|(1u<<2)|(1u<<3)|(1u<<4)|(1u<<5)|(1u<<7)|(1u<<8)|(1u<<9);
    case 'v': return (1u<<0)|(1u<<2)|(1u<<6);
    case 'w': return (1u<<4)|(1u<<11);
    case '_': return (1u<<0);
    default: return 0u;
    }
}

struct PathSegEntry {
    const char* seg;
    uint8_t len;
    uint8_t band_idx;
};

static constexpr PathSegEntry kPathFirstSegs[] = {
    // Band 0 (UNIT)
    {"grader", 6, 0}, {"grading", 7, 0}, {"scorer", 6, 0}, {"scoring", 7, 0},
    {"metric", 6, 0}, {"metrics", 7, 0}, {"verify", 6, 0}, {"verifier", 8, 0},
    {"sandbox", 7, 0}, {"exec", 4, 0}, {"pass", 4, 0}, {"decontaminat", 12, 0},
    {"canary", 6, 0}, {"test", 4, 0}, {"tests", 5, 0},
    // Band 1 (INTEGRATION)
    {"eval", 4, 1}, {"evals", 5, 1}, {"benchmark", 9, 1}, {"benchmarks", 10, 1},
    {"harness", 7, 1}, {"task", 4, 1}, {"tasks", 5, 1}, {"lm", 2, 1},
    {"simple", 6, 1}, {"swebench", 8, 1}, {"swe", 3, 1}, {"livecodebench", 13, 1},
    {"evalplus", 8, 1}, {"humaneval", 9, 1}, {"mbpp", 4, 1}, {"mmlu", 4, 1},
    {"gsm8k", 5, 1}, {"inspect", 7, 1},
    // Band 2 (TYPES) -- tokeniz\w*, quant\w* handled by prefix guard
    {"vocab", 5, 2}, {"bpe", 3, 2}, {"sentencepiece", 13, 2}, {"tiktoken", 8, 2},
    {"gguf", 4, 2}, {"dtype", 5, 2}, {"dtypes", 6, 2}, {"config", 6, 2},
    {"configs", 7, 2}, {"schema", 6, 2}, {"type", 4, 2}, {"types", 5, 2},
    // Band 3 (MODEL)
    {"modeling", 8, 3}, {"model", 5, 3}, {"attention", 9, 3}, {"moe", 3, 3},
    {"rope", 4, 3}, {"rotary", 6, 3}, {"transformer", 11, 3}, {"layer", 5, 3},
    {"layers", 6, 3}, {"mlp", 3, 3}, {"swiglu", 6, 3}, {"rmsnorm", 7, 3},
    {"losses", 6, 3}, {"loss", 4, 3}, {"rlhf", 4, 3}, {"dpo", 3, 3},
    {"grpo", 4, 3}, {"ppo", 3, 3}, {"sft", 3, 3}, {"reward", 6, 3},
    {"trainer", 7, 3}, {"training", 8, 3}, {"train", 5, 3}, {"matmul", 6, 3},
    {"softmax", 7, 3}, {"flashattn", 9, 3}, {"flash", 5, 3}, {"layernorm", 9, 3},
    {"crossentropy", 12, 3}, {"cross", 5, 3},
    // Band 4 (CONTRACT)
    {"prompt", 6, 4}, {"prompts", 7, 4}, {"chattemplate", 12, 4}, {"chat", 4, 4},
    {"template", 8, 4}, {"templates", 9, 4}, {"toolcall", 8, 4}, {"tooluse", 7, 4},
    {"tool", 4, 4}, {"functioncall", 12, 4}, {"function", 8, 4}, {"formatter", 9, 4},
    {"formatting", 10, 4}, {"format", 6, 4}, {"protocol", 8, 4}, {"openai", 6, 4},
    {"wire", 4, 4}, {"codec", 5, 4},
    // Band 5 (CONTROLLER)
    {"dataset", 7, 5}, {"dataloader", 10, 5}, {"datatrove", 9, 5}, {"data", 4, 5},
    {"dolma", 5, 5}, {"pipeline", 8, 5}, {"tagger", 6, 5}, {"filter", 6, 5},
    {"filters", 7, 5}, {"dedup", 5, 5}, {"minhash", 7, 5}, {"bloom", 5, 5},
    {"mixer", 5, 5}, {"mixing", 6, 5}, {"sampler", 7, 5}, {"ingest", 6, 5},
    {"crawler", 7, 5}, {"cleaner", 7, 5}, {"cleaning", 8, 5}, {"clean", 5, 5},
    {"preprocess", 10, 5}, {"sharder", 7, 5}, {"sharding", 8, 5}, {"shard", 5, 5},
    {"redpajama", 9, 5}, {"fineweb", 7, 5}, {"stack", 5, 5},
    // Band 6 (VIEW)
    {"vision", 6, 6}, {"visual", 6, 6}, {"multimodal", 10, 6}, {"vlm", 3, 6},
    {"image", 5, 6}, {"video", 5, 6}, {"audio", 5, 6}, {"speech", 6, 6},
    {"ocr", 3, 6}, {"siglip", 6, 6}, {"clip", 4, 6}, {"vit", 3, 6},
    {"patch", 5, 6}, {"projector", 9, 6}, {"vcot", 4, 6}, {"render", 6, 6},
    // Band 7 (INTERACTION)
    {"agentic", 7, 7}, {"agent", 5, 7}, {"agents", 6, 7}, {"solver", 6, 7},
    {"multiturn", 9, 7}, {"multi", 5, 7}, {"dialogue", 8, 7}, {"dialog", 6, 7},
    {"conversation", 12, 7}, {"environment", 11, 7}, {"env", 3, 7}, {"trajectory", 10, 7},
    {"rollout", 7, 7}, {"repl", 4, 7}, {"browser", 7, 7}, {"computer", 8, 7},
    // Band 8 (ARCH)
    {"distributed", 11, 8}, {"parallel", 8, 8}, {"fsdp", 4, 8}, {"deepspeed", 9, 8},
    {"megatron", 8, 8}, {"tensor", 6, 8}, {"pipeline", 8, 8}, {"expert", 6, 8},
    {"cuda", 4, 8}, {"ggml", 4, 8}, {"backend", 7, 8}, {"arch", 4, 8},
    {"topology", 8, 8}, {"allreduce", 9, 8}, {"nccl", 4, 8}, {"kvcache", 7, 8},
    {"kv", 2, 8}, {"pagedattn", 9, 8}, {"paged", 5, 8}, {"kernel", 6, 8}, {"kernels", 7, 8},
    // Band 9 (DOMAIN)
    {"scaling", 7, 9}, {"chinchilla", 10, 9}, {"curriculum", 10, 9}, {"midtrain", 8, 9},
    {"pretrain", 8, 9}, {"posttrain", 9, 9}, {"scheduler", 9, 9}, {"schedule", 8, 9},
    {"lr", 2, 9}, {"abstract", 8, 9}, {"overview", 8, 9}, {"theory", 6, 9},
    {"annealing", 9, 9}, {"anneal", 6, 9},
    // Band 10 (PROCESS) -- licens\w* handled by prefix guard
    {"license", 7, 10}, {"pii", 3, 10}, {"privacy", 7, 10}, {"safety", 6, 10},
    {"redteam", 7, 10}, {"red", 3, 10}, {"guardrail", 9, 10}, {"policy", 6, 10},
    {"governance", 10, 10}, {"ethics", 6, 10}, {"datasheet", 9, 10}, {"dataset", 7, 10},
    {"model", 5, 10}, {"security", 8, 10}, {"contributing", 12, 10}, {"readme", 6, 10},
    // Band 11 (DEVOPS) -- reproduc\w* handled by prefix guard
    {"checkpoint", 10, 11}, {"ckpt", 4, 11}, {"dockerfile", 10, 11}, {"docker", 6, 11},
    {"slurm", 5, 11}, {"k8s", 3, 11}, {"helm", 4, 11}, {"ci", 2, 11},
    {"github", 6, 11}, {"workflow", 8, 11}, {"makefile", 8, 11}, {"cmake", 5, 11},
    {"setup", 5, 11}, {"pyproject", 9, 11}, {"script", 6, 11}, {"scripts", 7, 11},
    {"infra", 5, 11}, {"cluster", 7, 11}, {"deploy", 6, 11},
};

struct PathSegSlot {
    uint32_t hash;
    uint16_t mask;
    uint16_t entry_idx; // index into kPathFirstSegs
    uint8_t len;        // 0 = empty
};

static constexpr size_t kPathSegTblSize = 512u;
static constexpr size_t kPathSegTblMask = kPathSegTblSize - 1u;

struct PathSegHashTable {
    PathSegSlot slots[kPathSegTblSize]{};
};

constexpr bool cstr_eq_len(const char* a, const char* b, size_t n) noexcept {
    for (size_t i = 0; i < n; ++i) {
        if (a[i] != b[i]) return false;
    }
    return true;
}

static constexpr PathSegHashTable kPathSegTbl = []() constexpr {
    PathSegHashTable tbl{};
    constexpr size_t kN = sizeof(kPathFirstSegs) / sizeof(kPathFirstSegs[0]);
    for (size_t i = 0; i < kN; ++i) {
        const auto& e = kPathFirstSegs[i];
        uint32_t h = fnv1a_32_cstr(e.seg, e.len);
        size_t slot = static_cast<size_t>(h) & kPathSegTblMask;
        bool merged = false;
        while (tbl.slots[slot].len != 0u) {
            auto& s = tbl.slots[slot];
            if (s.hash == h && s.len == e.len && cstr_eq_len(kPathFirstSegs[s.entry_idx].seg, e.seg, e.len)) {
                s.mask |= static_cast<uint16_t>(1u << e.band_idx);
                merged = true;
                break;
            }
            slot = (slot + 1u) & kPathSegTblMask;
        }
        if (!merged) {
            tbl.slots[slot] = PathSegSlot{h, static_cast<uint16_t>(1u << e.band_idx), static_cast<uint16_t>(i), e.len};
        }
    }
    return tbl;
}();

static_assert([]() constexpr {
    constexpr size_t kN = sizeof(kPathFirstSegs) / sizeof(kPathFirstSegs[0]);
    for (size_t i = 0; i < kN; ++i) {
        const auto& e = kPathFirstSegs[i];
        if (e.len < 2u || e.len > 13u) return false;
        uint32_t h = fnv1a_32_cstr(e.seg, e.len);
        size_t slot = static_cast<size_t>(h) & kPathSegTblMask;
        bool ok = false;
        while (kPathSegTbl.slots[slot].len != 0u) {
            const auto& s = kPathSegTbl.slots[slot];
            if (s.hash == h && s.len == e.len && cstr_eq_len(kPathFirstSegs[s.entry_idx].seg, e.seg, e.len)) {
                ok = (s.mask & (1u << e.band_idx)) != 0u;
                break;
            }
            slot = (slot + 1u) & kPathSegTblMask;
        }
        if (!ok) return false;
    }
    return true;
}(), "kPathSegTbl compile-time verification failed");

inline uint16_t lookup_path_seg_mask(const uint8_t* p, size_t len, uint32_t h) noexcept {
    uint16_t m = 0u;
    if (len >= 2u && len <= 13u) {
        size_t slot = static_cast<size_t>(h) & kPathSegTblMask;
        while (true) {
            const PathSegSlot& s = kPathSegTbl.slots[slot];
            if (s.len == 0u) break;
            if (s.hash == h && s.len == len &&
                prism::rt::mem_cmp(kPathFirstSegs[s.entry_idx].seg, p, len) == 0) {
                m = s.mask;
                break;
            }
            slot = (slot + 1u) & kPathSegTblMask;
        }
    }
    if (len >= 5u) {
        const uint8_t c0 = p[0];
        if (c0 == 'q' && prism::rt::mem_cmp(p, "quant", 5) == 0) m |= (1u << 2);
        else if (c0 == 'l' && len >= 6u && prism::rt::mem_cmp(p, "licens", 6) == 0) m |= (1u << 10);
        else if (c0 == 't' && len >= 7u && prism::rt::mem_cmp(p, "tokeniz", 7) == 0) m |= (1u << 2);
        else if (c0 == 'r' && len >= 8u && prism::rt::mem_cmp(p, "reproduc", 8) == 0) m |= (1u << 11);
    }
    return m;
}

inline int ctz16(uint16_t m) noexcept {
#if defined(__GNUC__) || defined(__clang__)
    return __builtin_ctz(static_cast<unsigned int>(m));
#else
    int i = 0;
    while ((m & 1u) == 0u) { m = static_cast<uint16_t>(m >> 1u); ++i; }
    return i;
#endif
}

inline void count_all_path_hits(ByteSpan folded, uint32_t out_hits[12]) noexcept {
    prism::rt::mem_set(out_hits, 0, 12u * sizeof(uint32_t));
    if (folded.len == 0) return;
    const uint8_t* p = folded.ptr;
    const size_t n = folded.len;
    size_t next_pos[12] = {0};

    auto eval_seg = [&](size_t pos_check, size_t inner, size_t seg_len, uint32_t h) noexcept {
        uint16_t m = 0u;
        if (seg_len == 0u) {
            if (inner < n && p[inner] == '_') m = (1u << 0);
        } else {
            m = lookup_path_seg_mask(p + inner, seg_len, h);
        }
        while (m) {
            int idx = ctz16(m);
            m &= static_cast<uint16_t>(m - 1u);
            if (pos_check < next_pos[idx]) continue;
            size_t end = match_path_inner(p, n, inner, idx);
            if (end > inner) {
                ++out_hits[idx];
                next_pos[idx] = end;
            }
        }
    };

    size_t seg_start = 0u;
    uint32_t h = 2166136261u;
    for (size_t i = 0u; i <= n; ++i) {
        if (i == n || is_path_delim(p[i])) {
            size_t seg_len = i - seg_start;
            if (seg_start < n) {
                size_t pos_check = (seg_start > 1u) ? (seg_start - 1u) : 0u;
                eval_seg(pos_check, seg_start, seg_len, h);
            }
            seg_start = i + 1u;
            h = 2166136261u;
        } else {
            h = (h ^ p[i]) * 16777619u;
        }
    }
}

inline uint32_t count_path_hits(ByteSpan folded, int band_idx) noexcept {
    uint32_t hits = 0;
    size_t pos = 0;
    while (pos < folded.len) {
        size_t inner = pos;
        if (pos == 0) {
            size_t end = match_path_inner(folded.ptr, folded.len, 0, band_idx);
            if (end > 0) { ++hits; pos = end; continue; }
            if (is_path_delim(folded.ptr[0])) {
                end = match_path_inner(folded.ptr, folded.len, 1, band_idx);
                if (end > 1) { ++hits; pos = end; continue; }
            }
            ++pos;
            continue;
        }
        if (is_path_delim(folded.ptr[pos])) {
            inner = pos + 1;
            size_t end = match_path_inner(folded.ptr, folded.len, inner, band_idx);
            if (end > inner) {
                ++hits;
                pos = end;
                continue;
            }
        }
        ++pos;
    }
    return hits;
}

struct LlmBandScratch {
    Buf<uint8_t> p_norm;
    Buf<uint8_t> p_fold;
    Buf<uint8_t> t_fold;
    Buf<uint8_t> low;
    Buf<uint8_t> vh;
    Buf<uint8_t> prev_path;
    bool has_prev_path = false;
    uint32_t prev_path_hits[12]{};
};

inline PrismStatus infer_llm_band_one_scratch(
    ByteSpan path,
    ByteSpan src,
    ByteSpan title,
    ByteSpan vertex_hint,
    LlmBandScratch& sc,
    uint8_t* out_band_id,
    const uint32_t* precomputed_src_cc = nullptr
) noexcept {
    if (!out_band_id) return PRISM_ERR_INVALID_ARG;
    if (path.len > 0 && !path.ptr) return PRISM_ERR_INVALID_ARG;
    if (vertex_hint.len > 0 && !vertex_hint.ptr) return PRISM_ERR_INVALID_ARG;
    const uint32_t* ph_ptr = nullptr;
    if (sc.has_prev_path && path == ByteSpan{sc.prev_path.data, sc.prev_path.len}) {
        ph_ptr = sc.prev_path_hits;
    } else {
        sc.has_prev_path = false;
        sc.p_norm.clear();
        if (!sc.p_norm.reserve(path.len)) return PRISM_ERR_NOMEM;
        for (size_t i = 0; i < path.len; ++i) {
            sc.p_norm.data[i] = (path.ptr[i] == '\\') ? '/' : path.ptr[i];
        }
        sc.p_norm.len = path.len;
        if (!fold_utf8(ByteSpan{sc.p_norm.data, sc.p_norm.len}, sc.p_fold)) return PRISM_ERR_NOMEM;
        count_all_path_hits(ByteSpan{sc.p_fold.data, sc.p_fold.len}, sc.prev_path_hits);
        sc.prev_path.clear();
        if (path.len > 0) {
            if (!sc.prev_path.reserve(path.len)) return PRISM_ERR_NOMEM;
            prism::rt::mem_copy(sc.prev_path.data, path.ptr, path.len);
            sc.prev_path.len = path.len;
        }
        sc.has_prev_path = true;
        ph_ptr = sc.prev_path_hits;
    }

    const bool has_title = title.len > 0;
    const uint32_t path_w = has_title ? 2u : 4u;
    const uint32_t path_cap = has_title ? 2u : 3u;
    const uint32_t title_w = has_title ? 5u : 3u;

    uint32_t scores[12] = {0};
    for (int idx = 0; idx < 12; ++idx) {
        uint32_t ph = ph_ptr[idx];
        if (ph > 0) scores[idx] += path_w * (ph > path_cap ? path_cap : ph);
    }

    if (has_title) {
        if (!title.ptr) return PRISM_ERR_INVALID_ARG;
        if (!fold_utf8(title, sc.t_fold)) return PRISM_ERR_NOMEM;
        ByteSpan tf{sc.t_fold.data, sc.t_fold.len};
        uint32_t tc[12] = {0};
        count_llm_content_hits_folded(tf, tc);
        uint32_t tp[12] = {0};
        count_all_path_hits(tf, tp);
        for (int idx = 0; idx < 12; ++idx) {
            uint32_t th = tc[idx] + tp[idx];
            if (th > 0) scores[idx] += title_w * (th > 3u ? 3u : th);
        }
    }

    if (precomputed_src_cc != nullptr) {
        for (int idx = 0; idx < 12; ++idx) {
            uint32_t c = precomputed_src_cc[idx];
            if (c > 0) scores[idx] += (c > 6u ? 6u : c);
        }
    } else if (src.len > 0) {
        uint32_t cc[12] = {0};
        PrismStatus st = count_llm_content_hits_scratch(src, cc, 3500u, sc.low);
        if (st != PRISM_OK) return st;
        for (int idx = 0; idx < 12; ++idx) {
            if (cc[idx] > 0) scores[idx] += (cc[idx] > 6u ? 6u : cc[idx]);
        }
    }

    uint32_t best = 0;
    for (int idx = 0; idx < 12; ++idx) {
        if (scores[idx] > best) best = scores[idx];
    }
    if (best == 0) {
        if (vertex_hint.len == 0) {
            *out_band_id = PRISM_BAND_MODEL;
            return PRISM_OK;
        }
        // UTF-8 code-point aware trim + plain lowercase (NO _RE_ICASE_NONASCII_TRANS;
        // matches Python `vertex_hint.strip().lower() in ("eval", "dataset")`).
        sc.vh.clear();
        if (!sc.vh.reserve(vertex_hint.len + 4u)) return PRISM_ERR_NOMEM;
        size_t pos = 0;
        while (pos < vertex_hint.len) {
            const uint8_t b = vertex_hint.ptr[pos];
            if (b < 0x80u) {
                if (!sc.vh.push(prism::ds::ascii_lower(b))) return PRISM_ERR_NOMEM;
                ++pos;
            } else {
                uint32_t cp = prism::ds::utf8_next(vertex_hint.ptr, vertex_hint.len, pos);
                if (!prism::ds::utf8_append(sc.vh, cp)) return PRISM_ERR_NOMEM;
            }
        }
        size_t s = 0;
        while (s < sc.vh.len) {
            size_t next = s;
            uint32_t cp = (sc.vh.data[s] < 0x80u) ? (next = s + 1, sc.vh.data[s])
                                                  : prism::ds::utf8_next(sc.vh.data, sc.vh.len, next);
            if (prism::ds::is_py_space(cp)) s = next;
            else break;
        }
        size_t e = sc.vh.len;
        while (e > s) {
            size_t st = e - 1;
            if (sc.vh.data[st] >= 0x80u) {
                while (st > s && (sc.vh.data[st] & 0xC0u) == 0x80u) --st;
            }
            size_t tmp = st;
            uint32_t cp = (sc.vh.data[st] < 0x80u) ? (tmp = st + 1, sc.vh.data[st])
                                                   : prism::ds::utf8_next(sc.vh.data, e, tmp);
            if (tmp == e && prism::ds::is_py_space(cp)) e = st;
            else break;
        }
        ByteSpan vhs{sc.vh.data + s, e - s};
        if (vhs == prism::ds::cspan("eval")) { *out_band_id = PRISM_BAND_INTEGRATION; return PRISM_OK; }
        if (vhs == prism::ds::cspan("dataset")) { *out_band_id = PRISM_BAND_CONTROLLER; return PRISM_OK; }
        *out_band_id = PRISM_BAND_MODEL;
        return PRISM_OK;
    }

    for (uint8_t idx : prism::llm_data::kTiebreakIndices) {
        if (scores[idx] == best) {
            *out_band_id = prism::llm_data::kRuleIdxToSeBand[idx];
            return PRISM_OK;
        }
    }
    *out_band_id = PRISM_BAND_MODEL;
    return PRISM_OK;
}

inline PrismStatus infer_llm_band_one(
    ByteSpan path,
    ByteSpan src,
    ByteSpan title,
    ByteSpan vertex_hint,
    uint8_t* out_band_id
) noexcept {
    LlmBandScratch sc;
    return infer_llm_band_one_scratch(path, src, title, vertex_hint, sc, out_band_id);
}

} // namespace prism::llm

#endif // PRISM_NATIVE_KERNELS_LLM_BAND_HPP
