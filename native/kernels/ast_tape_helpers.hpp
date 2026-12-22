// Zero-STL, zero-exception Flat SoA Python AST Tape validation & navigation helpers.
#ifndef PRISM_NATIVE_KERNELS_AST_TAPE_HELPERS_HPP
#define PRISM_NATIVE_KERNELS_AST_TAPE_HELPERS_HPP

#include "ast_tape.h"
#include "common_ds.hpp"
#include "unicode_alpha.hpp"
#include "unicode_extra.hpp"
#include "skeleton_leaf.hpp"

namespace prism::ast_ir {

using prism::ds::Buf;
using prism::ds::ByteSpan;
using prism::ds::SpanMap;

inline bool is_py_alpha_cp(uint32_t cp) noexcept {
    if (cp < 0x80u) return prism::ds::is_ascii_alpha(static_cast<uint8_t>(cp));
    constexpr size_t kN = sizeof(prism::unicode_data::kPyIsAlphaRanges) / sizeof(prism::unicode_data::kPyIsAlphaRanges[0]);
    return prism::unicode_data::cp_in_ranges(prism::unicode_data::kPyIsAlphaRanges, kN, cp);
}

inline int py_regex_digit_value(uint32_t cp) noexcept {
    if (cp < 0x80u) return prism::ds::is_ascii_digit(static_cast<uint8_t>(cp)) ? static_cast<int>(cp - '0') : -1;
    constexpr size_t kN = sizeof(prism::unicode_data::kPyRegexDigitRanges) / sizeof(prism::unicode_data::kPyRegexDigitRanges[0]);
    const auto* arr = prism::unicode_data::kPyRegexDigitRanges;
    size_t lo = 0, hi = kN;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2u;
        if (cp < arr[mid].lo) hi = mid;
        else if (cp > arr[mid].hi) lo = mid + 1u;
        else return static_cast<int>((cp - arr[mid].lo) % 10u);
    }
    return -1;
}

inline bool is_py_regex_digit_cp(uint32_t cp) noexcept {
    return py_regex_digit_value(cp) >= 0;
}

inline bool is_py_nonprintable_cp(uint32_t cp) noexcept {
    if (cp < 0x80u) return cp < 0x20u || cp == 0x7Fu;
    constexpr size_t kN = sizeof(prism::unicode_data::kPyNonPrintableRanges) / sizeof(prism::unicode_data::kPyNonPrintableRanges[0]);
    return prism::unicode_data::cp_in_ranges(prism::unicode_data::kPyNonPrintableRanges, kN, cp);
}

// Lowercase matching Python str.lower() for ASCII keyword/hint checks (does NOT fold ſ/ı).
inline uint32_t lower_cp_for_ascii(uint32_t cp) noexcept {
    if (cp >= 'A' && cp <= 'Z') return cp + 32u;
    if (cp == 0x212Au) return 'k'; // Kelvin sign K -> k
    if (cp == 0x0130u) return 'i'; // İ -> i + U+0307 (prefix 'i' handles ASCII hints)
    return cp;
}

inline bool str_append_bytes(Buf<uint8_t>& buf, const uint8_t* p, size_t n) noexcept {
    if (n == 0) return true;
    size_t old = buf.len;
    if (old > size_t(-1) - n) return false;
    if (!buf.reserve(old + n)) return false;
    prism::rt::mem_copy(buf.data + old, p, n);
    buf.len = old + n;
    return true;
}

inline bool str_append_span(Buf<uint8_t>& buf, ByteSpan s) noexcept {
    return str_append_bytes(buf, s.ptr, s.len);
}

inline bool str_append_cstr(Buf<uint8_t>& buf, const char* s) noexcept {
    return str_append_bytes(buf, reinterpret_cast<const uint8_t*>(s), prism::rt::c_strlen(s));
}

inline bool str_append_char(Buf<uint8_t>& buf, char c) noexcept {
    return buf.push(static_cast<uint8_t>(c));
}

inline bool str_append_u32_dec(Buf<uint8_t>& buf, uint32_t v) noexcept {
    char tmp[16];
    size_t pos = 0;
    if (v == 0) {
        return buf.push('0');
    }
    while (v > 0 && pos < sizeof(tmp)) {
        tmp[pos++] = static_cast<char>('0' + (v % 10u));
        v /= 10u;
    }
    for (size_t i = pos; i > 0; --i) {
        if (!buf.push(static_cast<uint8_t>(tmp[i - 1u]))) return false;
    }
    return true;
}

