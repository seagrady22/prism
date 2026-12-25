// Zero-STL, zero-exception data structures & UTF-8 helpers for libc-only C++20 + 0-import WASM.
#ifndef PRISM_NATIVE_KERNELS_COMMON_DS_HPP
#define PRISM_NATIVE_KERNELS_COMMON_DS_HPP

#include <stddef.h>
#include <stdint.h>
#if !defined(__wasm__) && defined(__has_include)
#  if __has_include(<span>)
#    include <span>
#    if defined(__cpp_lib_span) && __cpp_lib_span >= 202002L
#      define PRISM_HAS_STD_SPAN 1
#    endif
#  endif
#endif

#include "unicode_tables.hpp"
#include "wasm_rt.hpp"

namespace prism::ds {

#if !defined(PRISM_HAS_STD_SPAN)
template <typename T>
class Span {
    T* ptr_ = nullptr;
    size_t len_ = 0;
public:
    constexpr Span() noexcept = default;
    constexpr Span(T* p, size_t n) noexcept : ptr_(p), len_(n) {}
    template <size_t N>
    constexpr Span(T (&arr)[N]) noexcept : ptr_(arr), len_(N) {}
    template <typename U>
    constexpr Span(const Span<U>& o) noexcept : ptr_(o.data()), len_(o.size()) {}
    constexpr T* data() const noexcept { return ptr_; }
    constexpr size_t size() const noexcept { return len_; }
    constexpr bool empty() const noexcept { return len_ == 0; }
    constexpr T& operator[](size_t i) const noexcept { return ptr_[i]; }
    constexpr T* begin() const noexcept { return ptr_; }
    constexpr T* end() const noexcept { return ptr_ + len_; }
};
#else
template <typename T>
using Span = std::span<T>;
#endif

struct ByteSpan {
    const uint8_t* ptr = nullptr;
    size_t len = 0;

    bool empty() const noexcept { return len == 0; }
    uint8_t operator[](size_t i) const noexcept { return ptr[i]; }
    bool operator==(ByteSpan o) const noexcept {
        if (len != o.len) return false;
        if (len == 0) return true;
        return prism::rt::mem_cmp(ptr, o.ptr, len) == 0;
    }
    bool starts_with(const char* s, size_t slen) const noexcept {
        if (slen == 0) return true;
        return ptr && len >= slen && prism::rt::mem_cmp(ptr, s, slen) == 0;
    }
    bool ends_with(const char* s, size_t slen) const noexcept {
        if (slen == 0) return true;
        return ptr && len >= slen && prism::rt::mem_cmp(ptr + len - slen, s, slen) == 0;
    }
    bool contains(const char* s, size_t slen) const noexcept {
        if (slen == 0) return true;
        if (!ptr || slen > len) return false;
        const uint8_t first = static_cast<uint8_t>(s[0]);
        for (size_t i = 0; i <= len - slen; ++i) {
            if (ptr[i] == first && prism::rt::mem_cmp(ptr + i, s, slen) == 0) return true;
        }
        return false;
    }
    bool contains_byte(uint8_t b) const noexcept {
        for (size_t i = 0; i < len; ++i) {
            if (ptr[i] == b) return true;
        }
        return false;
    }
};

inline ByteSpan cspan(const char* s) noexcept {
    return ByteSpan{reinterpret_cast<const uint8_t*>(s), prism::rt::c_strlen(s)};
}

inline uint64_t fnv1a_bytes(const uint8_t* p, size_t n) noexcept {
    uint64_t h = 14695981039346656037ULL;
    for (size_t i = 0; i < n; ++i) {
        h ^= static_cast<uint64_t>(p[i]);
        h *= 1099511628211ULL;
    }
    return h;
}

template <typename T>
struct Buf {
    T* data = nullptr;
    size_t len = 0;
    size_t cap = 0;

    Buf() noexcept = default;
    ~Buf() noexcept { reset(); }
    Buf(const Buf&) = delete;
    Buf& operator=(const Buf&) = delete;
    Buf(Buf&& o) noexcept : data(o.data), len(o.len), cap(o.cap) {
        o.data = nullptr;
        o.len = 0;
        o.cap = 0;
    }
    Buf& operator=(Buf&& o) noexcept {
        if (this != &o) {
            reset();
            data = o.data;
            len = o.len;
            cap = o.cap;
            o.data = nullptr;
            o.len = 0;
            o.cap = 0;
        }
        return *this;
    }

