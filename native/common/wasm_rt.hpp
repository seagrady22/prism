// Freestanding 0-import runtime helpers (strictly guarded for __wasm__ and shared IEEE math).
#ifndef PRISM_NATIVE_COMMON_WASM_RT_HPP
#define PRISM_NATIVE_COMMON_WASM_RT_HPP

#include <stddef.h>
#include <stdint.h>

#if defined(__wasm__)
#  include <stddef.h>
#else
#  include <cmath>
#  include <cstdlib>
#  include <cstring>
#endif

namespace prism::rt {

inline double fabs_d(double x) noexcept {
#if defined(__wasm__)
    return __builtin_fabs(x);
#else
    return std::fabs(x);
#endif
}

inline double sqrt_d(double x) noexcept {
#if defined(__wasm__)
    return __builtin_sqrt(x);
#else
    return std::sqrt(x);
#endif
}

inline double copysign_d(double x, double y) noexcept {
#if defined(__wasm__)
    return __builtin_copysign(x, y);
#else
    return std::copysign(x, y);
#endif
}

inline double floor_d(double x) noexcept {
#if defined(__wasm__)
    return __builtin_floor(x);
#else
    return std::floor(x);
#endif
}

inline double ceil_d(double x) noexcept {
#if defined(__wasm__)
    return __builtin_ceil(x);
#else
    return std::ceil(x);
#endif
}

// IEEE-754 banker's rounding (round half to even), independent of ambient fesetround().
inline double round_even_d(double x) noexcept {
    const double ax = fabs_d(x);
    if (ax >= 4503599627370496.0 || ax != ax) { // 2^52 or NaN
        return x;
    }
    double fl = floor_d(x);
    double diff = x - fl;
    double res = fl;
    if (diff > 0.5) {
        res = fl + 1.0;
    } else if (diff == 0.5) {
        // Choose even neighbor.
        double half = fl * 0.5;
        if (floor_d(half) != half) {
            res = fl + 1.0;
        }
    }
    return copysign_d(res, x);
}

// Error-free Dekker TwoProd (exact in IEEE-754 binary64 for normal finite values, 0-import WASM safe).
inline void two_prod(double a, double b, double& p, double& err) noexcept {
    p = a * b;
    static constexpr double kSplit = 134217729.0; // 2^27 + 1
    const double ca = kSplit * a;
    const double a_hi = ca - (ca - a);
    const double a_lo = a - a_hi;
    const double cb = kSplit * b;
    const double b_hi = cb - (cb - b);
    const double b_lo = b - b_hi;
    err = ((a_hi * b_hi - p) + a_hi * b_lo + a_lo * b_hi) + a_lo * b_lo;
}

// Matches Python's exact round(x, ndigits) using Dekker TwoProd residual at half-integers
// (fixes cases like 13.05 * 10.0 == 130.5 + 7.1e-15 -> 13.1 instead of 13.0).
inline double round_ndigits(double x, int ndigits) noexcept {
    static constexpr double kPow10[7] = {1.0, 10.0, 100.0, 1000.0, 10000.0, 100000.0, 1000000.0};
    if (ndigits <= 0) {
        return round_even_d(x);
    }
    if (ndigits >= 7) {
        return x;
    }
    const double ax = fabs_d(x);
    if (ax != ax || ax >= 1e9) {
        return x;
    }
    const double s = kPow10[ndigits];
    double p = 0.0, err = 0.0;
    two_prod(ax, s, p, err);
    const double fl = floor_d(p);
    const double rem = p - fl;
    if (rem > 0.5) {
        return copysign_d((fl + 1.0) / s, x);
    }
    if (rem < 0.5) {
        return copysign_d(fl / s, x);
    }
    // Exact tie on p: break tie using exact TwoProd residual `err` before round-to-even.
    double res = fl;
    if (err > 0.0) {
        res = fl + 1.0;
    } else if (err == 0.0) {
        const double half = fl * 0.5;
        if (floor_d(half) != half) {
            res = fl + 1.0;
        }
    }
    return copysign_d(res / s, x);
}

inline double hypot_d(double x, double y) noexcept {
#if defined(__wasm__)
    const double ax = fabs_d(x);
    const double ay = fabs_d(y);
    const double inf = __builtin_inf();
    if (ax == inf || ay == inf) {
        return inf;
    }
    if (ax != ax || ay != ay) {
        return __builtin_nan("");
    }
    double hi = ax;
    double lo = ay;
    if (hi < lo) {
        hi = ay;
        lo = ax;
    }
    if (hi == 0.0) {
        return 0.0;
    }
    const double r = lo / hi;
    return hi * sqrt_d(1.0 + r * r);
#else
    return std::hypot(x, y);
#endif
}

// Bit-exact double <-> uint64_t conversion without UB.
inline uint64_t double_to_bits(double x) noexcept {
    uint64_t u = 0;
#if defined(__wasm__)
    __builtin_memcpy(&u, &x, sizeof(u));
#else
    std::memcpy(&u, &x, sizeof(u));
#endif
    return u;
}

inline double bits_to_double(uint64_t u) noexcept {
    double x = 0.0;
#if defined(__wasm__)
    __builtin_memcpy(&x, &u, sizeof(x));
#else
    std::memcpy(&x, &u, sizeof(x));
#endif
    return x;
}

// High-precision IEEE-754 log2(x) for x > 0 (error < 1e-15 across normal & subnormal range).
inline double log2_d(double x) noexcept {
#if defined(__wasm__)
    if (!(x == x)) {
        return x; // NaN
    }
    if (x == __builtin_inf()) {
        return x;
    }
    if (x <= 0.0) {
        return x == 0.0 ? -__builtin_inf() : __builtin_nan("");
    }
    uint64_t bits = double_to_bits(x);
    int64_t exp = static_cast<int64_t>((bits >> 52) & 0x7ffULL) - 1023;
    if (exp == -1023) {
        // Subnormal: normalize by scaling by 2^54.
        x *= 18014398509481984.0;
        bits = double_to_bits(x);
        exp = static_cast<int64_t>((bits >> 52) & 0x7ffULL) - 1023 - 54;
    }
    // Extract mantissa m in [1, 2), shift to [sqrt(0.5), sqrt(2)) for tiny z.
    uint64_t mbits = (bits & 0x000fffffffffffffULL) | 0x3ff0000000000000ULL;
    double m = bits_to_double(mbits);
    if (m > 1.4142135623730950488) {
        m *= 0.5;
        exp += 1;
    }
    // ln(m) = 2 * atanh(z) = 2*z*sum_{k=0}^{10} z^(2k)/(2k+1); remainder < 2e-17 at |z| <= 0.1716.
    const double z = (m - 1.0) / (m + 1.0);
    const double z2 = z * z;
    double poly = 1.0 / 21.0;
    poly = poly * z2 + 1.0 / 19.0;
    poly = poly * z2 + 1.0 / 17.0;
    poly = poly * z2 + 1.0 / 15.0;
    poly = poly * z2 + 1.0 / 13.0;
    poly = poly * z2 + 1.0 / 11.0;
    poly = poly * z2 + 1.0 / 9.0;
    poly = poly * z2 + 1.0 / 7.0;
    poly = poly * z2 + 1.0 / 5.0;
    poly = poly * z2 + 1.0 / 3.0;
    poly = poly * z2 + 1.0;
    const double ln_m = 2.0 * z * poly;
    static constexpr double kInvLn2 = 1.442695040888963407359924681001892137;
    return static_cast<double>(exp) + ln_m * kInvLn2;
#else
    return std::log2(x);
#endif
}

inline void* mem_copy(void* dst, const void* src, size_t n) noexcept {
#if defined(__wasm__)
    uint8_t* d = static_cast<uint8_t*>(dst);
    const uint8_t* s = static_cast<const uint8_t*>(src);
    for (size_t i = 0; i < n; ++i) d[i] = s[i];
    return dst;
#else
    return std::memcpy(dst, src, n);
#endif
}

inline void* mem_set(void* dst, int v, size_t n) noexcept {
#if defined(__wasm__)
    uint8_t* d = static_cast<uint8_t*>(dst);
    const uint8_t bv = static_cast<uint8_t>(v);
    for (size_t i = 0; i < n; ++i) d[i] = bv;
    return dst;
#else
    return std::memset(dst, v, n);
#endif
}

inline int mem_cmp(const void* a, const void* b, size_t n) noexcept {
#if defined(__wasm__)
    const uint8_t* pa = static_cast<const uint8_t*>(a);
    const uint8_t* pb = static_cast<const uint8_t*>(b);
    for (size_t i = 0; i < n; ++i) {
        if (pa[i] != pb[i]) return static_cast<int>(pa[i]) - static_cast<int>(pb[i]);
    }
    return 0;
#else
    return std::memcmp(a, b, n);
#endif
}

inline size_t c_strlen(const char* s) noexcept {
    size_t n = 0;
    while (s[n] != '\0') ++n;
    return n;
}

#if defined(__wasm__)
// Deterministic linear-memory bump + freelist allocator (0 host imports).
// Exported symbols only under __wasm__ so native multi-threaded servers stay lock/race-free.
extern "C" unsigned char __heap_base;

struct FreeBlock {
    size_t size;
    FreeBlock* next;
};

struct WasmArenaState {
    uintptr_t cur;
    uintptr_t end;
    FreeBlock* free_head;
};

inline WasmArenaState& wasm_state() noexcept {
    static WasmArenaState st{0, 0, nullptr};
    return st;
}

inline void wasm_init_if_needed(WasmArenaState& st) noexcept {
    if (st.cur == 0) {
        uintptr_t base = (reinterpret_cast<uintptr_t>(&__heap_base) + 15u) & ~uintptr_t(15u);
        size_t pages = __builtin_wasm_memory_size(0);
        uintptr_t end = pages * 65536u;
        st.cur = base;
        st.end = end;
        st.free_head = nullptr;
    }
}

inline void* wasm_alloc(size_t size) noexcept {
    if (size == 0) size = 1;
    // Align up to 16 bytes, store header (16 bytes) with payload size.
    constexpr size_t kHdr = 16u;
    size_t aligned = (size + 15u) & ~size_t(15u);
    if (aligned < size || aligned > (size_t(-1) - kHdr)) return nullptr;
    size_t total = aligned + kHdr;

    WasmArenaState& st = wasm_state();
    wasm_init_if_needed(st);

    // First-fit freelist reuse
    FreeBlock** prev = &st.free_head;
    for (FreeBlock* blk = st.free_head; blk != nullptr; blk = blk->next) {
        if (blk->size >= total) {
            *prev = blk->next;
            uint8_t* raw = reinterpret_cast<uint8_t*>(blk);
            *reinterpret_cast<size_t*>(raw) = blk->size;
            return raw + kHdr;
        }
        prev = &blk->next;
    }

    if (st.cur + total < st.cur) return nullptr;
    if (st.cur + total > st.end) {
        constexpr size_t kMaxPages = 16384u; // hard 1 GiB total linear memory cap (matches --max-memory)
        const size_t cur_pages = __builtin_wasm_memory_size(0);
        if (cur_pages >= kMaxPages) return nullptr;
        const size_t need = (st.cur + total) - st.end;
        const size_t grow_pages = (need + 65535u) / 65536u;
        if (grow_pages > kMaxPages - cur_pages) return nullptr;
        const size_t prev_pages = __builtin_wasm_memory_grow(0, grow_pages);
        if (prev_pages == size_t(-1) || prev_pages + grow_pages > kMaxPages) return nullptr;
        st.end = (prev_pages + grow_pages) * 65536u;
    }
    uint8_t* raw = reinterpret_cast<uint8_t*>(st.cur);
    st.cur += total;
    *reinterpret_cast<size_t*>(raw) = total;
    return raw + kHdr;
}

inline void wasm_free(void* ptr) noexcept {
    if (!ptr) return;
    constexpr size_t kHdr = 16u;
    uint8_t* raw = static_cast<uint8_t*>(ptr) - kHdr;
    size_t total = *reinterpret_cast<size_t*>(raw);
    if (total < kHdr + 16u) return;
    WasmArenaState& st = wasm_state();
    auto* blk = reinterpret_cast<FreeBlock*>(raw);
    blk->size = total;
    blk->next = st.free_head;
    st.free_head = blk;
}

inline void wasm_reset() noexcept {
    WasmArenaState& st = wasm_state();
    uintptr_t base = (reinterpret_cast<uintptr_t>(&__heap_base) + 15u) & ~uintptr_t(15u);
    size_t pages = __builtin_wasm_memory_size(0);
    st.cur = base;
    st.end = pages * 65536u;
    st.free_head = nullptr;
}
#endif

#if defined(PRISM_TEST_OOM_HOOK)
// Test-only deterministic allocation failure hook (never defined in library/WASM builds).
struct TestOomState {
    bool active;
    size_t fail_at;
    size_t count;
};
inline TestOomState& test_oom_state() noexcept {
    static TestOomState st{false, 0, 0};
    return st;
}
#endif

inline void* alloc_bytes(size_t size) noexcept {
#if defined(PRISM_TEST_OOM_HOOK)
    {
        TestOomState& st = test_oom_state();
        const size_t idx = st.count++;
        if (st.active && idx == st.fail_at) {
            return nullptr;
        }
    }
#endif
#if defined(__wasm__)
    return wasm_alloc(size);
#else
    return std::malloc(size == 0 ? 1 : size);
#endif
}

inline void free_bytes(void* ptr) noexcept {
#if defined(__wasm__)
    wasm_free(ptr);
#else
    std::free(ptr);
#endif
}

} // namespace prism::rt

#endif // PRISM_NATIVE_COMMON_WASM_RT_HPP