// Python-style repr() for a string literal (single/double quotes, basic escapes).
inline bool str_append_py_repr(Buf<uint8_t>& buf, ByteSpan s) noexcept {
    bool has_single = false, has_double = false;
    for (size_t i = 0; i < s.len; ++i) {
        if (s.ptr[i] == '\'') has_single = true;
        else if (s.ptr[i] == '"') has_double = true;
    }
    char q = (has_single && !has_double) ? '"' : '\'';
    if (!buf.push(static_cast<uint8_t>(q))) return false;
    size_t pos = 0;
    static const char kHex[] = "0123456789abcdef";
    while (pos < s.len) {
        uint8_t b0 = s.ptr[pos];
        if (b0 < 0x80u) {
            ++pos;
            if (b0 == '\\') {
                if (!str_append_cstr(buf, "\\\\")) return false;
            } else if (b0 == '\n') {
                if (!str_append_cstr(buf, "\\n")) return false;
            } else if (b0 == '\r') {
                if (!str_append_cstr(buf, "\\r")) return false;
            } else if (b0 == '\t') {
                if (!str_append_cstr(buf, "\\t")) return false;
            } else if (b0 == static_cast<uint8_t>(q)) {
                if (!buf.push('\\') || !buf.push(b0)) return false;
            } else if (b0 < 0x20u || b0 == 0x7Fu) {
                char esc[4] = {'\\', 'x', kHex[(b0 >> 4) & 0xFu], kHex[b0 & 0xFu]};
                if (!str_append_bytes(buf, reinterpret_cast<const uint8_t*>(esc), 4)) return false;
            } else {
                if (!buf.push(b0)) return false;
            }
        } else {
            size_t start = pos;
            uint32_t cp = prism::ds::utf8_next(s.ptr, s.len, pos);
            if (cp == 0xFFFDu && pos - start == 1u) {
                char esc[4] = {'\\', 'x', kHex[(b0 >> 4) & 0xFu], kHex[b0 & 0xFu]};
                if (!str_append_bytes(buf, reinterpret_cast<const uint8_t*>(esc), 4)) return false;
            } else if (is_py_nonprintable_cp(cp)) {
                if (cp <= 0xFFu) {
                    char esc[4] = {'\\', 'x', kHex[(cp >> 4) & 0xFu], kHex[cp & 0xFu]};
                    if (!str_append_bytes(buf, reinterpret_cast<const uint8_t*>(esc), 4)) return false;
                } else if (cp <= 0xFFFFu) {
                    char esc[6] = {
                        '\\', 'u',
                        kHex[(cp >> 12) & 0xFu], kHex[(cp >> 8) & 0xFu],
                        kHex[(cp >> 4) & 0xFu], kHex[cp & 0xFu]
                    };
                    if (!str_append_bytes(buf, reinterpret_cast<const uint8_t*>(esc), 6)) return false;
                } else {
                    char esc[10] = {
                        '\\', 'U',
                        kHex[(cp >> 28) & 0xFu], kHex[(cp >> 24) & 0xFu],
                        kHex[(cp >> 20) & 0xFu], kHex[(cp >> 16) & 0xFu],
                        kHex[(cp >> 12) & 0xFu], kHex[(cp >> 8) & 0xFu],
                        kHex[(cp >> 4) & 0xFu], kHex[cp & 0xFu]
                    };
                    if (!str_append_bytes(buf, reinterpret_cast<const uint8_t*>(esc), 10)) return false;
                }
            } else {
                if (!str_append_bytes(buf, s.ptr + start, pos - start)) return false;
            }
        }
    }
    return buf.push(static_cast<uint8_t>(q));
}

inline bool str_append_str_pool(Buf<uint8_t>& pool, ByteSpan s, uint32_t* out_off, uint32_t* out_len) noexcept {
    if (pool.len > 0xFFFFFFFFu || s.len > 0xFFFFFFFFu || pool.len + s.len > 0xFFFFFFFFu) {
        return false;
    }
    *out_off = static_cast<uint32_t>(pool.len);
    *out_len = static_cast<uint32_t>(s.len);
    return str_append_span(pool, s);
}

inline bool span_eq_cstr(ByteSpan s, const char* c) noexcept {
    size_t clen = prism::rt::c_strlen(c);
    return s.len == clen && (clen == 0 || prism::rt::mem_cmp(s.ptr, c, clen) == 0);
}

inline bool span_contains_ci_ascii(ByteSpan hay, const char* needle_lower, bool* out_oom = nullptr) noexcept {
    size_t nlen = prism::rt::c_strlen(needle_lower);
    if (nlen == 0) return true;
    if (hay.len < nlen) return false;
    // Fast ASCII path
    if (prism::ds::is_all_ascii(hay.ptr, hay.len)) {
        for (size_t i = 0; i + nlen <= hay.len; ++i) {
            bool ok = true;
            for (size_t j = 0; j < nlen; ++j) {
                if (prism::ds::ascii_lower(hay.ptr[i + j]) != static_cast<uint8_t>(needle_lower[j])) {
                    ok = false;
                    break;
                }
            }
            if (ok) return true;
        }
        return false;
    }
    // Unicode fallback (handles İ -> 'i' + combining dot; wait: combining dot breaks "zip" if inside,
    // handle exact lower_cp_for_ascii sequence matching).
    Buf<uint8_t> folded;
    size_t pos = 0;
    while (pos < hay.len) {
        uint32_t cp = prism::ds::utf8_next(hay.ptr, hay.len, pos);
        if (cp == 0x0130u) {
            if (!folded.push('i') || !folded.push(0xCCu) || !folded.push(0x87u)) {
                if (out_oom) *out_oom = true;
                return false;
            }
        } else {
            uint32_t lo = lower_cp_for_ascii(cp);
            if (!prism::ds::utf8_append(folded, lo)) {
                if (out_oom) *out_oom = true;
                return false;
            }
        }
    }
    return ByteSpan{folded.data, folded.len}.contains(needle_lower, nlen);
}

// ---------------- Compact integer set / hash map (uint32_t keys) ----------------

struct U32Set {
    uint32_t* keys = nullptr;
    uint8_t* used = nullptr;
    size_t cap = 0;
    size_t mask = 0;
    size_t count = 0;

    U32Set() noexcept = default;
    ~U32Set() noexcept { reset(); }
    U32Set(const U32Set&) = delete;
    U32Set& operator=(const U32Set&) = delete;
    U32Set(U32Set&& o) noexcept : keys(o.keys), used(o.used), cap(o.cap), mask(o.mask), count(o.count) {
        o.keys = nullptr; o.used = nullptr; o.cap = 0; o.mask = 0; o.count = 0;
    }
    U32Set& operator=(U32Set&& o) noexcept {
        if (this != &o) {
            reset();
            keys = o.keys; used = o.used; cap = o.cap; mask = o.mask; count = o.count;
            o.keys = nullptr; o.used = nullptr; o.cap = 0; o.mask = 0; o.count = 0;
        }
        return *this;
    }

    void reset() noexcept {
        if (keys) prism::rt::free_bytes(keys);
        if (used) prism::rt::free_bytes(used);
        keys = nullptr; used = nullptr; cap = 0; mask = 0; count = 0;
    }

    void clear() noexcept {
        if (used && cap) prism::rt::mem_set(used, 0, cap);
        count = 0;
    }

    static uint64_t hash_u32(uint32_t k) noexcept {
        uint64_t x = k;
        x = ((x >> 16) ^ x) * 0x45d9f3bull;
        x = ((x >> 16) ^ x) * 0x45d9f3bull;
        x = (x >> 16) ^ x;
        return x;
    }