    void reset() noexcept {
        if (data) {
            prism::rt::free_bytes(data);
            data = nullptr;
        }
        len = 0;
        cap = 0;
    }

    void clear() noexcept { len = 0; }

    static constexpr size_t kMaxCap = (size_t(-1) >> 1) / sizeof(T);

    bool reserve(size_t need) noexcept {
        if (need <= cap) return true;
        if (need > kMaxCap) return false;
        size_t ncap = cap ? cap : (kMaxCap < 16u ? kMaxCap : 16u);
        while (ncap < need) {
            if (ncap > (kMaxCap / 2u)) {
                ncap = need;
                break;
            }
            ncap *= 2u;
        }
        T* np = static_cast<T*>(prism::rt::alloc_bytes(ncap * sizeof(T)));
        if (!np) return false;
        if (data && len > 0) {
            prism::rt::mem_copy(np, data, len * sizeof(T));
        }
        if (data) prism::rt::free_bytes(data);
        data = np;
        cap = ncap;
        return true;
    }

    bool resize_zero(size_t n) noexcept {
        if (!reserve(n)) return false;
        if (n > 0) prism::rt::mem_set(data, 0, n * sizeof(T));
        len = n;
        return true;
    }

    bool push(const T& v) noexcept {
        if (len >= cap) {
            if (len >= kMaxCap || !reserve(len + 1u)) return false;
        }
        data[len++] = v;
        return true;
    }

    Span<T> span() noexcept { return Span<T>(data, len); }
    Span<const T> span() const noexcept { return Span<const T>(data, len); }
    T& operator[](size_t i) noexcept { return data[i]; }
    const T& operator[](size_t i) const noexcept { return data[i]; }
};

// Arena-backed byte-span hash map (counts or small POD values).
template <typename V>
struct SpanMap {
    struct Entry {
        uint64_t hash = 0;
        const uint8_t* ptr = nullptr;
        size_t len = 0;
        V val{};
        uint8_t used = 0;
    };

    Entry* table = nullptr;
    size_t mask = 0;
    size_t count = 0;
    size_t cap = 0;

    SpanMap() noexcept = default;
    ~SpanMap() noexcept { reset(); }
    SpanMap(const SpanMap&) = delete;
    SpanMap& operator=(const SpanMap&) = delete;

    void reset() noexcept {
        if (table) prism::rt::free_bytes(table);
        table = nullptr;
        mask = 0;
        count = 0;
        cap = 0;
    }

    bool init(size_t initial_pow2 = 64u) noexcept {
        reset();
        constexpr size_t kMaxEntries = (size_t(-1) >> 1) / sizeof(Entry);
        if (initial_pow2 > kMaxEntries) return false;
        size_t c = 16u;
        while (c < initial_pow2) {
            if (c > (kMaxEntries / 2u)) return false;
            c *= 2u;
        }
        if (c > kMaxEntries) return false;
        table = static_cast<Entry*>(prism::rt::alloc_bytes(c * sizeof(Entry)));
        if (!table) return false;
        prism::rt::mem_set(table, 0, c * sizeof(Entry));
        cap = c;
        mask = c - 1u;
        count = 0;
        return true;
    }

    bool grow() noexcept {
        constexpr size_t kMaxEntries = (size_t(-1) >> 1) / sizeof(Entry);
        size_t ncap = cap * 2u;
        if (ncap <= cap || ncap > kMaxEntries) return false;
        Entry* nt = static_cast<Entry*>(prism::rt::alloc_bytes(ncap * sizeof(Entry)));
        if (!nt) return false;
        prism::rt::mem_set(nt, 0, ncap * sizeof(Entry));
        size_t nmask = ncap - 1u;
        for (size_t i = 0; i < cap; ++i) {
            if (!table[i].used) continue;
            size_t slot = static_cast<size_t>(table[i].hash) & nmask;
            while (nt[slot].used) slot = (slot + 1u) & nmask;
            nt[slot] = table[i];
        }
        prism::rt::free_bytes(table);
        table = nt;
        cap = ncap;
        mask = nmask;
        return true;
    }