    bool init(size_t want = 32u) noexcept {
        reset();
        size_t c = 16u;
        while (c < want) {
            if (c > (size_t(-1) / 2u)) return false;
            c *= 2u;
        }
        if (c > (size_t(-1) / sizeof(uint32_t))) return false;
        keys = static_cast<uint32_t*>(prism::rt::alloc_bytes(c * sizeof(uint32_t)));
        used = static_cast<uint8_t*>(prism::rt::alloc_bytes(c));
        if (!keys || !used) { reset(); return false; }
        prism::rt::mem_set(used, 0, c);
        cap = c; mask = c - 1u; count = 0;
        return true;
    }

    bool grow() noexcept {
        size_t ncap = cap * 2u;
        if (ncap <= cap || ncap > (size_t(-1) / sizeof(uint32_t))) return false;
        uint32_t* nk = static_cast<uint32_t*>(prism::rt::alloc_bytes(ncap * sizeof(uint32_t)));
        uint8_t* nu = static_cast<uint8_t*>(prism::rt::alloc_bytes(ncap));
        if (!nk || !nu) {
            if (nk) prism::rt::free_bytes(nk);
            if (nu) prism::rt::free_bytes(nu);
            return false;
        }
        prism::rt::mem_set(nu, 0, ncap);
        size_t nmask = ncap - 1u;
        for (size_t i = 0; i < cap; ++i) {
            if (!used[i]) continue;
            size_t slot = static_cast<size_t>(hash_u32(keys[i])) & nmask;
            while (nu[slot]) slot = (slot + 1u) & nmask;
            nk[slot] = keys[i];
            nu[slot] = 1u;
        }
        prism::rt::free_bytes(keys);
        prism::rt::free_bytes(used);
        keys = nk; used = nu; cap = ncap; mask = nmask;
        return true;
    }

    bool insert(uint32_t k, bool* inserted = nullptr) noexcept {
        if (cap == 0 && !init(32u)) return false;
        if ((count + 1u) * 10u >= cap * 7u && !grow()) return false;
        size_t slot = static_cast<size_t>(hash_u32(k)) & mask;
        while (used[slot]) {
            if (keys[slot] == k) {
                if (inserted) *inserted = false;
                return true;
            }
            slot = (slot + 1u) & mask;
        }
        keys[slot] = k;
        used[slot] = 1u;
        ++count;
        if (inserted) *inserted = true;
        return true;
    }

    bool contains(uint32_t k) const noexcept {
        if (cap == 0) return false;
        size_t slot = static_cast<size_t>(hash_u32(k)) & mask;
        while (used[slot]) {
            if (keys[slot] == k) return true;
            slot = (slot + 1u) & mask;
        }
        return false;
    }

    bool empty() const noexcept { return count == 0; }
};

// Move-aware owning growable buffer for non-trivially-destructible relocatable structs.
// Relocates via mem_copy (safe for Buf/SpanMap/StrSet with raw pointers, no self-pointers)
// and invokes ~T() for every live element on destruction.
template <typename T>
struct ObjBuf {
    T* data = nullptr;
    size_t len = 0;
    size_t cap = 0;

    ObjBuf() noexcept = default;
    ~ObjBuf() noexcept { reset(); }
    ObjBuf(const ObjBuf&) = delete;
    ObjBuf& operator=(const ObjBuf&) = delete;
    ObjBuf(ObjBuf&& o) noexcept : data(o.data), len(o.len), cap(o.cap) {
        o.data = nullptr; o.len = 0; o.cap = 0;
    }
    ObjBuf& operator=(ObjBuf&& o) noexcept {
        if (this != &o) {
            reset();
            data = o.data; len = o.len; cap = o.cap;
            o.data = nullptr; o.len = 0; o.cap = 0;
        }
        return *this;
    }

    void reset() noexcept {
        if (data) {
            for (size_t i = 0; i < len; ++i) data[i].~T();
            prism::rt::free_bytes(data);
            data = nullptr;
        }
        len = 0; cap = 0;
    }

    static constexpr size_t kMaxCap = (size_t(-1) >> 1) / sizeof(T);

    bool reserve(size_t need) noexcept {
        if (need <= cap) return true;
        if (need > kMaxCap) return false;
        size_t ncap = cap ? cap : (kMaxCap < 16u ? kMaxCap : 16u);
        while (ncap < need) {
            if (ncap > (kMaxCap / 2u)) { ncap = need; break; }
            ncap *= 2u;
        }
        T* np = static_cast<T*>(prism::rt::alloc_bytes(ncap * sizeof(T)));
        if (!np) return false;
        if (data && len > 0) prism::rt::mem_copy(np, data, len * sizeof(T));
        if (data) prism::rt::free_bytes(data);
        data = np; cap = ncap;
        return true;
    }

    bool push_move(T& v) noexcept {
        if (len >= cap) {
            if (len >= kMaxCap || !reserve(len + 1u)) return false;
        }
        prism::rt::mem_copy(&data[len], &v, sizeof(T));
        prism::rt::mem_set(&v, 0, sizeof(T));
        ++len;
        return true;
    }

    T& operator[](size_t i) noexcept { return data[i]; }
    const T& operator[](size_t i) const noexcept { return data[i]; }
};

// Lightweight copyable string-id set backed by Buf<uint8_t> bitmap? No, variable size strings:
// Use sorted unique SpanSet / U32Set of interned tape string IDs! Actually, wait:
// Tape strings are already integer IDs `str_id`! Some synthetic strings (like "yaml" or "self")
// aren't necessarily in tape str_table, so ByteSpanSet using SpanMap<uint8_t> works for ANY string!
struct StrSet {
    SpanMap<uint8_t> map;
    size_t live_ = 0;

    StrSet() noexcept = default;
    StrSet(const StrSet&) = delete;
    StrSet& operator=(const StrSet&) = delete;
    StrSet(StrSet&& o) noexcept : live_(o.live_) {
        map.table = o.map.table; map.mask = o.map.mask; map.count = o.map.count; map.cap = o.map.cap;
        o.map.table = nullptr; o.map.mask = 0; o.map.count = 0; o.map.cap = 0; o.live_ = 0;
    }
    StrSet& operator=(StrSet&& o) noexcept {
        if (this != &o) {
            map.reset();
            map.table = o.map.table; map.mask = o.map.mask; map.count = o.map.count; map.cap = o.map.cap;
            live_ = o.live_;
            o.map.table = nullptr; o.map.mask = 0; o.map.count = 0; o.map.cap = 0; o.live_ = 0;
        }
        return *this;
    }

    void clear() noexcept {
        if (map.table && map.cap) {
            prism::rt::mem_set(map.table, 0, map.cap * sizeof(SpanMap<uint8_t>::Entry));
        }
        map.count = 0;
        live_ = 0;
    }

    bool empty() const noexcept { return live_ == 0; }
    size_t size() const noexcept { return live_; }

    bool insert(ByteSpan s) noexcept {
        uint8_t* v = map.upsert(s.ptr, s.len);
        if (!v) return false;
        if (*v == 0u) {
            *v = 1u;
            ++live_;
        }
        return true;
    }
    bool insert_cstr(const char* s) noexcept { return insert(prism::ds::cspan(s)); }
    bool contains(ByteSpan s) const noexcept {
        const uint8_t* v = map.find(s.ptr, s.len);
        return v != nullptr && *v != 0u;
    }
    bool contains_cstr(const char* s) const noexcept { return contains(prism::ds::cspan(s)); }
    void erase(ByteSpan s) noexcept {
        if (map.cap == 0) return;
        uint64_t h = prism::ds::fnv1a_bytes(s.ptr, s.len);
        size_t slot = static_cast<size_t>(h) & map.mask;
        while (map.table[slot].used) {
            auto& e = map.table[slot];
            if (e.hash == h && e.len == s.len && (s.len == 0 || prism::rt::mem_cmp(e.ptr, s.ptr, s.len) == 0)) {
                if (e.val != 0u) {
                    e.val = 0u;
                    --live_;
                }
                return;
            }
            slot = (slot + 1u) & map.mask;
        }
    }
    bool has_live(ByteSpan s) const noexcept { return contains(s); }

    bool copy_from(const StrSet& o) noexcept {
        clear();
        if (o.map.cap == 0) return true;
        for (size_t i = 0; i < o.map.cap; ++i) {
            const auto& e = o.map.table[i];
            if (e.used && e.val != 0u) {
                if (!insert(ByteSpan{e.ptr, e.len})) return false;
            }
        }
        return true;
    }

    bool add_all(const StrSet& o) noexcept {
        if (o.map.cap == 0) return true;
        for (size_t i = 0; i < o.map.cap; ++i) {
            const auto& e = o.map.table[i];
            if (e.used && e.val != 0u) {
                if (!insert(ByteSpan{e.ptr, e.len})) return false;
            }
        }
        return true;
    }

    bool sub_all(const StrSet& o) noexcept {
        if (o.map.cap == 0 || map.cap == 0) return true;
        for (size_t i = 0; i < o.map.cap; ++i) {
            const auto& e = o.map.table[i];
            if (e.used && e.val != 0u) {
                erase(ByteSpan{e.ptr, e.len});
            }
        }
        return true;
    }

    bool intersects(const StrSet& o) const noexcept {
        if (map.cap == 0 || o.map.cap == 0) return false;
        for (size_t i = 0; i < map.cap; ++i) {
            const auto& e = map.table[i];
            if (e.used && e.val != 0u && o.contains(ByteSpan{e.ptr, e.len})) return true;
        }
        return false;
    }

    bool is_subset_of(const StrSet& o) const noexcept {
        if (map.cap == 0) return true;
        for (size_t i = 0; i < map.cap; ++i) {
            const auto& e = map.table[i];
            if (e.used && e.val != 0u && !o.contains(ByteSpan{e.ptr, e.len})) return false;
        }
        return true;
    }

    bool equal_live(const StrSet& o) const noexcept {
        return live_ == o.live_ && is_subset_of(o);
    }

    size_t live_count() const noexcept { return live_; }

    template <typename Fn>
    void for_each(Fn&& fn) const noexcept {
        for (size_t i = 0; i < map.cap; ++i) {
            const auto& e = map.table[i];
            if (e.used && e.val != 0u) {
                fn(ByteSpan{e.ptr, e.len});
            }
        }
    }
};

// ---------------- Line splitting table (CRLF/LF/CR only, matching split_source_lines) ----------------

struct LineSpan {
    size_t start;
    size_t end; // excludes line ending
};

inline bool build_lf_lines_ex(
    ByteSpan src,
    Buf<LineSpan>& out,
    bool* out_all_lf,
    bool* out_has_extra_delim
) noexcept {
    out.clear();
    if (out_all_lf) *out_all_lf = true;
    if (out_has_extra_delim) *out_has_extra_delim = false;
    if (src.len == 0) return true;
    if (src.len >= 256u) {
        if (!out.reserve(src.len / 32u + 16u)) return false;
    }
    const uint8_t* p = src.ptr;
    const size_t n = src.len;
    size_t pos = 0;
    size_t line_start = 0;
    bool all_lf = true;
    bool has_extra = false;
    while (pos < n) {
        uint8_t c = p[pos];
        if (c >= 0x20u && c < 0x80u) {
            ++pos;
        } else if (c == '\n') {
            if (!out.push(LineSpan{line_start, pos})) return false;
            ++pos;
            line_start = pos;
        } else if (c == '\r') {
            all_lf = false;
            if (!out.push(LineSpan{line_start, pos})) return false;
            ++pos;
            if (pos < n && p[pos] == '\n') ++pos;
            line_start = pos;
        } else if (c < 0x20u) {
            if (c == 0x0Bu || c == 0x0Cu || c == 0x1Cu || c == 0x1Du || c == 0x1Eu) {
                has_extra = true;
            }
            ++pos;
        } else {
            if ((c == 0xC2u && pos + 1u < n && p[pos + 1u] == 0x85u) ||
                (c == 0xE2u && pos + 2u < n && p[pos + 1u] == 0x80u &&
                 (p[pos + 2u] == 0xA8u || p[pos + 2u] == 0xA9u))) {
                has_extra = true;
            }
            ++pos;
        }
    }
    if (line_start < n) {
        if (!out.push(LineSpan{line_start, n})) return false;
    }
    if (out_all_lf) *out_all_lf = all_lf;
    if (out_has_extra_delim) *out_has_extra_delim = has_extra;
    return true;
}