    // Returns pointer to value slot (existing or newly zero-initialized).
    V* upsert(const uint8_t* ptr, size_t len, bool* inserted = nullptr) noexcept {
        if (cap == 0 && !init(64u)) return nullptr;
        if ((count + 1u) * 10u >= cap * 7u && !grow()) return nullptr;
        uint64_t h = fnv1a_bytes(ptr, len);
        size_t slot = static_cast<size_t>(h) & mask;
        while (table[slot].used) {
            Entry& e = table[slot];
            if (e.hash == h && e.len == len && (len == 0 || prism::rt::mem_cmp(e.ptr, ptr, len) == 0)) {
                if (inserted) *inserted = false;
                return &e.val;
            }
            slot = (slot + 1u) & mask;
        }
        table[slot].hash = h;
        table[slot].ptr = ptr;
        table[slot].len = len;
        table[slot].val = V{};
        table[slot].used = 1u;
        ++count;
        if (inserted) *inserted = true;
        return &table[slot].val;
    }

    const V* find(const uint8_t* ptr, size_t len) const noexcept {
        if (cap == 0) return nullptr;
        uint64_t h = fnv1a_bytes(ptr, len);
        size_t slot = static_cast<size_t>(h) & mask;
        while (table[slot].used) {
            const Entry& e = table[slot];
            if (e.hash == h && e.len == len && (len == 0 || prism::rt::mem_cmp(e.ptr, ptr, len) == 0)) {
                return &e.val;
            }
            slot = (slot + 1u) & mask;
        }
        return nullptr;
    }
};

// ---------------- ASCII & UTF-8 helpers ----------------

inline bool is_ascii_alpha(uint8_t c) noexcept {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
}
inline bool is_ascii_upper(uint8_t c) noexcept {
    return c >= 'A' && c <= 'Z';
}
inline bool is_ascii_lower(uint8_t c) noexcept {
    return c >= 'a' && c <= 'z';
}
inline bool is_ascii_digit(uint8_t c) noexcept {
    return c >= '0' && c <= '9';
}
inline bool is_ascii_alnum(uint8_t c) noexcept {
    return is_ascii_alpha(c) || is_ascii_digit(c);
}
inline bool is_ascii_word(uint8_t c) noexcept {
    return is_ascii_alnum(c) || c == '_';
}
inline uint8_t ascii_lower(uint8_t c) noexcept {
    return (c >= 'A' && c <= 'Z') ? static_cast<uint8_t>(c + 32) : c;
}
inline bool is_all_ascii(const uint8_t* p, size_t n) noexcept {
    for (size_t i = 0; i < n; ++i) {
        if (p[i] >= 0x80u) return false;
    }
    return true;
}

// Decode one UTF-8 scalar value at p[pos..len), advancing pos.
// Invalid sequences advance by 1 byte and return U+FFFD.
inline uint32_t utf8_next(const uint8_t* p, size_t len, size_t& pos) noexcept {
    const uint8_t b0 = p[pos++];
    if (b0 < 0x80u) return b0;
    if ((b0 & 0xE0u) == 0xC0u && pos < len) {
        const uint8_t b1 = p[pos];
        if ((b1 & 0xC0u) == 0x80u) {
            uint32_t cp = ((uint32_t)(b0 & 0x1Fu) << 6) | (uint32_t)(b1 & 0x3Fu);
            if (cp >= 0x80u) { ++pos; return cp; }
        }
    } else if ((b0 & 0xF0u) == 0xE0u && pos + 1 < len) {
        const uint8_t b1 = p[pos], b2 = p[pos + 1];
        if ((b1 & 0xC0u) == 0x80u && (b2 & 0xC0u) == 0x80u) {
            uint32_t cp = ((uint32_t)(b0 & 0x0Fu) << 12) | ((uint32_t)(b1 & 0x3Fu) << 6) | (uint32_t)(b2 & 0x3Fu);
            if (cp >= 0x800u && !(cp >= 0xD800u && cp <= 0xDFFFu)) { pos += 2; return cp; }
        }
    } else if ((b0 & 0xF8u) == 0xF0u && pos + 2 < len) {
        const uint8_t b1 = p[pos], b2 = p[pos + 1], b3 = p[pos + 2];
        if ((b1 & 0xC0u) == 0x80u && (b2 & 0xC0u) == 0x80u && (b3 & 0xC0u) == 0x80u) {
            uint32_t cp = ((uint32_t)(b0 & 0x07u) << 18) | ((uint32_t)(b1 & 0x3Fu) << 12) |
                          ((uint32_t)(b2 & 0x3Fu) << 6) | (uint32_t)(b3 & 0x3Fu);
            if (cp >= 0x10000u && cp <= 0x10FFFFu) { pos += 3; return cp; }
        }
    }
    return 0xFFFDu;
}

inline size_t utf8_codepoint_len(const uint8_t* p, size_t n) noexcept {
    size_t cp = 0;
    for (size_t i = 0; i < n; ++i) {
        if ((p[i] & 0xC0u) != 0x80u) ++cp;
    }
    return cp;
}

inline bool utf8_append(Buf<uint8_t>& out, uint32_t cp) noexcept {
    if (cp < 0x80u) {
        return out.push(static_cast<uint8_t>(cp));
    } else if (cp < 0x800u) {
        return out.push(static_cast<uint8_t>(0xC0u | (cp >> 6))) &&
               out.push(static_cast<uint8_t>(0x80u | (cp & 0x3Fu)));
    } else if (cp < 0x10000u) {
        return out.push(static_cast<uint8_t>(0xE0u | (cp >> 12))) &&
               out.push(static_cast<uint8_t>(0x80u | ((cp >> 6) & 0x3Fu))) &&
               out.push(static_cast<uint8_t>(0x80u | (cp & 0x3Fu)));
    } else {
        return out.push(static_cast<uint8_t>(0xF0u | (cp >> 18))) &&
               out.push(static_cast<uint8_t>(0x80u | ((cp >> 12) & 0x3Fu))) &&
               out.push(static_cast<uint8_t>(0x80u | ((cp >> 6) & 0x3Fu))) &&
               out.push(static_cast<uint8_t>(0x80u | (cp & 0x3Fu)));
    }
}

// Exact Python 3 re `\s` whitespace set (29 Unicode chars, including 0x1C-0x1F).
inline bool is_py_space(uint32_t cp) noexcept {
    if (cp <= 0x20u) {
        return cp == 0x20u || (cp >= 0x09u && cp <= 0x0Du) || (cp >= 0x1Cu && cp <= 0x1Fu);
    }
    if (cp == 0x85u || cp == 0xA0u || cp == 0x1680u || cp == 0x2028u ||
        cp == 0x2029u || cp == 0x202Fu || cp == 0x205Fu || cp == 0x3000u) {
        return true;
    }
    return cp >= 0x2000u && cp <= 0x200Au;
}

// Compact case-fold matching Python `text.translate({İ:i, ı:i, ſ:s}).lower()` for
// ASCII, Latin-1, Latin Extended-A, Turkish İ/ı, long-s ſ, Kelvin/Angstrom/Ohm, sharp S, and fullwidth A-Z.
// NOTE: Not a full Unicode 16 UCD table (libc-only 108 KB WASM budget); rare scripts outside these
// blocks pass through unchanged.
inline uint32_t fold_py_llm_char(uint32_t cp) noexcept {
    if (cp >= 'A' && cp <= 'Z') return cp + 32u;
    if (cp == 0x0130u || cp == 0x0131u) return 'i'; // İ, ı
    if (cp == 0x017Fu) return 's';                  // ſ
    if (cp == 0x212Au) return 'k';                  // Kelvin sign K -> k
    if (cp == 0x212Bu) return 0x00E5u;              // Angstrom -> å
    if (cp == 0x2126u) return 0x03C9u;              // Ohm -> ω
    if (cp == 0x1E9Eu) return 0x00DFu;              // Capital sharp S -> ß
    if (cp >= 0xFF21u && cp <= 0xFF3Au) return cp + 0x20u; // Fullwidth Ａ-Ｚ
    if ((cp >= 0x00C0u && cp <= 0x00D6u) || (cp >= 0x00D8u && cp <= 0x00DEu)) {
        return cp + 32u;
    }
    if (cp >= 0x0100u && cp <= 0x012Eu && (cp & 1u) == 0u) return cp + 1u;
    if (cp >= 0x0132u && cp <= 0x0136u && (cp & 1u) == 0u) return cp + 1u;
    if (cp >= 0x0139u && cp <= 0x0147u && (cp & 1u) == 1u) return cp + 1u;
    if (cp >= 0x014Au && cp <= 0x0176u && (cp & 1u) == 0u) return cp + 1u;
    if (cp == 0x0178u) return 0x00FFu;
    if (cp >= 0x0179u && cp <= 0x017Du && (cp & 1u) == 1u) return cp + 1u;
    return cp;
}

// Exact Python 3.15 Unicode `\w` via sorted interval table (779 intervals, 0 mismatches over 0..0x10FFFF).
inline bool is_py_word_cp(uint32_t cp) noexcept {
    if (cp < 0x80u) return is_ascii_word(static_cast<uint8_t>(cp));
    constexpr size_t kN = sizeof(prism::unicode_data::kPyWordRanges) / sizeof(prism::unicode_data::kPyWordRanges[0]);
    return prism::unicode_data::cp_in_ranges(prism::unicode_data::kPyWordRanges, kN, cp);
}

// Exact Python 3.15 Unicode `\d` (re decimal digits, 72 intervals).
inline bool is_py_decimal_cp(uint32_t cp) noexcept {
    if (cp < 0x80u) return is_ascii_digit(static_cast<uint8_t>(cp));
    constexpr size_t kN = sizeof(prism::unicode_data::kPyDecimalRanges) / sizeof(prism::unicode_data::kPyDecimalRanges[0]);
    return prism::unicode_data::cp_in_ranges(prism::unicode_data::kPyDecimalRanges, kN, cp);
}

// Exact Python 3.15 `str.isdigit()` (91 intervals).
inline bool is_py_isdigit_cp(uint32_t cp) noexcept {
    if (cp < 0x80u) return is_ascii_digit(static_cast<uint8_t>(cp));
    constexpr size_t kN = sizeof(prism::unicode_data::kPyIsDigitRanges) / sizeof(prism::unicode_data::kPyIsDigitRanges[0]);
    return prism::unicode_data::cp_in_ranges(prism::unicode_data::kPyIsDigitRanges, kN, cp);
}

// Simple iterative insertion/heap-sort helper (no <algorithm> dependency needed for WASM).
template <typename T, typename Less>
inline void sort_span(Span<T> s, Less less) noexcept {
    const size_t n = s.size();
    if (n <= 1) return;
    // Intro-free heapsort: guaranteed O(n log n) worst case, O(1) stack, zero recursion!
    auto sift_down = [&](size_t start, size_t end) {
        size_t root = start;
        while (true) {
            size_t child = root * 2u + 1u;
            if (child >= end) break;
            if (child + 1u < end && less(s[child], s[child + 1u])) child += 1u;
            if (less(s[root], s[child])) {
                T tmp = s[root];
                s[root] = s[child];
                s[child] = tmp;
                root = child;
            } else {
                break;
            }
        }
    };
    for (size_t i = n / 2u; i > 0; --i) {
        sift_down(i - 1u, n);
    }
    for (size_t end = n; end > 1; --end) {
        T tmp = s[0];
        s[0] = s[end - 1u];
        s[end - 1u] = tmp;
        sift_down(0u, end - 1u);
    }
}

inline int cmp_bytes(ByteSpan a, ByteSpan b) noexcept {
    const size_t m = a.len < b.len ? a.len : b.len;
    if (m > 0) {
        int c = prism::rt::mem_cmp(a.ptr, b.ptr, m);
        if (c != 0) return c;
    }
    return (a.len < b.len) ? -1 : (a.len > b.len ? 1 : 0);
}

} // namespace prism::ds

#endif // PRISM_NATIVE_KERNELS_COMMON_DS_HPP