inline bool build_lf_lines(ByteSpan src, Buf<LineSpan>& out) noexcept {
    return build_lf_lines_ex(src, out, nullptr, nullptr);
}

inline ByteSpan trim_py_space(ByteSpan s) noexcept {
    size_t lo = 0;
    while (lo < s.len) {
        const uint8_t b = s.ptr[lo];
        if (b < 0x80u) {
            if (b > 0x20u) break;
            if (!prism::ds::is_py_space(b)) break;
            ++lo;
        } else {
            size_t next = lo;
            uint32_t cp = prism::ds::utf8_next(s.ptr, s.len, next);
            if (!prism::ds::is_py_space(cp)) break;
            lo = next;
        }
    }
    size_t hi = s.len;
    while (hi > lo) {
        const uint8_t b = s.ptr[hi - 1u];
        if (b < 0x80u) {
            if (b > 0x20u) break;
            if (!prism::ds::is_py_space(b)) break;
            --hi;
        } else {
            size_t back = hi - 1u;
            while (back > lo && (s.ptr[back] & 0xC0u) == 0x80u) --back;
            size_t next = back;
            uint32_t cp = prism::ds::utf8_next(s.ptr, s.len, next);
            if (next != hi || !prism::ds::is_py_space(cp)) break;
            hi = back;
        }
    }
    return ByteSpan{s.ptr + lo, hi - lo};
}

inline ByteSpan ltrim_py_space(ByteSpan s) noexcept {
    size_t lo = 0;
    while (lo < s.len) {
        const uint8_t b = s.ptr[lo];
        if (b < 0x80u) {
            if (b > 0x20u) break;
            if (!prism::ds::is_py_space(b)) break;
            ++lo;
        } else {
            size_t next = lo;
            uint32_t cp = prism::ds::utf8_next(s.ptr, s.len, next);
            if (!prism::ds::is_py_space(cp)) break;
            lo = next;
        }
    }
    return ByteSpan{s.ptr + lo, s.len - lo};
}

inline ByteSpan get_line_span(ByteSpan src, const Buf<LineSpan>& lines, uint32_t lineno) noexcept {
    if (lineno == 0 || static_cast<size_t>(lineno) > lines.len) return ByteSpan{nullptr, 0};
    LineSpan ls = lines.data[lineno - 1u];
    return ByteSpan{src.ptr + ls.start, ls.end - ls.start};
}

inline ByteSpan get_line_trimmed(ByteSpan src, const Buf<LineSpan>& lines, uint32_t lineno) noexcept {
    return trim_py_space(get_line_span(src, lines, lineno));
}

// ---------------- Tape validation & view ----------------

struct TapeView {
    const PrismAstTape* t = nullptr;
    Buf<LineSpan> src_lines;
    Buf<LineSpan> code_lines;
    bool src_all_lf = true;
    bool src_has_extra_delim = false;
    // Fast lookup: for each node_id, first meta index for quick meta retrieval (optional sorted copy)
    Buf<uint32_t> meta_order;

    bool init_ex(const PrismAstTape* tape, bool validate, bool need_code_lines, bool* out_oom = nullptr) noexcept {
        if (out_oom) *out_oom = false;
        if (!tape || tape->struct_size < sizeof(PrismAstTape)) return false;
        t = tape;
        if (tape->node_count == 0) return false;
        if (!tape->kinds || !tape->node_flags || !tape->lineno || !tape->end_lineno ||
            !tape->name_str || !tape->aux_str || !tape->extra_u32 ||
            !tape->first_child || !tape->child_count) {
            return false;
        }
        if (tape->root_node >= tape->node_count) return false;
        if (tape->edge_count > 0 && (!tape->edge_nodes || !tape->edge_roles)) return false;
        if (tape->str_count > 0 && !tape->str_offsets) return false;
        if (tape->str_bytes_len > 0 && !tape->str_bytes) return false;
        if (tape->meta_count > 0 && !tape->meta) return false;
        if (tape->src.len > 0 && !tape->src.ptr) return false;
        if (tape->path.len > 0 && !tape->path.ptr) return false;
        if (tape->code_no_comments.len > 0 && !tape->code_no_comments.ptr) return false;
        if (tape->noqa_s506_count > 0 && !tape->noqa_s506_lines) return false;

        if (validate) {
            // Validate string offsets monotonically within str_bytes_len
            if (tape->str_count > 0) {
                if (tape->str_offsets[0] > tape->str_bytes_len) return false;
                for (size_t i = 0; i < tape->str_count; ++i) {
                    uint32_t a = tape->str_offsets[i];
                    uint32_t b = tape->str_offsets[i + 1u];
                    if (b < a || b > tape->str_bytes_len) return false;
                }
            }
            // Validate node fields, edge spans, and string IDs
            for (size_t i = 0; i < tape->node_count; ++i) {
                if (tape->kinds[i] >= PRISM_AST_KIND_COUNT) return false;
                size_t fc = tape->first_child[i];
                size_t cc = tape->child_count[i];
                if (fc > tape->edge_count || cc > tape->edge_count - fc) return false;
                uint32_t ns = tape->name_str[i];
                if (ns != PRISM_NONE_U32 && ns >= tape->str_count) return false;
                uint32_t as = tape->aux_str[i];
                if (as != PRISM_NONE_U32 && as >= tape->str_count) return false;
            }
            // Enforce strict tree invariant: every node has indegree <= 1 and root has indegree 0.
            // Prevents infinite loops / exponential blowup on cyclic or shared-child malformed tapes.
            Buf<uint8_t> indeg;
            if (!indeg.resize_zero(tape->node_count)) { if (out_oom) *out_oom = true; return false; }
            for (size_t i = 0; i < tape->node_count; ++i) {
                size_t fc = tape->first_child[i];
                size_t cc = tape->child_count[i];
                for (size_t k = 0; k < cc; ++k) {
                    uint32_t ch = tape->edge_nodes[fc + k];
                    if (ch >= tape->node_count) return false;
                    if (ch == tape->root_node) return false;
                    if (indeg.data[ch] != 0u) return false;
                    indeg.data[ch] = 1u;
                }
            }
            for (size_t m = 0; m < tape->meta_count; ++m) {
                if (tape->meta[m].node_id >= tape->node_count) return false;
                if (tape->meta[m].str_id >= tape->str_count) return false;
            }
        }

        if (!build_lf_lines_ex(ByteSpan{tape->src.ptr, tape->src.len}, src_lines, &src_all_lf, &src_has_extra_delim)) {
            if (out_oom) *out_oom = true;
            return false;
        }
        code_lines.clear();
        if (need_code_lines && (tape->flags & PRISM_TAPE_F_HAS_CODE_LINES) != 0u) {
            if (!build_lf_lines(ByteSpan{tape->code_no_comments.ptr, tape->code_no_comments.len}, code_lines)) {
                if (out_oom) *out_oom = true;
                return false;
            }
        }

        meta_order.clear();
        if (tape->meta_count > 0) {
            if (!meta_order.reserve(tape->meta_count)) { if (out_oom) *out_oom = true; return false; }
            const PrismAstMetaEntry* me = tape->meta;
            bool sorted = true;
            for (size_t i = 0; i < tape->meta_count; ++i) {
                meta_order.data[i] = static_cast<uint32_t>(i);
                if (i > 0) {
                    if (me[i].node_id < me[i - 1u].node_id ||
                        (me[i].node_id == me[i - 1u].node_id && me[i].meta_kind < me[i - 1u].meta_kind)) {
                        sorted = false;
                    }
                }
            }
            meta_order.len = tape->meta_count;
            if (!sorted) {
                prism::ds::sort_span(meta_order.span(), [me](uint32_t a, uint32_t b) noexcept {
                    if (me[a].node_id != me[b].node_id) return me[a].node_id < me[b].node_id;
                    return me[a].meta_kind < me[b].meta_kind;
                });
            }
        }
        return true;
    }

    bool init(const PrismAstTape* tape, bool* out_oom = nullptr) noexcept {
        return init_ex(tape, true, true, out_oom);
    }

    uint8_t kind(uint32_t id) const noexcept { return t->kinds[id]; }
    uint16_t nflags(uint32_t id) const noexcept { return t->node_flags[id]; }
    uint32_t line(uint32_t id) const noexcept { return t->lineno[id]; }
    uint32_t end_line(uint32_t id) const noexcept {
        uint32_t e = t->end_lineno[id];
        return e ? e : t->lineno[id];
    }
    uint32_t extra(uint32_t id) const noexcept { return t->extra_u32[id]; }
    ByteSpan str_at(uint32_t sid) const noexcept {
        if (sid == PRISM_NONE_U32 || sid >= t->str_count) return ByteSpan{nullptr, 0};
        uint32_t a = t->str_offsets[sid];
        uint32_t b = t->str_offsets[sid + 1u];
        return ByteSpan{t->str_bytes + a, static_cast<size_t>(b - a)};
    }
    ByteSpan name(uint32_t id) const noexcept { return str_at(t->name_str[id]); }
    ByteSpan aux(uint32_t id) const noexcept { return str_at(t->aux_str[id]); }
    ByteSpan path() const noexcept { return ByteSpan{t->path.ptr, t->path.len}; }
    ByteSpan src() const noexcept { return ByteSpan{t->src.ptr, t->src.len}; }
    ByteSpan code_src() const noexcept {
        return (t->flags & PRISM_TAPE_F_HAS_CODE_LINES)
            ? ByteSpan{t->code_no_comments.ptr, t->code_no_comments.len}
            : ByteSpan{t->src.ptr, t->src.len};
    }
    const Buf<LineSpan>& eff_code_lines() const noexcept {
        return (t->flags & PRISM_TAPE_F_HAS_CODE_LINES) ? code_lines : src_lines;
    }

    ByteSpan line_text(uint32_t ln) const noexcept { return get_line_trimmed(src(), src_lines, ln); }

    bool has_ctx_store(uint32_t id) const noexcept { return (t->node_flags[id] & PRISM_NF_CTX_STORE) != 0u; }
    bool has_ctx_del(uint32_t id) const noexcept { return (t->node_flags[id] & PRISM_NF_CTX_DEL) != 0u; }
    bool has_ctx_load(uint32_t id) const noexcept { return (t->node_flags[id] & PRISM_NF_CTX_LOAD) != 0u; }
    bool is_const_none(uint32_t id) const noexcept {
        return kind(id) == PRISM_AST_CONSTANT && (nflags(id) & PRISM_NF_CONST_NONE) != 0u;
    }
    bool is_const_bool(uint32_t id, bool* out_val = nullptr) const noexcept {
        if (kind(id) != PRISM_AST_CONSTANT) return false;
        uint16_t f = nflags(id);
        if (f & PRISM_NF_CONST_BOOL_TRUE) { if (out_val) *out_val = true; return true; }
        if (f & PRISM_NF_CONST_BOOL_FALSE) { if (out_val) *out_val = false; return true; }
        return false;
    }
    bool is_const_int(uint32_t id, int32_t* out_val = nullptr) const noexcept {
        if (kind(id) != PRISM_AST_CONSTANT) return false;
        uint16_t f = nflags(id);
        if ((f & PRISM_NF_CONST_INT) == 0u) return false;
        if (out_val) {
            if ((f & PRISM_NF_INT_FITS_I32) == 0u) return false;
            *out_val = static_cast<int32_t>(t->extra_u32[id]);
        }
        return true;
    }
    bool is_const_str(uint32_t id, ByteSpan* out_s = nullptr) const noexcept {
        if (kind(id) != PRISM_AST_CONSTANT || (nflags(id) & PRISM_NF_CONST_STR) == 0u) return false;
        if (out_s) *out_s = aux(id);
        return true;
    }
    bool is_const_bytes(uint32_t id, ByteSpan* out_s = nullptr) const noexcept {
        if (kind(id) != PRISM_AST_CONSTANT || (nflags(id) & PRISM_NF_CONST_BYTES) == 0u) return false;
        if (out_s) *out_s = aux(id);
        return true;
    }

    uint32_t first_role(uint32_t id, uint8_t role) const noexcept {
        uint32_t fc = t->first_child[id];
        uint32_t cc = t->child_count[id];
        for (uint32_t i = 0; i < cc; ++i) {
            if (t->edge_roles[fc + i] == role) return t->edge_nodes[fc + i];
        }
        return PRISM_NONE_U32;
    }

    template <typename Fn>
    void each_role(uint32_t id, uint8_t role, Fn&& fn) const noexcept {
        uint32_t fc = t->first_child[id];
        uint32_t cc = t->child_count[id];
        for (uint32_t i = 0; i < cc; ++i) {
            if (t->edge_roles[fc + i] == role) fn(t->edge_nodes[fc + i]);
        }
    }

    uint32_t count_role(uint32_t id, uint8_t role) const noexcept {
        uint32_t fc = t->first_child[id];
        uint32_t cc = t->child_count[id];
        uint32_t c = 0;
        for (uint32_t i = 0; i < cc; ++i) {
            if (t->edge_roles[fc + i] == role) ++c;
        }
        return c;
    }

    bool role_children(uint32_t id, uint8_t role, Buf<uint32_t>& out) const noexcept {
        out.clear();
        uint32_t fc = t->first_child[id];
        uint32_t cc = t->child_count[id];
        for (uint32_t i = 0; i < cc; ++i) {
            if (t->edge_roles[fc + i] == role) {
                if (!out.push(t->edge_nodes[fc + i])) return false;
            }
        }
        return true;
    }

    template <typename Fn>
    void each_child(uint32_t id, Fn&& fn) const noexcept {
        uint32_t fc = t->first_child[id];
        uint32_t cc = t->child_count[id];
        for (uint32_t i = 0; i < cc; ++i) {
            uint8_t r = t->edge_roles[fc + i];
            if (r == PRISM_ROLE_EVAL_ANN) continue; // skip synthetic eval_ann unless requested explicitly
            fn(t->edge_nodes[fc + i], r);
        }
    }

    ByteSpan meta_str(uint32_t id, uint8_t mkind) const noexcept {
        if (meta_order.len == 0) return ByteSpan{nullptr, 0};
        const PrismAstMetaEntry* me = t->meta;
        size_t lo = 0, hi = meta_order.len;
        while (lo < hi) {
            size_t mid = lo + (hi - lo) / 2u;
            const auto& e = me[meta_order.data[mid]];
            if (e.node_id < id || (e.node_id == id && e.meta_kind < mkind)) lo = mid + 1u;
            else hi = mid;
        }
        if (lo < meta_order.len) {
            const auto& e = me[meta_order.data[lo]];
            if (e.node_id == id && e.meta_kind == mkind) return str_at(e.str_id);
        }
        return ByteSpan{nullptr, 0};
    }

    bool has_noqa_s506(uint32_t ln) const noexcept {
        if (t->noqa_s506_count == 0) return false;
        size_t lo = 0, hi = t->noqa_s506_count;
        while (lo < hi) {
            size_t mid = lo + (hi - lo) / 2u;
            uint32_t v = t->noqa_s506_lines[mid];
            if (v < ln) lo = mid + 1u;
            else if (v > ln) hi = mid;
            else return true;
        }
        return false;
    }

    // Guard against cyclic tapes by bounding walk length to node_count via visited array.
    bool walk_bfs_safe(uint32_t root, Buf<uint32_t>& out, Buf<uint8_t>& visited) const noexcept {
        out.clear();
        if (root >= t->node_count) return true;
        if (!visited.resize_zero(t->node_count)) return false;
        visited.data[root] = 1u;
        if (!out.push(root)) return false;
        size_t head = 0;
        while (head < out.len) {
            uint32_t cur = out.data[head++];
            uint32_t fc = t->first_child[cur];
            uint32_t cc = t->child_count[cur];
            for (uint32_t i = 0; i < cc; ++i) {
                uint8_t r = t->edge_roles[fc + i];
                if (r == PRISM_ROLE_EVAL_ANN) continue;
                uint32_t ch = t->edge_nodes[fc + i];
                uint8_t ck = t->kinds[ch];
                if (ck == PRISM_AST_IDENT_STR || ck == PRISM_AST_NONE_SLOT || ck == PRISM_AST_CMP_OP) continue;
                if (!visited.data[ch]) {
                    visited.data[ch] = 1u;
                    if (!out.push(ch)) return false;
                }
            }
        }
        return true;
    }

    bool iter_func_body_nodes(const Buf<uint32_t>& roots, bool yield_nested_defs, Buf<uint32_t>& out) const noexcept {
        out.clear();
        Buf<uint32_t> stack;
        if (!stack.reserve(roots.len)) return false;
        for (size_t i = 0; i < roots.len; ++i) {
            if (!stack.push(roots.data[i])) return false;
        }
        Buf<uint8_t> seen;
        if (!seen.resize_zero(t->node_count)) return false;
        while (stack.len > 0) {
            uint32_t cur = stack.data[--stack.len];
            if (cur >= t->node_count || seen.data[cur]) continue;
            seen.data[cur] = 1u;
            uint8_t k = kind(cur);
            if (k == PRISM_AST_IDENT_STR || k == PRISM_AST_NONE_SLOT || k == PRISM_AST_CMP_OP) continue;
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF ||
                k == PRISM_AST_CLASS_DEF || k == PRISM_AST_LAMBDA) {
                if (yield_nested_defs && k != PRISM_AST_LAMBDA) {
                    if (!out.push(cur)) return false;
                }
                continue;
            }
            if (!out.push(cur)) return false;
            uint32_t fc = t->first_child[cur];
            uint32_t cc = t->child_count[cur];
            for (uint32_t i = 0; i < cc; ++i) {
                uint8_t r = t->edge_roles[fc + i];
                if (r == PRISM_ROLE_EVAL_ANN) continue;
                if (!stack.push(t->edge_nodes[fc + i])) return false;
            }
        }
        return true;
    }

    bool collect_store_or_del_names(uint32_t root, bool include_del, bool include_match, StrSet& out) const noexcept {
        Buf<uint32_t> nodes;
        Buf<uint8_t> vis;
        if (!walk_bfs_safe(root, nodes, vis)) return false;
        for (size_t i = 0; i < nodes.len; ++i) {
            uint32_t n = nodes.data[i];
            uint8_t k = kind(n);
            if (k == PRISM_AST_NAME) {
                bool match_ctx = has_ctx_store(n) || (include_del && has_ctx_del(n));
                if (match_ctx) {
                    if (!out.insert(name(n))) return false;
                }
            } else if (include_match && (k == PRISM_AST_MATCH_AS || k == PRISM_AST_MATCH_STAR || k == PRISM_AST_MATCH_MAPPING)) {
                ByteSpan nm = name(n);
                if (nm.len > 0 && !out.insert(nm)) return false;
            }
        }
        return true;
    }

    bool is_name_eq(uint32_t id, const char* s) const noexcept {
        return kind(id) == PRISM_AST_NAME && span_eq_cstr(name(id), s);
    }

    uint32_t func_args_node(uint32_t fn_id) const noexcept {
        return first_role(fn_id, PRISM_ROLE_PARAM_ARGS);
    }

    bool is_def_node(uint32_t id) const noexcept {
        uint8_t k = kind(id);
        return k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF;
    }

    bool is_try_node(uint32_t id) const noexcept {
        uint8_t k = kind(id);
        return k == PRISM_AST_TRY || k == PRISM_AST_TRY_STAR;
    }

    bool is_simple_stmt_with_cases(uint32_t id) const noexcept {
        return kind(id) == PRISM_AST_MATCH;
    }

    bool has_kw_name(uint32_t call_id, const char* arg_name, uint32_t* out_val_node = nullptr) const noexcept {
        uint32_t fc = t->first_child[call_id];
        uint32_t cc = t->child_count[call_id];
        for (uint32_t i = 0; i < cc; ++i) {
            if (t->edge_roles[fc + i] == PRISM_ROLE_KEYWORDS) {
                uint32_t kw = t->edge_nodes[fc + i];
                if (kind(kw) == PRISM_AST_KEYWORD && span_eq_cstr(name(kw), arg_name)) {
                    if (out_val_node) *out_val_node = first_role(kw, PRISM_ROLE_VALUE);
                    return true;
                }
            }
        }
        return false;
    }

    // Extract dotted attribute chain a.b.c; returns false if non-identifier receiver.
    bool attr_chain(uint32_t id, Buf<ByteSpan>& out, bool* out_oom = nullptr) const noexcept {
        out.clear();
        uint32_t cur = id;
        size_t guard = 0;
        while (cur != PRISM_NONE_U32 && kind(cur) == PRISM_AST_ATTRIBUTE && guard++ < t->node_count) {
            if (!out.push(name(cur))) { if (out_oom) *out_oom = true; return false; }
            cur = first_role(cur, PRISM_ROLE_VALUE);
        }
        if (cur == PRISM_NONE_U32 || kind(cur) != PRISM_AST_NAME) {
            out.clear();
            return false;
        }
        if (!out.push(name(cur))) { if (out_oom) *out_oom = true; return false; }
        for (size_t i = 0; i < out.len / 2u; ++i) {
            ByteSpan tmp = out.data[i];
            out.data[i] = out.data[out.len - 1u - i];
            out.data[out.len - 1u - i] = tmp;
        }
        return true;
    }

    ByteSpan attr_root_name(uint32_t id) const noexcept {
        uint32_t cur = id;
        size_t guard = 0;
        while (cur != PRISM_NONE_U32 && kind(cur) == PRISM_AST_ATTRIBUTE && guard++ < t->node_count) {
            cur = first_role(cur, PRISM_ROLE_VALUE);
        }
        if (cur != PRISM_NONE_U32 && kind(cur) == PRISM_AST_NAME) return name(cur);
        return ByteSpan{nullptr, 0};
    }

    // Check `ast.alias.name == "*"`
    bool importfrom_has_star(uint32_t imp_id) const noexcept {
        uint32_t fc = t->first_child[imp_id];
        uint32_t cc = t->child_count[imp_id];
        for (uint32_t i = 0; i < cc; ++i) {
            if (t->edge_roles[fc + i] == PRISM_ROLE_NAMES) {
                uint32_t al = t->edge_nodes[fc + i];
                if (kind(al) == PRISM_AST_ALIAS && span_eq_cstr(name(al), "*")) return true;
            }
        }
        return false;
    }

    static ByteSpan alias_bound_name(ByteSpan al_name, ByteSpan al_asname, bool split_dot) noexcept {
        if (al_asname.len > 0) return al_asname;
        if (split_dot) {
            for (size_t i = 0; i < al_name.len; ++i) {
                if (al_name.ptr[i] == '.') return ByteSpan{al_name.ptr, i};
            }
        }
        return al_name;
    }

    bool collect_fn_params(uint32_t fn_id, StrSet& out) const noexcept {
        uint32_t args_id = func_args_node(fn_id);
        if (args_id == PRISM_NONE_U32) return true;
        static const uint8_t kRoles[5] = {
            PRISM_ROLE_POSONLYARGS, PRISM_ROLE_ARG_ARGS, PRISM_ROLE_KWONLYARGS,
            PRISM_ROLE_VARARG, PRISM_ROLE_KWARG
        };
        for (int r = 0; r < 5; ++r) {
            uint32_t fc = t->first_child[args_id];
            uint32_t cc = t->child_count[args_id];
            for (uint32_t i = 0; i < cc; ++i) {
                if (t->edge_roles[fc + i] == kRoles[r]) {
                    uint32_t a = t->edge_nodes[fc + i];
                    if (kind(a) == PRISM_AST_ARG && !out.insert(name(a))) return false;
                }
            }
        }
        return true;
    }
};

// Check tape cycle freedom (simple iterative DFS? Not strictly required when walk_bfs_safe & depth guard used,
// but verify max recursion depth safe). Keep lightweight.

} // namespace prism::ast_ir

#endif // PRISM_NATIVE_KERNELS_AST_TAPE_HELPERS_HPP
