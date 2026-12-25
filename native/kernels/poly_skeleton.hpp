// Stage 8c: Polyglot skeletonizers (C++20, Rust, TS/JS, Go, Zig, Markdown)
// Zero-STL, zero-exception, libc-only C++20 + 0-import WASM safe.
// Exact A+B+C = P parity with prism/lang_builtin.py + fused infer_llm_band & optional terms.
#ifndef PRISM_NATIVE_KERNELS_POLY_SKELETON_HPP
#define PRISM_NATIVE_KERNELS_POLY_SKELETON_HPP

#include "ast_skeleton.hpp"

namespace prism::poly_skel {

using prism::ast_ir::LineSpan;
using prism::ast_ir::is_py_alpha_cp;
using prism::ast_ir::ltrim_py_space;
using prism::ast_ir::span_eq_cstr;
using prism::ast_ir::str_append_bytes;
using prism::ast_ir::str_append_char;
using prism::ast_ir::str_append_cstr;
using prism::ast_ir::str_append_span;
using prism::ast_ir::str_append_u32_dec;
using prism::ast_ir::trim_py_space;
using prism::ast_skel::SkelEventScratch;
using prism::ast_skel::clip_sig;
using prism::ast_skel::make_event_raw;
using prism::ds::Buf;
using prism::ds::ByteSpan;

static constexpr uint32_t kMaxNestDepth = 256u;

// ---------------- Shared UTF-8 / string / whitespace primitives ----------------

inline bool is_valid_utf8(ByteSpan s) noexcept {
    if (s.len == 0u) return true;
    if (!s.ptr) return false;
    const uint8_t* p = s.ptr;
    const size_t n = s.len;
    size_t i = 0u;
    while (i < n) {
        const uint8_t b0 = p[i];
        if (b0 < 0x80u) {
            ++i;
            continue;
        }
        if (b0 >= 0xC2u && b0 <= 0xDFu) {
            if (i + 1u >= n || (p[i + 1u] & 0xC0u) != 0x80u) return false;
            i += 2u;
        } else if (b0 >= 0xE0u && b0 <= 0xEFu) {
            if (i + 2u >= n) return false;
            const uint8_t b1 = p[i + 1u], b2 = p[i + 2u];
            if ((b1 & 0xC0u) != 0x80u || (b2 & 0xC0u) != 0x80u) return false;
            if (b0 == 0xE0u && b1 < 0xA0u) return false;
            if (b0 == 0xEDu && b1 >= 0xA0u) return false; // UTF-16 surrogate
            i += 3u;
        } else if (b0 >= 0xF0u && b0 <= 0xF4u) {
            if (i + 3u >= n) return false;
            const uint8_t b1 = p[i + 1u], b2 = p[i + 2u], b3 = p[i + 3u];
            if ((b1 & 0xC0u) != 0x80u || (b2 & 0xC0u) != 0x80u || (b3 & 0xC0u) != 0x80u) return false;
            if (b0 == 0xF0u && b1 < 0x90u) return false;
            if (b0 == 0xF4u && b1 >= 0x90u) return false;
            i += 4u;
        } else {
            return false;
        }
    }
    return true;
}

inline bool has_utf8_bom(ByteSpan s) noexcept {
    return s.len >= 3u && s.ptr[0] == 0xEFu && s.ptr[1] == 0xBBu && s.ptr[2] == 0xBFu;
}

inline bool split_lines_strict(
    ByteSpan src,
    Buf<LineSpan>& lines,
    bool* out_all_lf,
    bool* out_has_extra
) noexcept {
    lines.clear();
    bool all_lf = true;
    bool has_extra = false;
    if (src.len == 0u) {
        *out_all_lf = true;
        *out_has_extra = false;
        return true;
    }
    size_t hint = src.len / 32u + 8u;
    if (hint > 16384u) hint = 16384u;
    if (!lines.reserve(hint)) return false;

    const uint8_t* p = src.ptr;
    const size_t n = src.len;
    size_t ls = 0u;
    size_t i = 0u;
    bool ended_break = false;
    while (i < n) {
        const uint8_t c = p[i];
        if (c == '\n') {
            if (!lines.push(LineSpan{ls, i})) return false;
            ++i;
            ls = i;
            ended_break = true;
        } else if (c == '\r') {
            all_lf = false;
            if (!lines.push(LineSpan{ls, i})) return false;
            if (i + 1u < n && p[i + 1u] == '\n') i += 2u;
            else ++i;
            ls = i;
            ended_break = true;
        } else {
            if (c < 0x20u) {
                if (c == 0x0Bu || c == 0x0Cu || (c >= 0x1Cu && c <= 0x1Eu)) has_extra = true;
            } else if (c == 0xC2u && i + 1u < n && p[i + 1u] == 0x85u) {
                has_extra = true;
            } else if (c == 0xE2u && i + 2u < n && p[i + 1u] == 0x80u &&
                       (p[i + 2u] == 0xA8u || p[i + 2u] == 0xA9u)) {
                has_extra = true;
            }
            ++i;
            ended_break = false;
        }
    }
    if (!ended_break) {
        if (!lines.push(LineSpan{ls, n})) return false;
    }
    *out_all_lf = all_lf;
    *out_has_extra = has_extra;
    return true;
}

inline ByteSpan line_at(ByteSpan src, const Buf<LineSpan>& lines, size_t idx0) noexcept {
    LineSpan ls = lines.data[idx0];
    return ByteSpan{src.ptr + ls.start, ls.end - ls.start};
}

inline ByteSpan rtrim_py_space(ByteSpan s) noexcept {
    size_t hi = s.len;
    while (hi > 0u) {
        const uint8_t b = s.ptr[hi - 1u];
        if (b < 0x80u) {
            if (prism::ds::is_py_space(b)) { --hi; continue; }
            break;
        }
        size_t st = hi - 1u;
        while (st > 0u && (s.ptr[st] & 0xC0u) == 0x80u) --st;
        size_t tmp = st;
        uint32_t cp = prism::ds::utf8_next(s.ptr, hi, tmp);
        if (prism::ds::is_py_space(cp)) hi = st;
        else break;
    }
    return ByteSpan{s.ptr, hi};
}

inline bool first_cp_is_space(ByteSpan s) noexcept {
    if (s.len == 0u) return false;
    if (s.ptr[0] < 0x80u) return prism::ds::is_py_space(s.ptr[0]);
    size_t p = 0u;
    return prism::ds::is_py_space(prism::ds::utf8_next(s.ptr, s.len, p));
}

inline void leading_space_info(ByteSpan s, size_t* out_bytes, size_t* out_cps) noexcept {
    size_t pos = 0u;
    size_t cps = 0u;
    while (pos < s.len) {
        if (s.ptr[pos] < 0x80u) {
            if (!prism::ds::is_py_space(s.ptr[pos])) break;
            ++pos;
            ++cps;
        } else {
            size_t nxt = pos;
            uint32_t cp = prism::ds::utf8_next(s.ptr, s.len, nxt);
            if (!prism::ds::is_py_space(cp)) break;
            pos = nxt;
            ++cps;
        }
    }
    *out_bytes = pos;
    *out_cps = cps;
}

inline size_t find_bytes(ByteSpan hay, const char* needle, size_t nlen, size_t start = 0u) noexcept {
    if (nlen == 0u) return start <= hay.len ? start : static_cast<size_t>(-1);
    if (!hay.ptr || start > hay.len || hay.len - start < nlen) return static_cast<size_t>(-1);
    const uint8_t c0 = static_cast<uint8_t>(needle[0]);
    const size_t lim = hay.len - nlen;
    for (size_t i = start; i <= lim; ++i) {
        if (hay.ptr[i] == c0 && (nlen == 1u || prism::rt::mem_cmp(hay.ptr + i, needle, nlen) == 0)) {
            return i;
        }
    }
    return static_cast<size_t>(-1);
}

inline size_t find_byte(ByteSpan hay, uint8_t b, size_t start = 0u) noexcept {
    for (size_t i = start; i < hay.len; ++i) {
        if (hay.ptr[i] == b) return i;
    }
    return static_cast<size_t>(-1);
}

inline ByteSpan split_before_slash2(ByteSpan ln) noexcept {
    size_t p = find_bytes(ln, "//", 2u, 0u);
    return (p == static_cast<size_t>(-1)) ? ln : ByteSpan{ln.ptr, p};
}

inline bool is_ascii_id_start(uint8_t c) noexcept {
    return prism::ds::is_ascii_alpha(c) || c == '_';
}

inline bool is_ascii_id_cont(uint8_t c) noexcept {
    return prism::ds::is_ascii_alnum(c) || c == '_';
}

inline bool is_ts_id_start(uint8_t c) noexcept {
    return prism::ds::is_ascii_alpha(c) || c == '_' || c == '$';
}

inline bool is_ts_id_cont(uint8_t c) noexcept {
    return prism::ds::is_ascii_alnum(c) || c == '_' || c == '$';
}

// Unicode version mode relative to embedded Python 3.15 (Unicode 17.0) tables:
//   0 = exact Py3.15 (Unicode 17.0)
//   1 = legacy Python < 3.15 (Unicode 13.0..16.0; proven subset of 17.0 with 0 diffs < 0x0870)
//   2 = future Python > 3.15 (Unicode > 17.0; fail closed on any non-ASCII >= 0x80 predicate hit)
struct UniCheck {
    uint8_t mode = 0u;
    bool unsupported = false;

    inline bool check_safe(uint32_t cp, bool positive) noexcept {
        if (cp < 0x80u || mode == 0u) return true;
        if (mode == 2u || (cp >= 0x0870u && positive)) {
            unsupported = true;
            return false;
        }
        return true;
    }

    inline bool is_word(uint32_t cp) noexcept {
        if (cp < 0x80u) return prism::ds::is_ascii_word(static_cast<uint8_t>(cp));
        bool w = prism::ds::is_py_word_cp(cp);
        if (!check_safe(cp, w)) return false;
        return w;
    }

    inline bool is_alpha(uint32_t cp) noexcept {
        if (cp < 0x80u) return prism::ds::is_ascii_alpha(static_cast<uint8_t>(cp));
        bool a = is_py_alpha_cp(cp);
        if (!check_safe(cp, a)) return false;
        return a;
    }

    inline bool is_isdigit(uint32_t cp) noexcept {
        if (cp < 0x80u) return prism::ds::is_ascii_digit(static_cast<uint8_t>(cp));
        bool d = prism::ds::is_py_isdigit_cp(cp);
        if (!check_safe(cp, d)) return false;
        return d;
    }

    inline bool is_decimal(uint32_t cp) noexcept {
        if (cp < 0x80u) return prism::ds::is_ascii_digit(static_cast<uint8_t>(cp));
        bool d = prism::ds::is_py_decimal_cp(cp);
        if (!check_safe(cp, d)) return false;
        return d;
    }

    inline bool is_alnum(uint32_t cp) noexcept {
        if (cp < 0x80u) return prism::ds::is_ascii_alnum(static_cast<uint8_t>(cp));
        bool a = is_py_alpha_cp(cp);
        bool d = a ? false : prism::ds::is_py_isdigit_cp(cp);
        if (a || d) {
            if (!check_safe(cp, true)) return false;
            return true;
        }
        // Non-ASCII non-alpha non-digit could be Unicode isnumeric() (e.g. U+00BD '½'). Fail closed.
        unsupported = true;
        return false;
    }
};

inline uint32_t prev_utf8_cp(const uint8_t* p, size_t pos) noexcept {
    size_t st = pos - 1u;
    while (st > 0u && (p[st] & 0xC0u) == 0x80u) --st;
    size_t tmp = st;
    return prism::ds::utf8_next(p, pos, tmp);
}

inline bool clip_n_cp(ByteSpan in, size_t max_cp, Buf<uint8_t>& out) noexcept {
    out.clear();
    size_t pos = 0u, cps = 0u;
    while (pos < in.len && cps < max_cp) {
        if (in.ptr[pos] < 0x80u) {
            ++pos;
        } else {
            prism::ds::utf8_next(in.ptr, in.len, pos);
        }
        ++cps;
    }
    return str_append_bytes(out, in.ptr, pos);
}

inline bool append_clean_slug(
    ByteSpan raw,
    bool allow_underscore,
    bool to_lower,
    char sep,
    Buf<uint8_t>& out
) noexcept {
    out.clear();
    bool need_sep = false;
    bool emitted = false;
    size_t pos = 0u;
    while (pos < raw.len) {
        uint8_t b = raw.ptr[pos];
        if (b < 0x80u) {
            ++pos;
            bool ok = (b >= 'a' && b <= 'z') || (b >= '0' && b <= '9') ||
                      (!to_lower && b >= 'A' && b <= 'Z') ||
                      (to_lower && b >= 'A' && b <= 'Z') ||
                      (allow_underscore && b == '_');
            if (ok) {
                if (need_sep && emitted) {
                    if (!out.push(static_cast<uint8_t>(sep))) return false;
                }
                need_sep = false;
                emitted = true;
                uint8_t ch = to_lower ? prism::ds::ascii_lower(b) : b;
                if (!out.push(ch)) return false;
            } else {
                need_sep = true;
            }
        } else {
            uint32_t cp = prism::ds::utf8_next(raw.ptr, raw.len, pos);
            if (to_lower && cp == 0x0130u) { // 'İ'.lower() == 'i' + '\u0307'
                if (need_sep && emitted) {
                    if (!out.push(static_cast<uint8_t>(sep))) return false;
                }
                if (!out.push('i')) return false;
                emitted = true;
                need_sep = true; // combining dot U+0307 is non-[a-z0-9]
            } else if (to_lower && cp == 0x212Au) { // 'K'.lower() == 'k'
                if (need_sep && emitted) {
                    if (!out.push(static_cast<uint8_t>(sep))) return false;
                }
                if (!out.push('k')) return false;
                emitted = true;
                need_sep = false;
            } else {
                need_sep = true;
            }
        }
    }
    // Match trailing `.strip(sep)` (important when allow_underscore && sep == '_')
    while (out.len > 0u && out.data[out.len - 1u] == static_cast<uint8_t>(sep)) --out.len;
    size_t lead = 0u;
    while (lead < out.len && out.data[lead] == static_cast<uint8_t>(sep)) ++lead;
    if (lead > 0u) {
        size_t rem = out.len - lead;
        for (size_t i = 0u; i < rem; ++i) out.data[i] = out.data[lead + i];
        out.len = rem;
    }
    return true;
}

// ---------------- Arena-backed SeenSet with tombstones ----------------

struct SeenSet {
    struct Slot {
        uint64_t hash = 0;
        uint32_t off = 0;
        uint32_t len = 0;
        uint8_t state = 0; // 0=empty, 1=live, 2=deleted
    };

    Buf<uint8_t> arena;
    Buf<Slot> table;
    size_t live = 0u;
    size_t used = 0u; // live + deleted

    SeenSet() noexcept = default;
    ~SeenSet() noexcept = default;
    SeenSet(const SeenSet&) = delete;
    SeenSet& operator=(const SeenSet&) = delete;
    SeenSet(SeenSet&&) noexcept = default;
    SeenSet& operator=(SeenSet&&) noexcept = default;

    void clear() noexcept {
        arena.clear();
        if (table.data && table.len > 0u) {
            prism::rt::mem_set(table.data, 0, table.len * sizeof(Slot));
        }
        live = 0u;
        used = 0u;
    }

    bool rehash(size_t ncap) noexcept {
        if (ncap < 64u) ncap = 64u;
        Buf<Slot> nt;
        if (!nt.resize_zero(ncap)) return false;
        const size_t mask = ncap - 1u;
        for (size_t i = 0u; i < table.len; ++i) {
            if (table.data[i].state != 1u) continue;
            size_t s = static_cast<size_t>(table.data[i].hash) & mask;
            while (nt.data[s].state == 1u) s = (s + 1u) & mask;
            nt.data[s] = table.data[i];
        }
        table = static_cast<Buf<Slot>&&>(nt);
        used = live;
        return true;
    }

    bool contains(ByteSpan k) const noexcept {
        if (table.len == 0u || live == 0u) return false;
        const uint64_t h = prism::ds::fnv1a_bytes(k.ptr, k.len);
        const size_t mask = table.len - 1u;
        size_t s = static_cast<size_t>(h) & mask;
        while (table.data[s].state != 0u) {
            const Slot& e = table.data[s];
            if (e.state == 1u && e.hash == h && e.len == k.len &&
                (k.len == 0u || prism::rt::mem_cmp(arena.data + e.off, k.ptr, k.len) == 0)) {
                return true;
            }
            s = (s + 1u) & mask;
        }
        return false;
    }

    bool insert(ByteSpan k) noexcept {
        if (table.len == 0u) {
            if (!rehash(64u)) return false;
        } else if ((used + 1u) * 10u >= table.len * 7u) {
            size_t ncap = (live * 2u >= table.len) ? (table.len * 2u) : table.len;
            if (ncap < table.len || !rehash(ncap)) return false;
        }
        const uint64_t h = prism::ds::fnv1a_bytes(k.ptr, k.len);
        const size_t mask = table.len - 1u;
        size_t s = static_cast<size_t>(h) & mask;
        size_t first_del = static_cast<size_t>(-1);
        while (table.data[s].state != 0u) {
            const Slot& e = table.data[s];
            if (e.state == 1u) {
                if (e.hash == h && e.len == k.len &&
                    (k.len == 0u || prism::rt::mem_cmp(arena.data + e.off, k.ptr, k.len) == 0)) {
                    return true;
                }
            } else if (first_del == static_cast<size_t>(-1)) {
                first_del = s;
            }
            s = (s + 1u) & mask;
        }
        if (arena.len > 0xFFFFFFFFu || k.len > 0xFFFFFFFFu || arena.len + k.len > 0xFFFFFFFFu) {
            return false;
        }
        const uint32_t off = static_cast<uint32_t>(arena.len);
        if (!str_append_span(arena, k)) return false;
        const size_t dst = (first_del != static_cast<size_t>(-1)) ? first_del : s;
        if (table.data[dst].state == 0u) ++used;
        table.data[dst] = Slot{h, off, static_cast<uint32_t>(k.len), 1u};
        ++live;
        return true;
    }

    void erase(ByteSpan k) noexcept {
        if (table.len == 0u || live == 0u) return;
        const uint64_t h = prism::ds::fnv1a_bytes(k.ptr, k.len);
        const size_t mask = table.len - 1u;
        size_t s = static_cast<size_t>(h) & mask;
        while (table.data[s].state != 0u) {
            Slot& e = table.data[s];
            if (e.state == 1u && e.hash == h && e.len == k.len &&
                (k.len == 0u || prism::rt::mem_cmp(arena.data + e.off, k.ptr, k.len) == 0)) {
                e.state = 2u;
                --live;
                return;
            }
            s = (s + 1u) & mask;
        }
    }
};

// ---------------- Two-phase PolyRawEvent builder ----------------

struct PolyRawEvent {
    uint32_t eid_off = 0u;
    uint32_t eid_len = 0u;
    uint32_t kind_off = 0u;
    uint32_t kind_len = 0u;
    uint32_t sig_off = 0u;
    uint32_t sig_len = 0u;
    uint32_t start_line = 0u;
    uint32_t end_line = 0u;
    uint32_t container_end_line = 0u;
    uint32_t orig_eid_len_for_toks = 0u;
    int8_t override_band_id = -1; // -1 => infer_se_band_with_path, 0..11 => explicit
    uint8_t is_fnptr = 0u;
};

struct PolyBuilder {
    Buf<PolyRawEvent> evs;
    Buf<uint8_t> str_arena;
    SeenSet seen;
    Buf<uint8_t> tmp_eid;

    PolyBuilder() noexcept = default;
    ~PolyBuilder() noexcept = default;
    PolyBuilder(const PolyBuilder&) = delete;
    PolyBuilder& operator=(const PolyBuilder&) = delete;
    PolyBuilder(PolyBuilder&&) noexcept = default;
    PolyBuilder& operator=(PolyBuilder&&) noexcept = default;

    void clear() noexcept {
        evs.clear();
        str_arena.clear();
        seen.clear();
        tmp_eid.clear();
    }

    ByteSpan str_of(uint32_t off, uint32_t len) const noexcept {
        return ByteSpan{len ? (str_arena.data + off) : nullptr, len};
    }

    bool alloc_str(ByteSpan s, uint32_t* out_off, uint32_t* out_len) noexcept {
        if (str_arena.len > 0xFFFFFFFFu || s.len > 0xFFFFFFFFu || str_arena.len + s.len > 0xFFFFFFFFu) {
            return false;
        }
        *out_off = static_cast<uint32_t>(str_arena.len);
        *out_len = static_cast<uint32_t>(s.len);
        return str_append_span(str_arena, s);
    }

    bool make_raw(
        ByteSpan eid,
        ByteSpan kind,
        uint32_t start_line,
        uint32_t end_line,
        ByteSpan sig,
        int8_t override_band_id,
        uint32_t container_end_line,
        PolyRawEvent* out_ev
    ) noexcept {
        PolyRawEvent e{};
        e.start_line = start_line;
        e.end_line = end_line;
        e.container_end_line = container_end_line;
        e.override_band_id = override_band_id;
        if (!alloc_str(eid, &e.eid_off, &e.eid_len)) return false;
        if (!alloc_str(kind, &e.kind_off, &e.kind_len)) return false;
        if (!alloc_str(sig, &e.sig_off, &e.sig_len)) return false;
        *out_ev = e;
        return true;
    }

    bool push_raw(
        ByteSpan eid,
        ByteSpan kind,
        uint32_t start_line,
        uint32_t end_line,
        ByteSpan sig,
        int8_t override_band_id,
        uint32_t container_end_line = 0u
    ) noexcept {
        PolyRawEvent e{};
        if (!make_raw(eid, kind, start_line, end_line, sig, override_band_id, container_end_line, &e)) {
            return false;
        }
        return evs.push(e);
    }

    bool insert_at(size_t pos, const PolyRawEvent& e) noexcept {
        if (pos > evs.len) pos = evs.len;
        if (!evs.reserve(evs.len + 1u)) return false;
        for (size_t k = evs.len; k > pos; --k) {
            evs.data[k] = evs.data[k - 1u];
        }
        evs.data[pos] = e;
        ++evs.len;
        return true;
    }

    // Standard `eid = base; if eid in seen: eid += "@L{start}"; seen.add(eid)`
    bool make_unique_eid(ByteSpan base, uint32_t start_line, Buf<uint8_t>& out_eid) noexcept {
        out_eid.clear();
        if (!str_append_span(out_eid, base)) return false;
        if (seen.contains(ByteSpan{out_eid.data, out_eid.len})) {
            if (!str_append_cstr(out_eid, "@L") || !str_append_u32_dec(out_eid, start_line)) return false;
        }
        return seen.insert(ByteSpan{out_eid.data, out_eid.len});
    }

    bool make_unique_colon_eid(ByteSpan path, ByteSpan name, uint32_t start_line, Buf<uint8_t>& out_eid) noexcept {
        out_eid.clear();
        if (!str_append_span(out_eid, path) || !str_append_cstr(out_eid, "::") || !str_append_span(out_eid, name)) {
            return false;
        }
        if (seen.contains(ByteSpan{out_eid.data, out_eid.len})) {
            if (!str_append_cstr(out_eid, "@L") || !str_append_u32_dec(out_eid, start_line)) return false;
        }
        return seen.insert(ByteSpan{out_eid.data, out_eid.len});
    }

    PrismStatus finalize(
        ByteSpan path,
        ByteSpan src,
        const Buf<LineSpan>& src_lines,
        bool src_all_lf,
        bool src_has_extra_delim,
        uint32_t options,
        SkelEventScratch& sc,
        PrismSkelBatchOut* out
    ) noexcept {
        out->items = nullptr;
        out->count = 0u;
        out->str_buf = nullptr;
        out->str_len = 0u;
        if (evs.len == 0u) return PRISM_OK;

        sc.llm_eligible = ((options & PRISM_SKEL_OPT_LLM_BAND) != 0u) && !src_has_extra_delim;
        bool need_path_info = false;
        for (size_t i = 0u; i < evs.len; ++i) {
            if (evs.data[i].override_band_id < 0) {
                need_path_info = true;
                break;
            }
        }
        if (need_path_info) {
            if (!prism::skel::init_path_band_info(path, &sc.path_info)) return PRISM_ERR_NOMEM;
        }

        Buf<PrismSkelItem> items;
        Buf<uint8_t> pool;
        size_t ihint = evs.len < 65536u ? evs.len : 65536u;
        size_t phint = ihint * 64u + 128u;
        if (phint > 4194304u) phint = 4194304u;
        if (!items.reserve(ihint) || !pool.reserve(phint)) return PRISM_ERR_NOMEM;

        for (size_t i = 0u; i < evs.len; ++i) {
            const PolyRawEvent& e = evs.data[i];
            if (!make_event_raw(
                    path, src, src_lines, src_all_lf,
                    e.override_band_id >= 0,
                    static_cast<uint8_t>(e.override_band_id >= 0 ? e.override_band_id : 0),
                    str_of(e.eid_off, e.eid_len),
                    str_of(e.kind_off, e.kind_len),
                    e.start_line,
                    e.end_line,
                    str_of(e.sig_off, e.sig_len),
                    e.container_end_line,
                    e.orig_eid_len_for_toks,
                    options,
                    sc,
                    items,
                    pool
                )) {
                return PRISM_ERR_NOMEM;
            }
        }
        if (items.len > 0u) {
            out->items = items.data;
            out->count = items.len;
            items.data = nullptr; items.len = 0u; items.cap = 0u;
        }
        if (pool.len > 0u) {
            out->str_buf = pool.data;
            out->str_len = pool.len;
            pool.data = nullptr; pool.len = 0u; pool.cap = 0u;
        }
        return PRISM_OK;
    }
};

// Stable merge sort by start_line for Rust `events.sort(key=lambda ev: ev.start_line)`.
inline bool stable_sort_events_by_start(Buf<PolyRawEvent>& evs) noexcept {
    const size_t n = evs.len;
    if (n <= 1u) return true;
    Buf<PolyRawEvent> tmp;
    if (!tmp.reserve(n)) return false;
    tmp.len = n;
    for (size_t width = 1u; width < n; width *= 2u) {
        for (size_t lo = 0u; lo < n; lo += 2u * width) {
            size_t mid = lo + width < n ? lo + width : n;
            size_t hi = lo + 2u * width < n ? lo + 2u * width : n;
            size_t i = lo, j = mid, k = lo;
            while (i < mid && j < hi) {
                if (evs.data[i].start_line <= evs.data[j].start_line) tmp.data[k++] = evs.data[i++];
                else tmp.data[k++] = evs.data[j++];
            }
            while (i < mid) tmp.data[k++] = evs.data[i++];
            while (j < hi) tmp.data[k++] = evs.data[j++];
        }
        prism::rt::mem_copy(evs.data, tmp.data, n * sizeof(PolyRawEvent));
    }
    return true;
}

// ================================================================
// 1. Markdown extractor (extract_markdown_skeleton)
// ================================================================

inline uint8_t md_match_fence(ByteSpan ln) noexcept {
    size_t pos = 0u, cps = 0u;
    while (pos < ln.len && cps < 3u) {
        if (ln.ptr[pos] < 0x80u) {
            if (!prism::ds::is_py_space(ln.ptr[pos])) break;
            ++pos;
            ++cps;
        } else {
            size_t nxt = pos;
            uint32_t cp = prism::ds::utf8_next(ln.ptr, ln.len, nxt);
            if (!prism::ds::is_py_space(cp)) break;
            pos = nxt;
            ++cps;
        }
    }
    if (pos + 3u <= ln.len) {
        if (ln.ptr[pos] == '`' && ln.ptr[pos + 1u] == '`' && ln.ptr[pos + 2u] == '`') return 1u;
        if (ln.ptr[pos] == '~' && ln.ptr[pos + 1u] == '~' && ln.ptr[pos + 2u] == '~') return 2u;
    }
    return 0u;
}

inline bool md_match_heading(ByteSpan ln) noexcept {
    size_t h = 0u;
    while (h < ln.len && h < 3u && ln.ptr[h] == '#') ++h;
    if (h == 0u || h >= ln.len) return false;
    size_t pos = h;
    size_t sp_cnt = 0u;
    while (pos < ln.len) {
        if (ln.ptr[pos] < 0x80u) {
            if (!prism::ds::is_py_space(ln.ptr[pos])) break;
            ++pos;
            ++sp_cnt;
        } else {
            size_t nxt = pos;
            uint32_t cp = prism::ds::utf8_next(ln.ptr, ln.len, nxt);
            if (!prism::ds::is_py_space(cp)) break;
            pos = nxt;
            ++sp_cnt;
        }
    }
    return sp_cnt > 0u && pos < ln.len;
}

inline PrismStatus extract_markdown_poly(
    ByteSpan path,
    ByteSpan src,
    const Buf<LineSpan>& lines,
    int8_t explicit_band,
    PolyBuilder& b
) noexcept {
    const size_t n = lines.len;
    if (n == 0u) return PRISM_OK;

    struct MdSec { uint32_t start; uint32_t hdr_idx; bool has_hdr; };
    Buf<MdSec> secs;
    uint8_t fence = 0u;
    for (size_t i = 0u; i < n; ++i) {
        ByteSpan ln = line_at(src, lines, i);
        uint8_t f = md_match_fence(ln);
        if (f != 0u) {
            if (fence == 0u) fence = f;
            else if (fence == f) fence = 0u;
            continue;
        }
        if (fence == 0u && md_match_heading(ln)) {
            if (!secs.push(MdSec{static_cast<uint32_t>(i + 1u), static_cast<uint32_t>(i), true})) {
                return PRISM_ERR_NOMEM;
            }
        }
    }
    const size_t first_heading = secs.len > 0u ? static_cast<size_t>(secs.data[0].start) : (n + 1u);
    if (first_heading > 1u) {
        bool any_pre = false;
        for (size_t i = 0u; i < first_heading - 1u; ++i) {
            if (trim_py_space(line_at(src, lines, i)).len > 0u) {
                any_pre = true;
                break;
            }
        }
        if (any_pre) {
            if (!secs.reserve(secs.len + 1u)) return PRISM_ERR_NOMEM;
            for (size_t k = secs.len; k > 0u; --k) secs.data[k] = secs.data[k - 1u];
            secs.data[0] = MdSec{1u, 0u, false};
            ++secs.len;
        }
    }

    Buf<uint8_t> contour, slug, eid, sig;
    for (size_t idx = 0u; idx < secs.len; ++idx) {
        const uint32_t start = secs.data[idx].start;
        const bool has_hdr = secs.data[idx].has_hdr;
        const uint32_t end = (idx + 1u < secs.len) ? (secs.data[idx + 1u].start - 1u) : static_cast<uint32_t>(n);
        const ByteSpan hdr = has_hdr ? trim_py_space(line_at(src, lines, secs.data[idx].hdr_idx)) : ByteSpan{nullptr, 0};

        const size_t body_lo = has_hdr ? static_cast<size_t>(start) : static_cast<size_t>(start - 1u);
        const size_t body_hi = static_cast<size_t>(end);
        ByteSpan first_prose{nullptr, 0};
        uint8_t bf = 0u;
        for (size_t k = body_lo; k < body_hi; ++k) {
            ByteSpan ln = line_at(src, lines, k);
            uint8_t f = md_match_fence(ln);
            if (f != 0u) {
                if (bf == 0u) bf = f;
                else if (bf == f) bf = 0u;
                continue;
            }
            if (bf == 0u) {
                ByteSpan tr = trim_py_space(ln);
                if (tr.len > 0u && tr.ptr[0] != '#' && tr.ptr[0] != '|') {
                    first_prose = tr;
                    break;
                }
            }
        }
        contour.clear();
        if (first_prose.len > 0u) {
            if (!clip_sig(first_prose, contour)) return PRISM_ERR_NOMEM;
        }

        slug.clear();
        if (has_hdr) {
            size_t h_off = 0u;
            while (h_off < hdr.len && hdr.ptr[h_off] == '#') ++h_off;
            if (!append_clean_slug(ByteSpan{hdr.ptr + h_off, hdr.len - h_off}, false, true, '-', slug)) {
                return PRISM_ERR_NOMEM;
            }
        } else {
            if (!str_append_cstr(slug, "preamble")) return PRISM_ERR_NOMEM;
        }
        if (slug.len == 0u) {
            if (!str_append_char(slug, 's') || !str_append_u32_dec(slug, static_cast<uint32_t>(idx + 1u))) {
                return PRISM_ERR_NOMEM;
            }
        }

        eid.clear();
        if (!str_append_span(eid, path) || !str_append_char(eid, '#') || !str_append_bytes(eid, slug.data, slug.len)) {
            return PRISM_ERR_NOMEM;
        }
        uint32_t dup_n = 2u;
        while (b.seen.contains(ByteSpan{eid.data, eid.len})) {
            eid.clear();
            if (!str_append_span(eid, path) || !str_append_char(eid, '#') ||
                !str_append_bytes(eid, slug.data, slug.len) || !str_append_char(eid, '-') ||
                !str_append_u32_dec(eid, dup_n)) {
                return PRISM_ERR_NOMEM;
            }
            ++dup_n;
        }
        if (!b.seen.insert(ByteSpan{eid.data, eid.len})) return PRISM_ERR_NOMEM;

        sig.clear();
        if (has_hdr) {
            if (!str_append_span(sig, hdr)) return PRISM_ERR_NOMEM;
            if (contour.len > 0u) {
                static const uint8_t kEmDash[5] = {' ', 0xE2u, 0x80u, 0x94u, ' '};
                if (!str_append_bytes(sig, kEmDash, 5u) || !str_append_bytes(sig, contour.data, contour.len)) {
                    return PRISM_ERR_NOMEM;
                }
            }
        } else if (contour.len > 0u) {
            if (!str_append_bytes(sig, contour.data, contour.len)) return PRISM_ERR_NOMEM;
        } else {
            if (!str_append_cstr(sig, "(text before the first heading)")) return PRISM_ERR_NOMEM;
        }

        if (!b.push_raw(
                ByteSpan{eid.data, eid.len}, prism::ds::cspan("heading"),
                start, end, ByteSpan{sig.data, sig.len}, explicit_band, 0u)) {
            return PRISM_ERR_NOMEM;
        }
    }
    return PRISM_OK;
}

// ================================================================
// 2. Shared Go / Zig masking + slash-doc helpers
// ================================================================

inline bool append_masked_non_nl(Buf<uint8_t>& out, const uint8_t* p, size_t len) noexcept {
    size_t i = 0u;
    while (i < len) {
        const uint8_t b = p[i];
        if (b == '\n') {
            if (!out.push('\n')) return false;
            ++i;
        } else if (b < 0x80u) {
            if (!out.push(' ')) return false;
            ++i;
        } else {
            prism::ds::utf8_next(p, len, i);
            if (!out.push(' ')) return false;
        }
    }
    return true;
}

inline bool build_norm_lf_source(
    ByteSpan src,
    const Buf<LineSpan>& lines,
    bool src_all_lf,
    Buf<uint8_t>& owned_buf,
    ByteSpan* out_span
) noexcept {
    if (lines.len == 0u) {
        *out_span = ByteSpan{nullptr, 0};
        return true;
    }
    if (src_all_lf) {
        *out_span = ByteSpan{src.ptr, lines.data[lines.len - 1u].end};
        return true;
    }
    owned_buf.clear();
    if (!owned_buf.reserve(src.len)) return false;
    for (size_t i = 0u; i < lines.len; ++i) {
        if (i > 0u && !owned_buf.push('\n')) return false;
        LineSpan ls = lines.data[i];
        if (!str_append_bytes(owned_buf, src.ptr + ls.start, ls.end - ls.start)) return false;
    }
    *out_span = ByteSpan{owned_buf.data, owned_buf.len};
    return true;
}

inline bool mask_code_go_zig(
    ByteSpan norm,
    bool is_go,
    Buf<uint8_t>& out_buf,
    Buf<LineSpan>& out_lines
) noexcept {
    out_buf.clear();
    out_lines.clear();
    if (!out_buf.reserve(norm.len)) return false;

    const uint8_t* s = norm.ptr;
    const size_t n = norm.len;
    size_t pos = 0u;
    while (pos < n) {
        size_t m = pos;
        uint8_t kind = 0u; // 1=//, 2=/*, 3=`, 4=", 5=', 6=\\ (zig)
        while (m < n) {
            const uint8_t c = s[m];
            if (c == '/' && m + 1u < n) {
                if (s[m + 1u] == '/') { kind = 1u; break; }
                if (is_go && s[m + 1u] == '*') { kind = 2u; break; }
            } else if (!is_go && c == '\\' && m + 1u < n && s[m + 1u] == '\\') {
                kind = 6u;
                break;
            } else if (c == '"') {
                kind = 4u;
                break;
            } else if (c == '\'') {
                kind = 5u;
                break;
            } else if (is_go && c == '`') {
                kind = 3u;
                break;
            }
            ++m;
        }
        if (m > pos) {
            if (!str_append_bytes(out_buf, s + pos, m - pos)) return false;
        }
        if (kind == 0u) break;

        if (kind == 1u || kind == 6u) {
            size_t e = m + 2u;
            while (e < n && s[e] != '\n') ++e;
            if (!append_masked_non_nl(out_buf, s + m, e - m)) return false;
            pos = e;
        } else if (kind == 2u) {
            size_t e = find_bytes(norm, "*/", 2u, m + 2u);
            e = (e == static_cast<size_t>(-1)) ? n : (e + 2u);
            if (!append_masked_non_nl(out_buf, s + m, e - m)) return false;
            pos = e;
        } else if (kind == 3u) {
            size_t e = find_byte(norm, '`', m + 1u);
            e = (e == static_cast<size_t>(-1)) ? n : (e + 1u);
            if (!out_buf.push('`')) return false;
            if (e - m >= 2u && s[e - 1u] == '`') {
                if (!append_masked_non_nl(out_buf, s + m + 1u, e - m - 2u)) return false;
                if (!out_buf.push('`')) return false;
            } else {
                if (!append_masked_non_nl(out_buf, s + m + 1u, e - m - 1u)) return false;
            }
            pos = e;
        } else {
            const uint8_t q = (kind == 4u) ? static_cast<uint8_t>('"') : static_cast<uint8_t>('\'');
            size_t e = m + 1u;
            while (e < n) {
                const uint8_t c = s[e];
                if (c == '\n') break;
                if (c == q) { ++e; break; }
                if (c == '\\') {
                    if (e + 1u < n && s[e + 1u] != '\n') {
                        ++e;
                        prism::ds::utf8_next(s, n, e);
                        continue;
                    }
                    break;
                }
                ++e;
            }
            if (!append_masked_non_nl(out_buf, s + m, e - m)) return false;
            pos = e;
        }
    }

    // Exact split("\n") on masked buffer
    size_t hint = out_buf.len / 32u + 8u;
    if (hint > 16384u) hint = 16384u;
    if (!out_lines.reserve(hint)) return false;
    size_t ls = 0u;
    for (size_t i = 0u; i < out_buf.len; ++i) {
        if (out_buf.data[i] == '\n') {
            if (!out_lines.push(LineSpan{ls, i})) return false;
            ls = i + 1u;
        }
    }
    return out_lines.push(LineSpan{ls, out_buf.len});
}

inline int32_t bracket_delta(ByteSpan ml) noexcept {
    int32_t d = 0;
    for (size_t i = 0u; i < ml.len; ++i) {
        switch (ml.ptr[i]) {
            case '(': case '[': case '{': ++d; break;
            case ')': case ']': case '}': --d; break;
            default: break;
        }
    }
    return d;
}

inline size_t slash_doc_start(ByteSpan src, const Buf<LineSpan>& lines, size_t idx, size_t lo) noexcept {
    while (idx > lo) {
        ByteSpan prev = ltrim_py_space(line_at(src, lines, idx - 1u));
        if (prev.starts_with("//", 2u)) --idx;
        else break;
    }
    return idx;
}

inline bool build_slash_sig(
    ByteSpan src,
    const Buf<LineSpan>& lines,
    size_t first,
    size_t decl,
    ByteSpan head_override,
    bool has_head,
    Buf<uint8_t>& out
) noexcept {
    ByteSpan raw = has_head ? head_override : line_at(src, lines, decl);
    ByteSpan s = trim_py_space(raw);
    while (s.len > 0u && s.ptr[s.len - 1u] == '{') --s.len;
    s = trim_py_space(s);

    ByteSpan doc{nullptr, 0};
    for (size_t k = first; k < decl; ++k) {
        ByteSpan d = trim_py_space(line_at(src, lines, k));
        size_t p = 0u;
        while (p < d.len && (d.ptr[p] == '/' || d.ptr[p] == '!')) ++p;
        d = trim_py_space(ByteSpan{d.ptr + p, d.len - p});
        if (d.len > 0u) {
            doc = d;
            break;
        }
    }
    if (doc.len == 0u) {
        return clip_sig(s, out);
    }
    Buf<uint8_t> tmp;
    if (!str_append_span(tmp, s) || !str_append_cstr(tmp, "  // ") || !str_append_span(tmp, doc)) {
        return false;
    }
    return clip_sig(ByteSpan{tmp.data, tmp.len}, out);
}

// ================================================================
// 3. Go extractor (extract_go_skeleton)
// ================================================================

inline bool is_go_cont_tail(uint8_t c) noexcept {
    switch (c) {
        case ',': case '=': case '+': case '-': case '*': case '/':
        case '|': case '&': case '.': case '<': case '>':
            return true;
        default:
            return false;
    }
}

inline uint32_t go_item_end(ByteSpan mbuf, const Buf<LineSpan>& mlines, size_t start_idx) noexcept {
    int32_t depth = 0;
    bool in_raw = false;
    for (size_t idx = start_idx; idx < mlines.len; ++idx) {
        ByteSpan ml = line_at(mbuf, mlines, idx);
        depth += bracket_delta(ml);
        size_t bt = 0u;
        for (size_t k = 0u; k < ml.len; ++k) if (ml.ptr[k] == '`') ++bt;
        if ((bt & 1u) != 0u) in_raw = !in_raw;
        ByteSpan rt = rtrim_py_space(ml);
        bool cont = (rt.len > 0u && is_go_cont_tail(rt.ptr[rt.len - 1u]));
        if (depth <= 0 && !in_raw && !cont) {
            return static_cast<uint32_t>(idx + 1u);
        }
    }
    return static_cast<uint32_t>(mlines.len);
}

inline bool go_match_spec_name(ByteSpan s, ByteSpan* out_name, size_t* out_end) noexcept {
    size_t pos = 0u, cps = 0u;
    leading_space_info(s, &pos, &cps);
    (void)cps;
    if (pos >= s.len || !is_ascii_id_start(s.ptr[pos])) return false;
    size_t j = pos + 1u;
    while (j < s.len && is_ascii_id_cont(s.ptr[j])) ++j;
    *out_name = ByteSpan{s.ptr + pos, j - pos};
    *out_end = j;
    return true;
}

inline bool go_match_type_class(ByteSpan rest, UniCheck& uc) noexcept {
    // Matches r"\s*(?:\[.*\]\s*)?(?:=\s*)?(?:struct|interface)\b"
    auto check_after = [&](ByteSpan tail) noexcept -> bool {
        ByteSpan t = ltrim_py_space(tail);
        if (t.len > 0u && t.ptr[0] == '=') {
            t = ltrim_py_space(ByteSpan{t.ptr + 1u, t.len - 1u});
        }
        size_t kw_len = 0u;
        if (t.starts_with("struct", 6u)) kw_len = 6u;
        else if (t.starts_with("interface", 9u)) kw_len = 9u;
        else return false;
        if (t.len == kw_len) return true;
        size_t p = kw_len;
        uint32_t cp = prism::ds::utf8_next(t.ptr, t.len, p);
        return !uc.is_word(cp);
    };
    ByteSpan t = ltrim_py_space(rest);
    if (check_after(t)) return true;
    if (t.len > 0u && t.ptr[0] == '[') {
        for (size_t k = t.len; k > 1u; --k) {
            if (t.ptr[k - 1u] == ']') {
                if (check_after(ByteSpan{t.ptr + k, t.len - k})) return true;
            }
        }
    }
    return false;
}

inline bool go_match_func(ByteSpan ml, bool* has_recv, ByteSpan* recv_out, ByteSpan* name_out) noexcept {
    // Matches r"^func\s*(?:\(([^)]*)\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*[\[(]"
    if (!ml.starts_with("func", 4u)) return false;
    size_t p0 = 4u, cps = 0u;
    leading_space_info(ByteSpan{ml.ptr + 4u, ml.len - 4u}, &p0, &cps);
    p0 += 4u;
    auto match_name_at = [&](size_t p) noexcept -> bool {
        if (p >= ml.len || !is_ascii_id_start(ml.ptr[p])) return false;
        size_t j = p + 1u;
        while (j < ml.len && is_ascii_id_cont(ml.ptr[j])) ++j;
        size_t sp = 0u, sp_c = 0u;
        leading_space_info(ByteSpan{ml.ptr + j, ml.len - j}, &sp, &sp_c);
        size_t k = j + sp;
        if (k < ml.len && (ml.ptr[k] == '[' || ml.ptr[k] == '(')) {
            *name_out = ByteSpan{ml.ptr + p, j - p};
            return true;
        }
        return false;
    };
    if (p0 < ml.len && ml.ptr[p0] == '(') {
        size_t cl = find_byte(ml, ')', p0 + 1u);
        if (cl != static_cast<size_t>(-1)) {
            size_t sp = 0u, sp_c = 0u;
            leading_space_info(ByteSpan{ml.ptr + cl + 1u, ml.len - (cl + 1u)}, &sp, &sp_c);
            if (match_name_at(cl + 1u + sp)) {
                *has_recv = true;
                *recv_out = ByteSpan{ml.ptr + p0 + 1u, cl - (p0 + 1u)};
                return true;
            }
        }
    }
    if (match_name_at(p0)) {
        *has_recv = false;
        *recv_out = ByteSpan{nullptr, 0};
        return true;
    }
    return false;
}

inline bool go_search_recv(ByteSpan recv, ByteSpan* out_type) noexcept {
    // Matches r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\])?\s*$"
    ByteSpan rt = rtrim_py_space(recv);
    if (rt.len > 0u && rt.ptr[rt.len - 1u] == ']') {
        size_t k = rt.len - 1u;
        while (k > 0u && rt.ptr[k - 1u] != '[' && rt.ptr[k - 1u] != ']') --k;
        if (k > 0u && rt.ptr[k - 1u] == '[') {
            rt = rtrim_py_space(ByteSpan{rt.ptr, k - 1u});
        }
    }
    if (rt.len == 0u || !is_ascii_id_cont(rt.ptr[rt.len - 1u])) return false;
    size_t st = rt.len;
    while (st > 0u && is_ascii_id_cont(rt.ptr[st - 1u])) --st;
    // Python .search matches leftmost [A-Za-z_][A-Za-z0-9_]* ending at rt.len (skip leading digits).
    while (st < rt.len && !is_ascii_id_start(rt.ptr[st])) ++st;
    if (st < rt.len) {
        *out_type = ByteSpan{rt.ptr + st, rt.len - st};
        return true;
    }
    return false;
}

inline PrismStatus extract_go_poly(
    ByteSpan path,
    ByteSpan src,
    const Buf<LineSpan>& lines,
    bool src_all_lf,
    int8_t explicit_band,
    UniCheck& uc,
    PolyBuilder& b
) noexcept {
    if (lines.len == 0u) return PRISM_OK;
    Buf<uint8_t> norm_owned;
    ByteSpan norm{nullptr, 0};
    if (!build_norm_lf_source(src, lines, src_all_lf, norm_owned, &norm)) return PRISM_ERR_NOMEM;

    Buf<uint8_t> mbuf;
    Buf<LineSpan> mlines;
    if (!mask_code_go_zig(norm, true, mbuf, mlines)) return PRISM_ERR_NOMEM;
    ByteSpan mspan{mbuf.data, mbuf.len};

    struct GoSpec { size_t line; ByteSpan name; ByteSpan rest; };
    Buf<GoSpec> specs;
    Buf<uint8_t> sig_buf, name_buf, head_buf, eid_buf;

    auto add_type = [&](ByteSpan name, ByteSpan rest, size_t first, size_t decl, uint32_t end) noexcept -> bool {
        bool is_cls = go_match_type_class(rest, uc);
        if (uc.unsupported) return false;
        int8_t ev_band = (explicit_band >= 0) ? explicit_band : (is_cls ? static_cast<int8_t>(PRISM_BAND_TYPES) : static_cast<int8_t>(-1));
        if (!build_slash_sig(src, lines, first, decl, ByteSpan{nullptr, 0}, false, sig_buf)) return false;
        if (!b.make_unique_colon_eid(path, name, static_cast<uint32_t>(first + 1u), eid_buf)) return false;
        return b.push_raw(
            ByteSpan{eid_buf.data, eid_buf.len},
            prism::ds::cspan(is_cls ? "class" : "const"),
            static_cast<uint32_t>(first + 1u), end,
            ByteSpan{sig_buf.data, sig_buf.len},
            ev_band, 0u
        );
    };

    auto collect_specs = [&](size_t decl, uint32_t end) noexcept -> bool {
        specs.clear();
        int32_t depth = bracket_delta(line_at(mspan, mlines, decl));
        for (size_t j = decl + 1u; j + 1u < static_cast<size_t>(end); ++j) {
            ByteSpan ml = line_at(mspan, mlines, j);
            if (depth == 1) {
                ByteSpan sn{nullptr, 0};
                size_t se = 0u;
                if (go_match_spec_name(ml, &sn, &se)) {
                    if (!specs.push(GoSpec{j, sn, ByteSpan{ml.ptr + se, ml.len - se}})) return false;
                }
            }
            depth += bracket_delta(ml);
        }
        return true;
    };

    int64_t package_idx = -1;
    uint32_t package_line = 0u;
    ByteSpan package_name{nullptr, 0};
    struct ImpSpan { size_t s_idx; uint32_t e_line; };
    Buf<ImpSpan> import_spans;

    size_t floor = 0u;
    size_t i = 0u;
    Buf<uint8_t> rest_paren_buf;
    while (i < lines.len) {
        ByteSpan ml = line_at(mspan, mlines, i);
        if (ml.len == 0u || first_cp_is_space(ml)) {
            ++i;
            continue;
        }
        // parts = ml.split(None, 1)
        size_t kw_end = 0u;
        while (kw_end < ml.len) {
            if (ml.ptr[kw_end] < 0x80u) {
                if (prism::ds::is_py_space(ml.ptr[kw_end])) break;
                ++kw_end;
            } else {
                size_t nxt = kw_end;
                uint32_t cp = prism::ds::utf8_next(ml.ptr, ml.len, nxt);
                if (prism::ds::is_py_space(cp)) break;
                kw_end = nxt;
            }
        }
        ByteSpan kw{ml.ptr, kw_end};
        size_t r_off = kw_end, r_cps = 0u;
        leading_space_info(ByteSpan{ml.ptr + kw_end, ml.len - kw_end}, &r_off, &r_cps);
        r_off += kw_end;
        ByteSpan rest{ml.ptr + r_off, ml.len - r_off};
        if (kw.starts_with("func(", 5u) || kw.starts_with("func[", 5u) || span_eq_cstr(kw, "func")) {
            kw = prism::ds::cspan("func");
            rest = ByteSpan{ml.ptr + 4u, ml.len - 4u};
        } else if (kw.len > 1u && kw.ptr[kw.len - 1u] == '(') {
            ByteSpan base{kw.ptr, kw.len - 1u};
            if (span_eq_cstr(base, "import") || span_eq_cstr(base, "type") ||
                span_eq_cstr(base, "const") || span_eq_cstr(base, "var")) {
                kw = base;
                rest_paren_buf.clear();
                if (!rest_paren_buf.push('(') || !str_append_span(rest_paren_buf, rest)) return PRISM_ERR_NOMEM;
                rest = ByteSpan{rest_paren_buf.data, rest_paren_buf.len};
            }
        }
        const size_t first = slash_doc_start(src, lines, i, floor);

        if (span_eq_cstr(kw, "package") && package_idx < 0) {
            package_idx = static_cast<int64_t>(first);
            package_line = static_cast<uint32_t>(i + 1u);
            ByteSpan rt = ltrim_py_space(rest);
            size_t pe = 0u;
            while (pe < rt.len) {
                if (rt.ptr[pe] < 0x80u) {
                    if (prism::ds::is_py_space(rt.ptr[pe])) break;
                    ++pe;
                } else {
                    size_t nxt = pe;
                    uint32_t cp = prism::ds::utf8_next(rt.ptr, rt.len, nxt);
                    if (prism::ds::is_py_space(cp)) break;
                    pe = nxt;
                }
            }
            package_name = ByteSpan{rt.ptr, pe};
            floor = i + 1u;
            ++i;
            continue;
        }
        if (span_eq_cstr(kw, "import")) {
            uint32_t end = go_item_end(mspan, mlines, i);
            size_t imp_s = (package_idx < 0 && import_spans.len == 0u) ? first : i;
            if (!import_spans.push(ImpSpan{imp_s, end})) return PRISM_ERR_NOMEM;
            floor = end;
            i = end;
            continue;
        }
        if (span_eq_cstr(kw, "func")) {
            bool has_recv = false;
            ByteSpan recv{nullptr, 0}, fname{nullptr, 0};
            if (!go_match_func(ml, &has_recv, &recv, &fname)) {
                ++i;
                continue;
            }
            uint32_t end = go_item_end(mspan, mlines, i);
            name_buf.clear();
            const char* kind = "func";
            if (has_recv) {
                ByteSpan rtype{nullptr, 0};
                if (go_search_recv(recv, &rtype)) {
                    if (!str_append_span(name_buf, rtype) || !name_buf.push('.')) return PRISM_ERR_NOMEM;
                }
                kind = "method";
            }
            if (!str_append_span(name_buf, fname)) return PRISM_ERR_NOMEM;
            if (!build_slash_sig(src, lines, first, i, ByteSpan{nullptr, 0}, false, sig_buf)) return PRISM_ERR_NOMEM;
            if (!b.make_unique_colon_eid(path, ByteSpan{name_buf.data, name_buf.len}, static_cast<uint32_t>(first + 1u), eid_buf)) {
                return PRISM_ERR_NOMEM;
            }
            if (!b.push_raw(
                    ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan(kind),
                    static_cast<uint32_t>(first + 1u), end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
            floor = end;
            i = end;
            continue;
        }
        if (span_eq_cstr(kw, "type") || span_eq_cstr(kw, "const") || span_eq_cstr(kw, "var")) {
            uint32_t end = go_item_end(mspan, mlines, i);
            ByteSpan rl = ltrim_py_space(rest);
            bool grouped = (rl.len > 0u && rl.ptr[0] == '(');
            if (grouped) {
                if (!collect_specs(i, end)) return PRISM_ERR_NOMEM;
            } else {
                specs.clear();
            }
            if (span_eq_cstr(kw, "type") && specs.len > 0u) {
                size_t inner_floor = i + 1u;
                for (size_t si = 0u; si < specs.len; ++si) {
                    const GoSpec& sp = specs.data[si];
                    size_t s_first = slash_doc_start(src, lines, sp.line, inner_floor);
                    uint32_t s_end = go_item_end(mspan, mlines, sp.line);
                    if (end > 0u && s_end > end - 1u) s_end = end - 1u;
                    if (!add_type(sp.name, sp.rest, s_first, sp.line, s_end)) {
                        return uc.unsupported ? PRISM_ERR_UNSUPPORTED : PRISM_ERR_NOMEM;
                    }
                    inner_floor = s_end;
                }
            } else if (span_eq_cstr(kw, "type") && !grouped) {
                ByteSpan tn{nullptr, 0};
                size_t te = 0u;
                if (go_match_spec_name(rest, &tn, &te)) {
                    if (!add_type(tn, ByteSpan{rest.ptr + te, rest.len - te}, first, i, end)) {
                        return uc.unsupported ? PRISM_ERR_UNSUPPORTED : PRISM_ERR_NOMEM;
                    }
                }
            } else {
                head_buf.clear();
                name_buf.clear();
                if (grouped) {
                    if (!str_append_span(head_buf, kw) || !str_append_cstr(head_buf, " ( ")) return PRISM_ERR_NOMEM;
                    size_t shown = specs.len < 6u ? specs.len : 6u;
                    for (size_t si = 0u; si < shown; ++si) {
                        if (si > 0u && !str_append_cstr(head_buf, ", ")) return PRISM_ERR_NOMEM;
                        if (!str_append_span(head_buf, specs.data[si].name)) return PRISM_ERR_NOMEM;
                    }
                    if (specs.len > 6u) {
                        if (!str_append_cstr(head_buf, ", +") ||
                            !str_append_u32_dec(head_buf, static_cast<uint32_t>(specs.len - 6u))) {
                            return PRISM_ERR_NOMEM;
                        }
                    }
                    if (!str_append_cstr(head_buf, " )")) return PRISM_ERR_NOMEM;
                    if (specs.len > 0u) {
                        if (!str_append_span(name_buf, specs.data[0].name)) return PRISM_ERR_NOMEM;
                    }
                } else {
                    ByteSpan vn{nullptr, 0};
                    size_t ve = 0u;
                    if (go_match_spec_name(rest, &vn, &ve)) {
                        if (!str_append_span(name_buf, vn)) return PRISM_ERR_NOMEM;
                    }
                    ByteSpan tr = trim_py_space(line_at(src, lines, i));
                    if (!str_append_span(head_buf, tr)) return PRISM_ERR_NOMEM;
                    if (end > i + 1u) {
                        if (!str_append_cstr(head_buf, " ...")) return PRISM_ERR_NOMEM;
                    }
                }
                if (name_buf.len == 0u) {
                    if (!str_append_span(name_buf, kw) || !str_append_cstr(name_buf, "@L") ||
                        !str_append_u32_dec(name_buf, static_cast<uint32_t>(i + 1u))) {
                        return PRISM_ERR_NOMEM;
                    }
                }
                if (!build_slash_sig(src, lines, first, i, ByteSpan{head_buf.data, head_buf.len}, true, sig_buf)) {
                    return PRISM_ERR_NOMEM;
                }
                if (!b.make_unique_colon_eid(path, ByteSpan{name_buf.data, name_buf.len}, static_cast<uint32_t>(first + 1u), eid_buf)) {
                    return PRISM_ERR_NOMEM;
                }
                if (!b.push_raw(
                        ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("const"),
                        static_cast<uint32_t>(first + 1u), end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                    return PRISM_ERR_NOMEM;
                }
            }
            floor = end;
            i = end;
            continue;
        }
        ++i;
    }

    if (package_idx >= 0 || import_spans.len > 0u) {
        const size_t start0 = (package_idx >= 0) ? static_cast<size_t>(package_idx) : import_spans.data[0].s_idx;
        uint32_t end = (import_spans.len > 0u) ? import_spans.data[import_spans.len - 1u].e_line : package_line;
        if (b.evs.len > 0u && end >= b.evs.data[0].start_line) {
            uint32_t before = 0u;
            bool has_before = false;
            for (size_t k = 0u; k < import_spans.len; ++k) {
                if (import_spans.data[k].e_line < b.evs.data[0].start_line) {
                    before = import_spans.data[k].e_line;
                    has_before = true;
                }
            }
            end = has_before ? before : package_line;
        }
        Buf<ByteSpan> pkgs;
        for (size_t si = 0u; si < import_spans.len; ++si) {
            for (size_t k = import_spans.data[si].s_idx; k < static_cast<size_t>(import_spans.data[si].e_line) && k < lines.len; ++k) {
                ByteSpan code = split_before_slash2(line_at(src, lines, k));
                size_t p = 0u;
                while (p < code.len) {
                    if (code.ptr[p] == '"' || code.ptr[p] == '`') {
                        size_t q = p + 1u;
                        while (q < code.len && code.ptr[q] != '"' && code.ptr[q] != '`') ++q;
                        if (q < code.len && q > p + 1u) {
                            if (!pkgs.push(ByteSpan{code.ptr + p + 1u, q - (p + 1u)})) return PRISM_ERR_NOMEM;
                            p = q + 1u;
                            continue;
                        }
                    }
                    ++p;
                }
            }
        }
        head_buf.clear();
        if (package_name.len > 0u) {
            if (!str_append_cstr(head_buf, "package ") || !str_append_span(head_buf, package_name)) return PRISM_ERR_NOMEM;
        } else if (pkgs.len == 0u) {
            if (!str_append_cstr(head_buf, "import")) return PRISM_ERR_NOMEM;
        }
        if (pkgs.len > 0u) {
            if (package_name.len > 0u) {
                if (!str_append_cstr(head_buf, "; import ")) return PRISM_ERR_NOMEM;
            } else {
                if (!str_append_cstr(head_buf, "import ")) return PRISM_ERR_NOMEM;
            }
            size_t shown = pkgs.len < 8u ? pkgs.len : 8u;
            for (size_t pi = 0u; pi < shown; ++pi) {
                if (pi > 0u && !str_append_cstr(head_buf, ", ")) return PRISM_ERR_NOMEM;
                if (!str_append_span(head_buf, pkgs.data[pi])) return PRISM_ERR_NOMEM;
            }
            if (pkgs.len > 8u) {
                if (!str_append_cstr(head_buf, ", +") ||
                    !str_append_u32_dec(head_buf, static_cast<uint32_t>(pkgs.len - 8u))) {
                    return PRISM_ERR_NOMEM;
                }
            }
        }
        if (!clip_sig(ByteSpan{head_buf.data, head_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
        eid_buf.clear();
        if (!str_append_span(eid_buf, path) || !str_append_cstr(eid_buf, "::imports")) return PRISM_ERR_NOMEM;
        uint32_t st1 = static_cast<uint32_t>(start0 + 1u);
        uint32_t en1 = end > st1 ? end : st1;
        PolyRawEvent imp_ev{};
        if (!b.make_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("imports"), st1, en1,
                        ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u, &imp_ev)) {
            return PRISM_ERR_NOMEM;
        }
        if (!b.insert_at(0u, imp_ev)) return PRISM_ERR_NOMEM;
    }

    if (b.evs.len == 0u) {
        size_t first_ne = lines.len, last_ne = 0u;
        for (size_t k = 0u; k < lines.len; ++k) {
            if (trim_py_space(line_at(src, lines, k)).len > 0u) {
                if (first_ne == lines.len) first_ne = k;
                last_ne = k;
            }
        }
        if (first_ne < lines.len) {
            if (!clip_sig(trim_py_space(line_at(src, lines, first_ne)), sig_buf)) return PRISM_ERR_NOMEM;
            eid_buf.clear();
            if (!str_append_span(eid_buf, path) || !str_append_cstr(eid_buf, "::__comments__")) return PRISM_ERR_NOMEM;
            if (!b.push_raw(
                    ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("doc"),
                    static_cast<uint32_t>(first_ne + 1u), static_cast<uint32_t>(last_ne + 1u),
                    ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
        }
    }
    return PRISM_OK;
}

// ================================================================
// 4. Zig extractor (extract_zig_skeleton)
// ================================================================

inline bool zig_prefix_is_error_or_container(ByteSpan prefix, UniCheck& uc) noexcept {
    // Matches r"\b(?:error|struct|enum|union)(?:\([^)]*\))?\s*$"
    ByteSpan rt = rtrim_py_space(prefix);
    if (rt.len > 0u && rt.ptr[rt.len - 1u] == ')') {
        size_t k = rt.len - 1u;
        while (k > 0u && rt.ptr[k - 1u] != '(' && rt.ptr[k - 1u] != ')') --k;
        if (k > 0u && rt.ptr[k - 1u] == '(') {
            rt = ByteSpan{rt.ptr, k - 1u};
        }
    }
    size_t kw_len = 0u;
    if (rt.ends_with("error", 5u)) kw_len = 5u;
    else if (rt.ends_with("struct", 6u)) kw_len = 6u;
    else if (rt.ends_with("enum", 4u)) kw_len = 4u;
    else if (rt.ends_with("union", 5u)) kw_len = 5u;
    else return false;
    if (rt.len == kw_len) return true;
    uint32_t prev = prev_utf8_cp(rt.ptr, rt.len - kw_len);
    return !uc.is_word(prev);
}

inline uint32_t zig_item_end(ByteSpan mbuf, const Buf<LineSpan>& mlines, size_t start_idx, bool block_ends, UniCheck& uc) noexcept {
    int32_t depth = 0;
    bool top_is_error_set = false;
    for (size_t idx = start_idx; idx < mlines.len; ++idx) {
        ByteSpan ml = line_at(mbuf, mlines, idx);
        for (size_t p = 0u; p < ml.len; ++p) {
            const uint8_t ch = ml.ptr[p];
            if (ch == '(' || ch == '[' || ch == '{') {
                if (depth == 0) {
                    top_is_error_set = (ch == '{') && zig_prefix_is_error_or_container(ByteSpan{ml.ptr, p}, uc);
                    if (uc.unsupported) return static_cast<uint32_t>(mlines.len);
                }
                ++depth;
            } else if (ch == ';') {
                if (depth <= 0) return static_cast<uint32_t>(idx + 1u);
            } else if (ch == ')' || ch == ']' || ch == '}') {
                --depth;
                if (depth <= 0 && ch == '}' && block_ends && !top_is_error_set) {
                    return static_cast<uint32_t>(idx + 1u);
                }
            }
        }
    }
    return static_cast<uint32_t>(mlines.len);
}

inline size_t skip_py_ws(ByteSpan s, size_t pos) noexcept {
    size_t off = 0u, cps = 0u;
    leading_space_info(ByteSpan{s.ptr + pos, s.len - pos}, &off, &cps);
    return pos + off;
}

inline bool zig_match_fn(ByteSpan ml, ByteSpan* out_name) noexcept {
    // Matches r"^\s*(?:pub\s+)?(?:(?:export|extern|inline|noinline)\s+)*fn\s+([A-Za-z_][A-Za-z0-9_]*|@(?=\s|$))"
    size_t p = skip_py_ws(ml, 0u);
    auto take_kw_ws = [&](const char* kw, size_t klen) noexcept -> bool {
        if (ml.len - p >= klen && prism::rt::mem_cmp(ml.ptr + p, kw, klen) == 0) {
            size_t q = skip_py_ws(ml, p + klen);
            if (q > p + klen) { p = q; return true; }
        }
        return false;
    };
    take_kw_ws("pub", 3u);
    while (take_kw_ws("export", 6u) || take_kw_ws("extern", 6u) ||
           take_kw_ws("inline", 6u) || take_kw_ws("noinline", 8u)) {}
    if (!take_kw_ws("fn", 2u)) return false;
    if (p < ml.len && ml.ptr[p] == '@') {
        if (p + 1u == ml.len || first_cp_is_space(ByteSpan{ml.ptr + p + 1u, ml.len - (p + 1u)})) {
            *out_name = ByteSpan{ml.ptr + p, 1u};
            return true;
        }
        return false;
    }
    if (p < ml.len && is_ascii_id_start(ml.ptr[p])) {
        size_t j = p + 1u;
        while (j < ml.len && is_ascii_id_cont(ml.ptr[j])) ++j;
        *out_name = ByteSpan{ml.ptr + p, j - p};
        return true;
    }
    return false;
}

inline bool zig_match_decl(ByteSpan ml, ByteSpan* out_name, size_t* out_end) noexcept {
    // Matches r"^(?:pub\s+)?(?:(?:export|extern|threadlocal|comptime)\s+)*(const|var)\s+([A-Za-z_][A-Za-z0-9_]*|@(?=\s))"
    size_t p = 0u;
    auto take_kw_ws = [&](const char* kw, size_t klen) noexcept -> bool {
        if (ml.len - p >= klen && prism::rt::mem_cmp(ml.ptr + p, kw, klen) == 0) {
            size_t q = skip_py_ws(ml, p + klen);
            if (q > p + klen) { p = q; return true; }
        }
        return false;
    };
    take_kw_ws("pub", 3u);
    while (take_kw_ws("export", 6u) || take_kw_ws("extern", 6u) ||
           take_kw_ws("threadlocal", 11u) || take_kw_ws("comptime", 8u)) {}
    if (!take_kw_ws("const", 5u) && !take_kw_ws("var", 3u)) return false;
    if (p < ml.len && ml.ptr[p] == '@') {
        if (p + 1u < ml.len && first_cp_is_space(ByteSpan{ml.ptr + p + 1u, ml.len - (p + 1u)})) {
            *out_name = ByteSpan{ml.ptr + p, 1u};
            *out_end = p + 1u;
            return true;
        }
        return false;
    }
    if (p < ml.len && is_ascii_id_start(ml.ptr[p])) {
        size_t j = p + 1u;
        while (j < ml.len && is_ascii_id_cont(ml.ptr[j])) ++j;
        *out_name = ByteSpan{ml.ptr + p, j - p};
        *out_end = j;
        return true;
    }
    return false;
}

inline bool zig_search_container(ByteSpan ml, size_t start_pos, UniCheck& uc) noexcept {
    // Matches r"=\s*(?:[A-Za-z_][A-Za-z0-9_.]*\s*\(\s*)?(?:(?:packed|extern)\s+)?(?:struct|enum|union|opaque)\b"
    for (size_t pos = start_pos; pos < ml.len; ++pos) {
        if (ml.ptr[pos] != '=') continue;
        size_t p = skip_py_ws(ml, pos + 1u);
        auto check_from = [&](size_t q) noexcept -> bool {
            if (ml.len - q >= 6u && prism::rt::mem_cmp(ml.ptr + q, "packed", 6u) == 0) {
                size_t q2 = skip_py_ws(ml, q + 6u);
                if (q2 > q + 6u) q = q2;
            } else if (ml.len - q >= 6u && prism::rt::mem_cmp(ml.ptr + q, "extern", 6u) == 0) {
                size_t q2 = skip_py_ws(ml, q + 6u);
                if (q2 > q + 6u) q = q2;
            }
            size_t klen = 0u;
            ByteSpan tail{ml.ptr + q, ml.len - q};
            if (tail.starts_with("struct", 6u)) klen = 6u;
            else if (tail.starts_with("enum", 4u)) klen = 4u;
            else if (tail.starts_with("union", 5u)) klen = 5u;
            else if (tail.starts_with("opaque", 6u)) klen = 6u;
            else return false;
            if (q + klen == ml.len) return true;
            size_t tmp = q + klen;
            return !uc.is_word(prism::ds::utf8_next(ml.ptr, ml.len, tmp));
        };
        if (check_from(p)) return true;
        if (uc.unsupported) return false;
        if (p < ml.len && is_ascii_id_start(ml.ptr[p])) {
            size_t j = p + 1u;
            while (j < ml.len && (is_ascii_id_cont(ml.ptr[j]) || ml.ptr[j] == '.')) ++j;
            j = skip_py_ws(ml, j);
            if (j < ml.len && ml.ptr[j] == '(') {
                j = skip_py_ws(ml, j + 1u);
                if (check_from(j)) return true;
                if (uc.unsupported) return false;
            }
        }
    }
    return false;
}

inline bool zig_resolve_name(
    ByteSpan raw_name,
    ByteSpan orig_line,
    const char* fb_prefix,
    uint32_t line_1b,
    Buf<uint8_t>& out
) noexcept {
    out.clear();
    if (!(raw_name.len == 1u && raw_name.ptr[0] == '@')) {
        return str_append_span(out, raw_name);
    }
    // Search r'@"((?:\\.|[^"\\])*)"'
    for (size_t i = 0u; i + 1u < orig_line.len; ++i) {
        if (orig_line.ptr[i] == '@' && orig_line.ptr[i + 1u] == '"') {
            size_t p = i + 2u;
            bool closed = false;
            while (p < orig_line.len) {
                if (orig_line.ptr[p] == '"') { closed = true; break; }
                if (orig_line.ptr[p] == '\\') {
                    if (p + 1u < orig_line.len) {
                        ++p;
                        prism::ds::utf8_next(orig_line.ptr, orig_line.len, p);
                        continue;
                    }
                    break;
                }
                ++p;
            }
            if (closed) {
                if (!append_clean_slug(ByteSpan{orig_line.ptr + i + 2u, p - (i + 2u)}, true, false, '_', out)) {
                    return false;
                }
                if (out.len > 0u) return true;
                break;
            }
        }
    }
    out.clear();
    return str_append_cstr(out, fb_prefix) && str_append_u32_dec(out, line_1b);
}

inline bool zig_emit_container(
    ByteSpan path,
    ByteSpan src,
    const Buf<LineSpan>& lines,
    ByteSpan mspan,
    const Buf<LineSpan>& mlines,
    int8_t explicit_band,
    size_t c_first,
    size_t c_decl,
    uint32_t c_end,
    ByteSpan c_name,
    int max_depth,
    UniCheck& uc,
    PolyBuilder& b
) noexcept {
    const uint32_t c_start = static_cast<uint32_t>(c_first + 1u);
    Buf<uint8_t> class_eid, sig_buf, tmp_name, child_eid, child_full_name;
    if (!b.make_unique_colon_eid(path, c_name, c_start, class_eid)) return false;
    ByteSpan class_name{class_eid.data + path.len + 2u, class_eid.len - (path.len + 2u)};

    struct ZigChild {
        bool is_method;
        size_t m_first;
        size_t m_decl;
        uint32_t m_end;
        uint32_t name_off;
        uint32_t name_len;
    };
    Buf<ZigChild> children;
    Buf<uint8_t> child_names;

    const int32_t base_depth = bracket_delta(line_at(mspan, mlines, c_decl));
    int32_t depth = base_depth;
    size_t prev_end = c_decl + 1u;
    size_t j = c_decl + 1u;
    while (j + 1u < static_cast<size_t>(c_end)) {
        ByteSpan ml_j = line_at(mspan, mlines, j);
        if (base_depth > 0 && depth == base_depth) {
            ByteSpan mn{nullptr, 0};
            if (zig_match_fn(ml_j, &mn)) {
                uint32_t m_end = zig_item_end(mspan, mlines, j, true, uc);
                if (uc.unsupported) return false;
                if (c_end > 0u && m_end > c_end - 1u) m_end = c_end - 1u;
                size_t m_first = slash_doc_start(src, lines, j, prev_end);
                if (!zig_resolve_name(mn, line_at(src, lines, j), "fn_L", static_cast<uint32_t>(j + 1u), tmp_name)) return false;
                uint32_t noff = static_cast<uint32_t>(child_names.len);
                if (!str_append_bytes(child_names, tmp_name.data, tmp_name.len)) return false;
                if (!children.push(ZigChild{true, m_first, j, m_end, noff, static_cast<uint32_t>(tmp_name.len)})) return false;
                prev_end = m_end;
                j = (j + 1u > m_end) ? (j + 1u) : m_end;
                continue;
            }
            if (max_depth > 0) {
                ByteSpan ml_sub = ltrim_py_space(ml_j);
                ByteSpan sn{nullptr, 0};
                size_t se = 0u;
                if (zig_match_decl(ml_sub, &sn, &se)) {
                    bool is_ct = zig_search_container(ml_sub, se, uc);
                    if (uc.unsupported) return false;
                    if (is_ct) {
                        uint32_t m_end = zig_item_end(mspan, mlines, j, false, uc);
                        if (uc.unsupported) return false;
                        if (c_end > 0u && m_end > c_end - 1u) m_end = c_end - 1u;
                        size_t m_first = slash_doc_start(src, lines, j, prev_end);
                        if (!zig_resolve_name(sn, line_at(src, lines, j), "type_L", static_cast<uint32_t>(j + 1u), tmp_name)) return false;
                        uint32_t noff = static_cast<uint32_t>(child_names.len);
                        if (!str_append_bytes(child_names, tmp_name.data, tmp_name.len)) return false;
                        if (!children.push(ZigChild{false, m_first, j, m_end, noff, static_cast<uint32_t>(tmp_name.len)})) return false;
                        prev_end = m_end;
                        j = (j + 1u > m_end) ? (j + 1u) : m_end;
                        continue;
                    }
                }
            }
        }
        depth += bracket_delta(ml_j);
        ++j;
    }

    int8_t ev_band = (explicit_band >= 0) ? explicit_band : static_cast<int8_t>(PRISM_BAND_TYPES);
    if (!build_slash_sig(src, lines, c_first, c_decl, ByteSpan{nullptr, 0}, false, sig_buf)) return false;
    if (children.len == 0u) {
        return b.push_raw(
            ByteSpan{class_eid.data, class_eid.len}, prism::ds::cspan("class"),
            c_start, c_end, ByteSpan{sig_buf.data, sig_buf.len}, ev_band, 0u
        );
    }
    uint32_t head_end = static_cast<uint32_t>(children.data[0].m_first);
    while (head_end > c_decl + 1u && trim_py_space(line_at(src, lines, head_end - 1u)).len == 0u) {
        --head_end;
    }
    if (!b.push_raw(
            ByteSpan{class_eid.data, class_eid.len}, prism::ds::cspan("class"),
            c_start, head_end, ByteSpan{sig_buf.data, sig_buf.len}, ev_band, c_end)) {
        return false;
    }
    for (size_t ci = 0u; ci < children.len; ++ci) {
        const ZigChild& ch = children.data[ci];
        ByteSpan mn{child_names.data + ch.name_off, ch.name_len};
        child_full_name.clear();
        if (!str_append_span(child_full_name, class_name) || !child_full_name.push('.') || !str_append_span(child_full_name, mn)) {
            return false;
        }
        if (ch.is_method) {
            if (!build_slash_sig(src, lines, ch.m_first, ch.m_decl, ByteSpan{nullptr, 0}, false, sig_buf)) return false;
            if (!b.make_unique_colon_eid(path, ByteSpan{child_full_name.data, child_full_name.len},
                                         static_cast<uint32_t>(ch.m_first + 1u), child_eid)) {
                return false;
            }
            if (!b.push_raw(
                    ByteSpan{child_eid.data, child_eid.len}, prism::ds::cspan("method"),
                    static_cast<uint32_t>(ch.m_first + 1u), ch.m_end,
                    ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return false;
            }
        } else {
            if (!zig_emit_container(path, src, lines, mspan, mlines, explicit_band,
                                    ch.m_first, ch.m_decl, ch.m_end,
                                    ByteSpan{child_full_name.data, child_full_name.len},
                                    max_depth - 1, uc, b)) {
                return false;
            }
        }
    }
    return true;
}

inline PrismStatus extract_zig_poly(
    ByteSpan path,
    ByteSpan src,
    const Buf<LineSpan>& lines,
    bool src_all_lf,
    int8_t explicit_band,
    UniCheck& uc,
    PolyBuilder& b
) noexcept {
    if (lines.len == 0u) return PRISM_OK;
    Buf<uint8_t> norm_owned;
    ByteSpan norm{nullptr, 0};
    if (!build_norm_lf_source(src, lines, src_all_lf, norm_owned, &norm)) return PRISM_ERR_NOMEM;

    Buf<uint8_t> mbuf;
    Buf<LineSpan> mlines;
    if (!mask_code_go_zig(norm, false, mbuf, mlines)) return PRISM_ERR_NOMEM;
    ByteSpan mspan{mbuf.data, mbuf.len};

    Buf<uint8_t> name_buf, sig_buf, eid_buf, slug_buf, head_buf;
    size_t floor = 0u;
    size_t i = 0u;
    while (i < lines.len) {
        ByteSpan ml = line_at(mspan, mlines, i);
        if (ml.len == 0u || first_cp_is_space(ml)) {
            ++i;
            continue;
        }
        const size_t first = slash_doc_start(src, lines, i, floor);
        const uint32_t start = static_cast<uint32_t>(first + 1u);

        ByteSpan raw_fn{nullptr, 0};
        if (zig_match_fn(ml, &raw_fn)) {
            uint32_t end = zig_item_end(mspan, mlines, i, true, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            if (!zig_resolve_name(raw_fn, line_at(src, lines, i), "fn_L", static_cast<uint32_t>(i + 1u), name_buf)) {
                return PRISM_ERR_NOMEM;
            }
            if (!build_slash_sig(src, lines, first, i, ByteSpan{nullptr, 0}, false, sig_buf)) return PRISM_ERR_NOMEM;
            if (!b.make_unique_colon_eid(path, ByteSpan{name_buf.data, name_buf.len}, start, eid_buf)) return PRISM_ERR_NOMEM;
            if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("func"),
                            start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
            floor = end;
            i = end;
            continue;
        }

        // test\b
        bool is_test_kw = false;
        if (ml.starts_with("test", 4u)) {
            if (ml.len == 4u) {
                is_test_kw = true;
            } else {
                size_t tp = 4u;
                is_test_kw = !uc.is_word(prism::ds::utf8_next(ml.ptr, ml.len, tp));
                if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            }
        }
        if (is_test_kw) {
            uint32_t end = zig_item_end(mspan, mlines, i, true, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            ByteSpan orig = line_at(src, lines, i);
            ByteSpan label{nullptr, 0};
            if (orig.starts_with("test", 4u)) {
                size_t p = skip_py_ws(orig, 4u);
                if (p > 4u && p < orig.len) {
                    if (orig.ptr[p] == '"') {
                        size_t q = p + 1u;
                        bool closed = false;
                        while (q < orig.len) {
                            if (orig.ptr[q] == '"') { closed = true; break; }
                            if (orig.ptr[q] == '\\' && q + 1u < orig.len) {
                                ++q;
                                prism::ds::utf8_next(orig.ptr, orig.len, q);
                                continue;
                            }
                            ++q;
                        }
                        if (closed) label = ByteSpan{orig.ptr + p + 1u, q - (p + 1u)};
                    } else if (is_ascii_id_start(orig.ptr[p])) {
                        size_t q = p + 1u;
                        while (q < orig.len && (is_ascii_id_cont(orig.ptr[q]) || orig.ptr[q] == '.')) ++q;
                        label = ByteSpan{orig.ptr + p, q - p};
                    }
                }
            }
            slug_buf.clear();
            // Python: re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_").lower() or "anon"
            // Note: because [^A-Za-z0-9]+ strips non-ASCII BEFORE .lower(), U+0130/U+212A become '_' (pure ASCII filter)!
            bool need_sep = false, emitted = false;
            for (size_t k = 0u; k < label.len; ++k) {
                uint8_t c = label.ptr[k];
                if (prism::ds::is_ascii_alnum(c)) {
                    if (need_sep && emitted && !slug_buf.push('_')) return PRISM_ERR_NOMEM;
                    need_sep = false;
                    emitted = true;
                    if (!slug_buf.push(prism::ds::ascii_lower(c))) return PRISM_ERR_NOMEM;
                } else {
                    need_sep = true;
                }
            }
            if (slug_buf.len == 0u && !str_append_cstr(slug_buf, "anon")) return PRISM_ERR_NOMEM;
            eid_buf.clear();
            if (!str_append_span(eid_buf, path) || !str_append_cstr(eid_buf, "::test_") ||
                !str_append_bytes(eid_buf, slug_buf.data, slug_buf.len) || !str_append_cstr(eid_buf, "@L") ||
                !str_append_u32_dec(eid_buf, static_cast<uint32_t>(i + 1u))) {
                return PRISM_ERR_NOMEM;
            }
            if (!b.seen.insert(ByteSpan{eid_buf.data, eid_buf.len})) return PRISM_ERR_NOMEM;
            if (!build_slash_sig(src, lines, first, i, ByteSpan{nullptr, 0}, false, sig_buf)) return PRISM_ERR_NOMEM;
            if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("func"),
                            start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
            floor = end;
            i = end;
            continue;
        }

        // comptime\s*\{
        if (ml.starts_with("comptime", 8u)) {
            size_t p = skip_py_ws(ml, 8u);
            if (p < ml.len && ml.ptr[p] == '{') {
                uint32_t end = zig_item_end(mspan, mlines, i, true, uc);
                if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                name_buf.clear();
                if (!str_append_cstr(name_buf, "comptime@L") || !str_append_u32_dec(name_buf, static_cast<uint32_t>(i + 1u))) {
                    return PRISM_ERR_NOMEM;
                }
                if (!b.make_unique_colon_eid(path, ByteSpan{name_buf.data, name_buf.len}, start, eid_buf)) return PRISM_ERR_NOMEM;
                if (!build_slash_sig(src, lines, first, i, ByteSpan{nullptr, 0}, false, sig_buf)) return PRISM_ERR_NOMEM;
                if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("block"),
                                start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                    return PRISM_ERR_NOMEM;
                }
                floor = end;
                i = end;
                continue;
            }
        }

        ByteSpan decl_name{nullptr, 0};
        size_t decl_end = 0u;
        if (!zig_match_decl(ml, &decl_name, &decl_end)) {
            ++i;
            continue;
        }
        uint32_t end = zig_item_end(mspan, mlines, i, false, uc);
        if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
        if (!zig_resolve_name(decl_name, line_at(src, lines, i), "decl_L", static_cast<uint32_t>(i + 1u), name_buf)) {
            return PRISM_ERR_NOMEM;
        }
        bool is_ct = zig_search_container(ml, decl_end, uc);
        if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
        if (!is_ct) {
            head_buf.clear();
            if (!str_append_span(head_buf, trim_py_space(line_at(src, lines, i)))) return PRISM_ERR_NOMEM;
            if (end > i + 1u && !str_append_cstr(head_buf, " ...")) return PRISM_ERR_NOMEM;
            if (!build_slash_sig(src, lines, first, i, ByteSpan{head_buf.data, head_buf.len}, true, sig_buf)) {
                return PRISM_ERR_NOMEM;
            }
            if (!b.make_unique_colon_eid(path, ByteSpan{name_buf.data, name_buf.len}, start, eid_buf)) return PRISM_ERR_NOMEM;
            if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("const"),
                            start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
            floor = end;
            i = end;
            continue;
        }

        if (!zig_emit_container(path, src, lines, mspan, mlines, explicit_band,
                                first, i, end, ByteSpan{name_buf.data, name_buf.len}, 4, uc, b)) {
            return uc.unsupported ? PRISM_ERR_UNSUPPORTED : PRISM_ERR_NOMEM;
        }
        floor = end;
        i = end;
    }

    if (b.evs.len == 0u) {
        bool any_nb = false;
        for (size_t k = 0u; k < lines.len; ++k) {
            if (trim_py_space(line_at(src, lines, k)).len > 0u) { any_nb = true; break; }
        }
        if (any_nb) {
            size_t cur = 0u;
            uint32_t part = 1u;
            while (cur < lines.len) {
                size_t ce = (cur + 140u < lines.len) ? (cur + 140u) : lines.len;
                ByteSpan sig = prism::ds::cspan("zig_doc");
                for (size_t k = cur; k < ce; ++k) {
                    ByteSpan tr = trim_py_space(line_at(src, lines, k));
                    if (tr.len > 0u) { sig = tr; break; }
                }
                if (!clip_n_cp(sig, 100u, sig_buf)) return PRISM_ERR_NOMEM;
                name_buf.clear();
                if (!str_append_cstr(name_buf, "zig_doc_p") || !str_append_u32_dec(name_buf, part)) return PRISM_ERR_NOMEM;
                if (!b.make_unique_colon_eid(path, ByteSpan{name_buf.data, name_buf.len},
                                             static_cast<uint32_t>(cur + 1u), eid_buf)) {
                    return PRISM_ERR_NOMEM;
                }
                if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("doc"),
                                static_cast<uint32_t>(cur + 1u), static_cast<uint32_t>(ce),
                                ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                    return PRISM_ERR_NOMEM;
                }
                cur = ce;
                ++part;
            }
        }
    }
    return PRISM_OK;
}

// ================================================================
// 5. Rust extractor (extract_rust_skeleton)
// ================================================================

inline bool is_hex_digit(uint8_t c) noexcept {
    return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
}

inline size_t rust_skip_vis(ByteSpan s, size_t pos) noexcept {
    // Matches r"(?:pub(?:\s*\([^)]*\))?\s+)?"
    if (s.len - pos < 3u || prism::rt::mem_cmp(s.ptr + pos, "pub", 3u) != 0) return pos;
    size_t p = pos + 3u;
    size_t p_ws = skip_py_ws(s, p);
    if (p_ws < s.len && s.ptr[p_ws] == '(') {
        size_t cl = find_byte(s, ')', p_ws + 1u);
        if (cl != static_cast<size_t>(-1)) {
            size_t after = skip_py_ws(s, cl + 1u);
            if (after > cl + 1u) return after;
        }
    }
    if (p_ws > p) return p_ws;
    return pos;
}

inline bool rust_match_use(ByteSpan s) noexcept {
    // Matches r"^(?:pub(?:\([^)]*\))?\s+)?use\s+"
    size_t p = 0u;
    if (s.starts_with("pub", 3u)) {
        size_t q = 3u;
        if (q < s.len && s.ptr[q] == '(') {
            size_t cl = find_byte(s, ')', q + 1u);
            if (cl != static_cast<size_t>(-1)) {
                size_t a = skip_py_ws(s, cl + 1u);
                if (a > cl + 1u) p = a;
            }
        } else {
            size_t a = skip_py_ws(s, q);
            if (a > q) p = a;
        }
    }
    if (s.len - p >= 3u && prism::rt::mem_cmp(s.ptr + p, "use", 3u) == 0) {
        return skip_py_ws(s, p + 3u) > p + 3u;
    }
    return false;
}

inline bool rust_match_const(ByteSpan s, ByteSpan* out_name) noexcept {
    // Matches r"^" + _RUST_VIS + r"(const|static)\s+(?:mut\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*:"
    size_t p = rust_skip_vis(s, 0u);
    if (s.len - p >= 5u && prism::rt::mem_cmp(s.ptr + p, "const", 5u) == 0) {
        size_t q = skip_py_ws(s, p + 5u);
        if (q == p + 5u) return false;
        p = q;
    } else if (s.len - p >= 6u && prism::rt::mem_cmp(s.ptr + p, "static", 6u) == 0) {
        size_t q = skip_py_ws(s, p + 6u);
        if (q == p + 6u) return false;
        p = q;
    } else {
        return false;
    }
    auto try_name_colon = [&](size_t pos) noexcept -> bool {
        if (pos >= s.len || !is_ascii_id_start(s.ptr[pos])) return false;
        size_t j = pos + 1u;
        while (j < s.len && is_ascii_id_cont(s.ptr[j])) ++j;
        size_t k = skip_py_ws(s, j);
        if (k < s.len && s.ptr[k] == ':') {
            *out_name = ByteSpan{s.ptr + pos, j - pos};
            return true;
        }
        return false;
    };
    if (s.len - p >= 3u && prism::rt::mem_cmp(s.ptr + p, "mut", 3u) == 0) {
        size_t q = skip_py_ws(s, p + 3u);
        if (q > p + 3u && try_name_colon(q)) return true;
    }
    return try_name_colon(p);
}

inline bool rust_match_fn(ByteSpan s, bool* out_is_async, ByteSpan* out_name) noexcept {
    // Matches r"^\s*" + _RUST_VIS + r"((?:(?:default|const|async|unsafe|extern(?:\s+\"[^\"]*\")?)\s+)*)fn\s+([A-Za-z_][A-Za-z0-9_]*)"
    size_t p = skip_py_ws(s, 0u);
    p = rust_skip_vis(s, p);
    const size_t mod_start = p;
    for (;;) {
        ByteSpan tail{s.ptr + p, s.len - p};
        if (tail.starts_with("default", 7u) && skip_py_ws(s, p + 7u) > p + 7u) {
            p = skip_py_ws(s, p + 7u);
        } else if (tail.starts_with("const", 5u) && skip_py_ws(s, p + 5u) > p + 5u) {
            p = skip_py_ws(s, p + 5u);
        } else if (tail.starts_with("async", 5u) && skip_py_ws(s, p + 5u) > p + 5u) {
            p = skip_py_ws(s, p + 5u);
        } else if (tail.starts_with("unsafe", 6u) && skip_py_ws(s, p + 6u) > p + 6u) {
            p = skip_py_ws(s, p + 6u);
        } else if (tail.starts_with("extern", 6u)) {
            size_t q = skip_py_ws(s, p + 6u);
            if (q == p + 6u) break;
            if (q < s.len && s.ptr[q] == '"') {
                size_t cl = find_byte(s, '"', q + 1u);
                if (cl == static_cast<size_t>(-1)) break;
                size_t q2 = skip_py_ws(s, cl + 1u);
                if (q2 == cl + 1u) break;
                p = q2;
            } else {
                p = q;
            }
        } else {
            break;
        }
    }
    if (s.len - p < 2u || prism::rt::mem_cmp(s.ptr + p, "fn", 2u) != 0) return false;
    size_t q = skip_py_ws(s, p + 2u);
    if (q == p + 2u || q >= s.len || !is_ascii_id_start(s.ptr[q])) return false;
    size_t j = q + 1u;
    while (j < s.len && is_ascii_id_cont(s.ptr[j])) ++j;
    // Match Python `"async" in m_fn.group(1).split()` identically
    bool is_async = false;
    {
        size_t wp = mod_start;
        while (wp < p) {
            size_t w0 = wp;
            while (wp < p) {
                if (s.ptr[wp] < 0x80u) {
                    if (prism::ds::is_py_space(s.ptr[wp])) break;
                    ++wp;
                } else {
                    size_t nxt = wp;
                    if (prism::ds::is_py_space(prism::ds::utf8_next(s.ptr, p, nxt))) break;
                    wp = nxt;
                }
            }
            if (wp - w0 == 5u && prism::rt::mem_cmp(s.ptr + w0, "async", 5u) == 0) {
                is_async = true;
                break;
            }
            wp = skip_py_ws(ByteSpan{s.ptr, p}, wp);
        }
    }
    *out_is_async = is_async;
    *out_name = ByteSpan{s.ptr + q, j - q};
    return true;
}

inline bool rust_match_macro_def(ByteSpan s, ByteSpan* out_name) noexcept {
    // Matches r"^" + _RUST_VIS + r"(?:macro_rules!\s+|macro\s+)([A-Za-z_][A-Za-z0-9_]*)"
    size_t p = rust_skip_vis(s, 0u);
    if (s.len - p >= 12u && prism::rt::mem_cmp(s.ptr + p, "macro_rules!", 12u) == 0) {
        size_t q = skip_py_ws(s, p + 12u);
        if (q == p + 12u) return false;
        p = q;
    } else if (s.len - p >= 5u && prism::rt::mem_cmp(s.ptr + p, "macro", 5u) == 0) {
        size_t q = skip_py_ws(s, p + 5u);
        if (q == p + 5u) return false;
        p = q;
    } else {
        return false;
    }
    if (p >= s.len || !is_ascii_id_start(s.ptr[p])) return false;
    size_t j = p + 1u;
    while (j < s.len && is_ascii_id_cont(s.ptr[j])) ++j;
    *out_name = ByteSpan{s.ptr + p, j - p};
    return true;
}

inline bool rust_match_macro_call(ByteSpan s, ByteSpan* out_name, uint8_t* out_delim) noexcept {
    // Matches r"^([A-Za-z_][A-Za-z0-9_:]*)\s*!\s*([\{\[\(])"
    if (s.len == 0u || !is_ascii_id_start(s.ptr[0])) return false;
    size_t j = 1u;
    while (j < s.len && (is_ascii_id_cont(s.ptr[j]) || s.ptr[j] == ':')) ++j;
    size_t k = skip_py_ws(s, j);
    if (k >= s.len || s.ptr[k] != '!') return false;
    k = skip_py_ws(s, k + 1u);
    if (k < s.len && (s.ptr[k] == '{' || s.ptr[k] == '[' || s.ptr[k] == '(')) {
        *out_name = ByteSpan{s.ptr, j};
        *out_delim = s.ptr[k];
        return true;
    }
    return false;
}

inline bool rust_match_extern(ByteSpan s, ByteSpan* out_abi) noexcept {
    // Matches r"^(?:unsafe\s+)?extern(?:\s+\"([^\"]*)\")?\s*\{"
    size_t p = 0u;
    if (s.starts_with("unsafe", 6u)) {
        size_t q = skip_py_ws(s, 6u);
        if (q > 6u) p = q;
    }
    if (s.len - p < 6u || prism::rt::mem_cmp(s.ptr + p, "extern", 6u) != 0) return false;
    p += 6u;
    ByteSpan abi{nullptr, 0};
    size_t q = skip_py_ws(s, p);
    if (q > p && q < s.len && s.ptr[q] == '"') {
        size_t cl = find_byte(s, '"', q + 1u);
        if (cl == static_cast<size_t>(-1)) return false;
        abi = ByteSpan{s.ptr + q + 1u, cl - (q + 1u)};
        q = skip_py_ws(s, cl + 1u);
    }
    if (q < s.len && s.ptr[q] == '{') {
        *out_abi = abi;
        return true;
    }
    return false;
}

inline bool rust_match_impl(ByteSpan s, UniCheck& uc) noexcept {
    // Matches r"^(?:unsafe\s+)?impl\b"
    size_t p = 0u;
    if (s.starts_with("unsafe", 6u)) {
        size_t q = skip_py_ws(s, 6u);
        if (q > 6u) p = q;
    }
    if (s.len - p < 4u || prism::rt::mem_cmp(s.ptr + p, "impl", 4u) != 0) return false;
    if (p + 4u == s.len) return true;
    size_t tmp = p + 4u;
    return !uc.is_word(prism::ds::utf8_next(s.ptr, s.len, tmp));
}

inline bool rust_match_decl(ByteSpan s, ByteSpan* out_kw, ByteSpan* out_name) noexcept {
    // Matches r"^" + _RUST_VIS + r"(?:(async|unsafe|auto)\s+)*(fn|struct|enum|trait|impl|const|static|mod|type)\s+([A-Za-z_][A-Za-z0-9_]*)"
    size_t p = rust_skip_vis(s, 0u);
    for (;;) {
        ByteSpan tail{s.ptr + p, s.len - p};
        if (tail.starts_with("async", 5u) && skip_py_ws(s, p + 5u) > p + 5u) p = skip_py_ws(s, p + 5u);
        else if (tail.starts_with("unsafe", 6u) && skip_py_ws(s, p + 6u) > p + 6u) p = skip_py_ws(s, p + 6u);
        else if (tail.starts_with("auto", 4u) && skip_py_ws(s, p + 4u) > p + 4u) p = skip_py_ws(s, p + 4u);
        else break;
    }
    static constexpr const char* kKws[] = {
        "struct", "static", "trait", "const", "enum", "impl", "type", "mod", "fn"
    };
    ByteSpan kw{nullptr, 0};
    for (const char* k : kKws) {
        size_t kl = prism::rt::c_strlen(k);
        if (s.len - p >= kl && prism::rt::mem_cmp(s.ptr + p, k, kl) == 0) {
            size_t q = skip_py_ws(s, p + kl);
            if (q > p + kl) {
                kw = ByteSpan{s.ptr + p, kl};
                p = q;
                break;
            }
        }
    }
    if (kw.len == 0u || p >= s.len || !is_ascii_id_start(s.ptr[p])) return false;
    size_t j = p + 1u;
    while (j < s.len && is_ascii_id_cont(s.ptr[j])) ++j;
    *out_kw = kw;
    *out_name = ByteSpan{s.ptr + p, j - p};
    return true;
}

inline int32_t rust_match_raw_str(ByteSpan ln, size_t c, size_t* out_end) noexcept {
    size_t p = c;
    if (p < ln.len && ln.ptr[p] == 'b') ++p;
    if (p >= ln.len || ln.ptr[p] != 'r') return -1;
    ++p;
    int32_t hashes = 0;
    while (p < ln.len && ln.ptr[p] == '#') { ++hashes; ++p; }
    if (p < ln.len && ln.ptr[p] == '"') {
        *out_end = p + 1u;
        return hashes;
    }
    return -1;
}

inline size_t rust_match_char_lit(ByteSpan ln, size_t c) noexcept {
    // Matches r"b?'(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F_]+\}|.)|[^\\'])'"
    size_t p = c;
    if (p < ln.len && ln.ptr[p] == 'b') ++p;
    if (p >= ln.len || ln.ptr[p] != '\'') return 0u;
    ++p;
    if (p >= ln.len) return 0u;
    if (ln.ptr[p] == '\\') {
        ++p;
        if (p >= ln.len) return 0u;
        if (ln.ptr[p] == 'x' && p + 2u < ln.len && is_hex_digit(ln.ptr[p + 1u]) && is_hex_digit(ln.ptr[p + 2u])) {
            p += 3u;
        } else if (ln.ptr[p] == 'u' && p + 1u < ln.len && ln.ptr[p + 1u] == '{') {
            size_t q = p + 2u;
            size_t cnt = 0u;
            while (q < ln.len && (is_hex_digit(ln.ptr[q]) || ln.ptr[q] == '_')) { ++q; ++cnt; }
            if (cnt > 0u && q < ln.len && ln.ptr[q] == '}') {
                p = q + 1u;
            } else {
                prism::ds::utf8_next(ln.ptr, ln.len, p);
            }
        } else {
            prism::ds::utf8_next(ln.ptr, ln.len, p);
        }
    } else if (ln.ptr[p] == '\'') {
        return 0u;
    } else {
        prism::ds::utf8_next(ln.ptr, ln.len, p);
    }
    if (p < ln.len && ln.ptr[p] == '\'') return p + 1u;
    return 0u;
}

inline uint32_t rust_item_end(
    ByteSpan src,
    const Buf<LineSpan>& lines,
    size_t start_idx,
    bool need_semi,
    UniCheck& uc
) noexcept {
    int32_t depth = 0;
    int32_t block_comment = 0;
    bool in_str = false;
    int32_t raw_hashes = -1;
    for (size_t idx = start_idx; idx < lines.len; ++idx) {
        ByteSpan ln = line_at(src, lines, idx);
        const size_t n = ln.len;
        size_t c = 0u;
        while (c < n) {
            const uint8_t ch = ln.ptr[c];
            if (block_comment > 0) {
                if (c + 1u < n && ch == '*' && ln.ptr[c + 1u] == '/') {
                    --block_comment;
                    c += 2u;
                } else if (c + 1u < n && ch == '/' && ln.ptr[c + 1u] == '*') {
                    ++block_comment;
                    c += 2u;
                } else {
                    ++c;
                }
                continue;
            }
            if (raw_hashes >= 0) {
                if (ch == '"') {
                    size_t rh = static_cast<size_t>(raw_hashes);
                    if (c + 1u + rh <= n) {
                        bool ok = true;
                        for (size_t k = 0u; k < rh; ++k) {
                            if (ln.ptr[c + 1u + k] != '#') { ok = false; break; }
                        }
                        if (ok) {
                            c += 1u + rh;
                            raw_hashes = -1;
                            continue;
                        }
                    }
                }
                ++c;
                continue;
            }
            if (in_str) {
                if (ch == '\\') {
                    ++c;
                    if (c < n) prism::ds::utf8_next(ln.ptr, n, c);
                    continue;
                }
                if (ch == '"') in_str = false;
                ++c;
                continue;
            }
            if (c + 1u < n && ch == '/' && ln.ptr[c + 1u] == '/') break;
            if (c + 1u < n && ch == '/' && ln.ptr[c + 1u] == '*') {
                block_comment = 1;
                c += 2u;
                continue;
            }
            if (ch == 'r' || ch == 'b') {
                bool prev_ident = false;
                if (c > 0u) {
                    uint32_t pcp = prev_utf8_cp(ln.ptr, c);
                    prev_ident = (pcp == '_') || uc.is_alnum(pcp);
                    if (uc.unsupported) return static_cast<uint32_t>(lines.len);
                }
                if (!prev_ident) {
                    size_t end_raw = 0u;
                    int32_t rh = rust_match_raw_str(ln, c, &end_raw);
                    if (rh >= 0) {
                        raw_hashes = rh;
                        c = end_raw;
                        continue;
                    }
                    if (ch == 'b' && c + 1u < n && ln.ptr[c + 1u] == '\'') {
                        size_t ce = rust_match_char_lit(ln, c);
                        c = (ce > 0u) ? ce : (c + 1u);
                        continue;
                    }
                }
            }
            if (ch == '"') {
                in_str = true;
                ++c;
                continue;
            }
            if (ch == '\'') {
                size_t ce = rust_match_char_lit(ln, c);
                c = (ce > 0u) ? ce : (c + 1u);
                continue;
            }
            if (ch == '(' || ch == '[' || ch == '{') {
                ++depth;
            } else if (ch == ')' || ch == ']' || ch == '}') {
                --depth;
                if (ch == '}' && depth <= 0 && !need_semi) {
                    return static_cast<uint32_t>(idx + 1u);
                }
            } else if (ch == ';' && depth <= 0) {
                return static_cast<uint32_t>(idx + 1u);
            }
            ++c;
        }
    }
    return static_cast<uint32_t>(lines.len);
}

inline bool rust_impl_header(
    ByteSpan src,
    const Buf<LineSpan>& lines,
    size_t start_idx,
    size_t* out_open_idx,
    Buf<uint8_t>& out_header,
    Buf<uint8_t>& out_clean,
    UniCheck& uc
) noexcept {
    size_t open_idx = start_idx;
    Buf<uint8_t> raw_parts;
    size_t hi = (start_idx + 64u < lines.len) ? (start_idx + 64u) : lines.len;
    for (size_t idx = start_idx; idx < hi; ++idx) {
        ByteSpan code = split_before_slash2(line_at(src, lines, idx));
        open_idx = idx;
        size_t bpos = find_byte(code, '{', 0u);
        ByteSpan rtr = rtrim_py_space(code);
        if (bpos != static_cast<size_t>(-1) || (rtr.len > 0u && rtr.ptr[rtr.len - 1u] == ';')) {
            ByteSpan part = (bpos != static_cast<size_t>(-1)) ? ByteSpan{code.ptr, bpos} : code;
            if (raw_parts.len > 0u && !raw_parts.push(' ')) return false;
            if (!str_append_span(raw_parts, part)) return false;
            break;
        }
        if (raw_parts.len > 0u && !raw_parts.push(' ')) return false;
        if (!str_append_span(raw_parts, code)) return false;
    }

    // header = " ".join(raw_parts.split())
    out_header.clear();
    {
        size_t pos = 0u;
        bool in_w = false, any = false;
        while (pos < raw_parts.len) {
            size_t st = pos;
            uint32_t cp = prism::ds::utf8_next(raw_parts.data, raw_parts.len, pos);
            if (prism::ds::is_py_space(cp)) {
                in_w = false;
            } else {
                if (!in_w && any && !out_header.push(' ')) return false;
                if (!str_append_bytes(out_header, raw_parts.data + st, pos - st)) return false;
                in_w = true;
                any = true;
            }
        }
    }

    ByteSpan hspan{out_header.data, out_header.len};
    size_t imp_pos = find_bytes(hspan, "impl", 4u, 0u);
    ByteSpan rest = (imp_pos != static_cast<size_t>(-1))
        ? ByteSpan{hspan.ptr + imp_pos + 4u, hspan.len - (imp_pos + 4u)}
        : hspan;

    Buf<uint8_t> no_angles;
    int32_t angle = 0;
    for (size_t pos = 0u; pos < rest.len; ++pos) {
        uint8_t ch = rest.ptr[pos];
        if (ch == '<') {
            ++angle;
        } else if (ch == '>' && angle > 0 && (pos == 0u || rest.ptr[pos - 1u] != '-')) {
            --angle;
        } else if (angle == 0) {
            if (!no_angles.push(ch)) return false;
        }
    }

    // Split before \bwhere\b
    size_t name_len = no_angles.len;
    for (size_t p = 0u; p + 5u <= no_angles.len; ++p) {
        if (prism::rt::mem_cmp(no_angles.data + p, "where", 5u) == 0) {
            bool left_ok = (p == 0u) || !uc.is_word(prev_utf8_cp(no_angles.data, p));
            if (uc.unsupported) return false;
            bool right_ok = (p + 5u == no_angles.len) || !uc.is_word([&]() noexcept {
                size_t t = p + 5u; return prism::ds::utf8_next(no_angles.data, no_angles.len, t);
            }());
            if (uc.unsupported) return false;
            if (left_ok && right_ok) {
                name_len = p;
                break;
            }
        }
    }

    // clean = re.sub(r"[^A-Za-z0-9_:]+", "_", name_src).strip("_")
    out_clean.clear();
    bool need_sep = false, emitted = false;
    size_t pos = 0u;
    while (pos < name_len) {
        uint8_t b = no_angles.data[pos];
        if (b < 0x80u) {
            ++pos;
            if (prism::ds::is_ascii_alnum(b) || b == '_' || b == ':') {
                if (need_sep && emitted && !out_clean.push('_')) return false;
                need_sep = false;
                emitted = true;
                if (!out_clean.push(b)) return false;
            } else {
                need_sep = true;
            }
        } else {
            prism::ds::utf8_next(no_angles.data, name_len, pos);
            need_sep = true;
        }
    }
    while (out_clean.len > 0u && out_clean.data[out_clean.len - 1u] == '_') --out_clean.len;
    size_t lead = 0u;
    while (lead < out_clean.len && out_clean.data[lead] == '_') ++lead;
    if (lead > 0u) {
        size_t rem = out_clean.len - lead;
        for (size_t k = 0u; k < rem; ++k) out_clean.data[k] = out_clean.data[lead + k];
        out_clean.len = rem;
    }

    *out_open_idx = open_idx;
    return true;
}

inline size_t rust_attr_start_of(ByteSpan src, const Buf<LineSpan>& lines, size_t idx, size_t lo) noexcept {
    while (idx > lo) {
        ByteSpan prev = trim_py_space(line_at(src, lines, idx - 1u));
        if (prev.starts_with("#[", 2u) || prev.starts_with("///", 3u)) {
            --idx;
            continue;
        }
        if (prev.len > 0u && prev.ptr[prev.len - 1u] == ']') {
            size_t k = idx - 1u;
            int32_t depth = 0;
            bool found = false;
            size_t found_k = 0u;
            for (;;) {
                ByteSpan lk = line_at(src, lines, k);
                for (size_t c = lk.len; c > 0u; --c) {
                    if (lk.ptr[c - 1u] == ']') ++depth;
                    else if (lk.ptr[c - 1u] == '[') --depth;
                }
                if (depth <= 0) {
                    if (ltrim_py_space(lk).starts_with("#[", 2u)) {
                        found = true;
                        found_k = k;
                    }
                    break;
                }
                if (k == lo) break;
                --k;
            }
            if (found) {
                idx = found_k;
                continue;
            }
        }
        break;
    }
    return idx;
}

inline bool rust_sig_of(
    ByteSpan src,
    const Buf<LineSpan>& lines,
    ByteSpan head,
    size_t first,
    size_t decl,
    Buf<uint8_t>& out
) noexcept {
    ByteSpan s = trim_py_space(head);
    while (s.len > 0u && s.ptr[s.len - 1u] == '{') --s.len;
    s = trim_py_space(s);
    bool has_doc = false;
    ByteSpan doc{nullptr, 0};
    for (size_t k = first; k < decl; ++k) {
        ByteSpan ln = line_at(src, lines, k);
        if (ltrim_py_space(ln).starts_with("///", 3u)) {
            ByteSpan tr = trim_py_space(ln);
            doc = (tr.len >= 3u) ? trim_py_space(ByteSpan{tr.ptr + 3u, tr.len - 3u}) : ByteSpan{nullptr, 0};
            has_doc = true;
            break;
        }
    }
    if (!has_doc) return clip_sig(s, out);
    Buf<uint8_t> tmp;
    if (!str_append_span(tmp, s) || !str_append_cstr(tmp, "  // ") || !str_append_span(tmp, doc)) return false;
    return clip_sig(ByteSpan{tmp.data, tmp.len}, out);
}

inline PrismStatus rust_scan_scope(
    ByteSpan path,
    ByteSpan src,
    const Buf<LineSpan>& lines,
    int8_t explicit_band,
    size_t lo,
    size_t hi,
    ByteSpan prefix,
    size_t indent_cps,
    uint32_t nest_depth,
    UniCheck& uc,
    PolyBuilder& b
) noexcept {
    if (nest_depth > kMaxNestDepth) return PRISM_ERR_UNSUPPORTED;
    Buf<uint8_t> eid_buf, sig_buf, head_buf, hdr_buf, clean_buf, base_buf, sub_pfx;

    auto make_prefixed_eid = [&](ByteSpan name, uint32_t start, Buf<uint8_t>& out_eid) noexcept -> bool {
        base_buf.clear();
        if (!str_append_span(base_buf, path) || !str_append_cstr(base_buf, "::") ||
            !str_append_span(base_buf, prefix) || !str_append_span(base_buf, name)) {
            return false;
        }
        return b.make_unique_eid(ByteSpan{base_buf.data, base_buf.len}, start, out_eid);
    };

    size_t floor = lo;
    size_t i = lo;
    while (i < hi) {
        ByteSpan full_ln = line_at(src, lines, i);
        if (trim_py_space(full_ln).len == 0u) { ++i; continue; }
        size_t ind_b = 0u, ind_c = 0u;
        leading_space_info(full_ln, &ind_b, &ind_c);
        if (ind_c != indent_cps) { ++i; continue; }
        ByteSpan raw_ln{full_ln.ptr + ind_b, full_ln.len - ind_b};

        if (indent_cps == 0u && prefix.len == 0u && b.evs.len == 0u &&
            (raw_ln.starts_with("//!", 3u) || raw_ln.starts_with("/*!", 3u))) {
            size_t end_doc = i + 1u;
            ByteSpan summary{nullptr, 0};
            if (raw_ln.starts_with("//!", 3u)) {
                size_t j = i;
                while (j < hi && line_at(src, lines, j).starts_with("//!", 3u)) {
                    if (summary.len == 0u) {
                        ByteSpan l = line_at(src, lines, j);
                        ByteSpan cand = trim_py_space(ByteSpan{l.ptr + 3u, l.len - 3u});
                        if (cand.len > 0u) summary = cand;
                    }
                    ++j;
                }
                end_doc = j;
            } else {
                size_t j = i;
                while (j < hi && find_bytes(line_at(src, lines, j), "*/", 2u, 0u) == static_cast<size_t>(-1)) {
                    ++j;
                }
                end_doc = (j + 1u < hi) ? (j + 1u) : hi;
                for (size_t k = i; k < end_doc; ++k) {
                    ByteSpan s = trim_py_space(line_at(src, lines, k));
                    size_t p = 0u;
                    while (p < s.len && (s.ptr[p] == '/' || s.ptr[p] == '*' || s.ptr[p] == '!' || s.ptr[p] == ' ')) ++p;
                    size_t e = s.len;
                    while (e > p && (s.ptr[e - 1u] == '*' || s.ptr[e - 1u] == '/')) --e;
                    ByteSpan cleaned = trim_py_space(ByteSpan{s.ptr + p, e - p});
                    if (cleaned.len > 0u) { summary = cleaned; break; }
                }
            }
            ByteSpan eff_sum = summary.len > 0u ? summary : trim_py_space(raw_ln);
            if (!clip_sig(eff_sum, sig_buf)) return PRISM_ERR_NOMEM;
            if (!b.make_unique_colon_eid(path, prism::ds::cspan("__doc__"), static_cast<uint32_t>(i + 1u), eid_buf)) {
                return PRISM_ERR_NOMEM;
            }
            if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("doc"),
                            static_cast<uint32_t>(i + 1u), static_cast<uint32_t>(end_doc),
                            ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
            floor = end_doc;
            i = (i + 1u > end_doc) ? (i + 1u) : end_doc;
            continue;
        }

        const size_t attr_start = rust_attr_start_of(src, lines, i, floor);
        const uint32_t start = static_cast<uint32_t>(attr_start + 1u);

        // use / pub use coalescing
        if (rust_match_use(raw_ln)) {
            uint32_t end = rust_item_end(src, lines, i, true, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            size_t j = end;
            while (j < hi && (j < static_cast<size_t>(start) + 160u)) {
                ByteSpan lj = line_at(src, lines, j);
                if (trim_py_space(lj).len == 0u) { ++j; continue; }
                size_t jb = 0u, jc = 0u;
                leading_space_info(lj, &jb, &jc);
                if (jc == indent_cps) {
                    ByteSpan nxt{lj.ptr + jb, lj.len - jb};
                    if (nxt.starts_with("#[", 2u)) {
                        size_t k = j;
                        while (k < hi && ltrim_py_space(line_at(src, lines, k)).starts_with("#[", 2u)) {
                            int32_t bd = 0;
                            while (k < hi) {
                                ByteSpan lk = line_at(src, lines, k);
                                for (size_t c = 0u; c < lk.len; ++c) {
                                    if (lk.ptr[c] == '[') ++bd;
                                    else if (lk.ptr[c] == ']' && bd > 0) --bd;
                                }
                                ++k;
                                if (bd == 0) break;
                            }
                        }
                        if (k < hi) {
                            size_t kb = 0u, kc = 0u;
                            ByteSpan lk = line_at(src, lines, k);
                            leading_space_info(lk, &kb, &kc);
                            if (kc == indent_cps && rust_match_use(ByteSpan{lk.ptr + kb, lk.len - kb})) {
                                end = rust_item_end(src, lines, k, true, uc);
                                if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                                j = end;
                                continue;
                            }
                        }
                        break;
                    }
                    if (rust_match_use(nxt)) {
                        end = rust_item_end(src, lines, j, true, uc);
                        if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                        j = end;
                        continue;
                    }
                }
                break;
            }
            if (!make_prefixed_eid(prism::ds::cspan("imports"), start, eid_buf)) return PRISM_ERR_NOMEM;
            if (!rust_sig_of(src, lines, raw_ln, attr_start, i, sig_buf)) return PRISM_ERR_NOMEM;
            if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("imports"),
                            start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
            floor = end;
            i = (i + 1u > end) ? (i + 1u) : end;
            continue;
        }

        // const / static
        ByteSpan cname{nullptr, 0};
        if (rust_match_const(raw_ln, &cname)) {
            uint32_t end = rust_item_end(src, lines, i, true, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            if (!make_prefixed_eid(cname, start, eid_buf)) return PRISM_ERR_NOMEM;
            head_buf.clear();
            if (!str_append_span(head_buf, trim_py_space(raw_ln))) return PRISM_ERR_NOMEM;
            if (end > i + 1u && !str_append_cstr(head_buf, " ...")) return PRISM_ERR_NOMEM;
            if (!rust_sig_of(src, lines, ByteSpan{head_buf.data, head_buf.len}, attr_start, i, sig_buf)) return PRISM_ERR_NOMEM;
            if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("const"),
                            start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
            floor = end;
            i = (i + 1u > end) ? (i + 1u) : end;
            continue;
        }

        // Free fn
        bool fn_async = false;
        ByteSpan fname{nullptr, 0};
        if (rust_match_fn(raw_ln, &fn_async, &fname)) {
            uint32_t end = rust_item_end(src, lines, i, false, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            if (!make_prefixed_eid(fname, start, eid_buf)) return PRISM_ERR_NOMEM;
            if (!rust_sig_of(src, lines, raw_ln, attr_start, i, sig_buf)) return PRISM_ERR_NOMEM;
            if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len},
                            prism::ds::cspan(fn_async ? "async_func" : "func"),
                            start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
            floor = end;
            i = (i + 1u > end) ? (i + 1u) : end;
            continue;
        }

        // macro_rules! / pub macro
        ByteSpan mname{nullptr, 0};
        if (rust_match_macro_def(raw_ln, &mname)) {
            uint32_t end = rust_item_end(src, lines, i, false, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            if (!make_prefixed_eid(mname, start, eid_buf)) return PRISM_ERR_NOMEM;
            if (!rust_sig_of(src, lines, raw_ln, attr_start, i, sig_buf)) return PRISM_ERR_NOMEM;
            if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("func"),
                            start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
            floor = end;
            i = (i + 1u > end) ? (i + 1u) : end;
            continue;
        }

        // extern "ABI" { ... }
        ByteSpan abi_raw{nullptr, 0};
        if (rust_match_extern(raw_ln, &abi_raw)) {
            uint32_t end = rust_item_end(src, lines, i, false, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            clean_buf.clear();
            if (!append_clean_slug(abi_raw.len > 0u ? abi_raw : prism::ds::cspan("C"), true, false, '_', clean_buf)) {
                return PRISM_ERR_NOMEM;
            }
            if (clean_buf.len == 0u && !str_append_cstr(clean_buf, "C")) return PRISM_ERR_NOMEM;
            head_buf.clear();
            if (!str_append_cstr(head_buf, "extern_") || !str_append_bytes(head_buf, clean_buf.data, clean_buf.len)) {
                return PRISM_ERR_NOMEM;
            }
            if (!make_prefixed_eid(ByteSpan{head_buf.data, head_buf.len}, start, eid_buf)) return PRISM_ERR_NOMEM;
            Buf<uint8_t> ext_eid;
            if (!str_append_bytes(ext_eid, eid_buf.data, eid_buf.len)) return PRISM_ERR_NOMEM;

            struct RustMeth { size_t m_first; size_t m_decl; uint32_t m_end; ByteSpan name; };
            Buf<RustMeth> methods;
            size_t m_floor = i + 1u;
            size_t k = i + 1u;
            while (k + 1u < static_cast<size_t>(end)) {
                bool ma = false;
                ByteSpan mn{nullptr, 0};
                if (!rust_match_fn(line_at(src, lines, k), &ma, &mn)) { ++k; continue; }
                uint32_t m_end = rust_item_end(src, lines, k, false, uc);
                if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                if (end > 0u && m_end > end - 1u) m_end = end - 1u;
                size_t m_first = rust_attr_start_of(src, lines, k, m_floor);
                if (!methods.push(RustMeth{m_first, k, m_end, mn})) return PRISM_ERR_NOMEM;
                if (m_end > m_floor) m_floor = m_end;
                k = (k + 1u > m_end) ? (k + 1u) : m_end;
            }
            if (!rust_sig_of(src, lines, raw_ln, attr_start, i, sig_buf)) return PRISM_ERR_NOMEM;
            if (methods.len == 0u) {
                if (!b.push_raw(ByteSpan{ext_eid.data, ext_eid.len}, prism::ds::cspan("class"),
                                start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                    return PRISM_ERR_NOMEM;
                }
            } else {
                uint32_t head_end = static_cast<uint32_t>(methods.data[0].m_first);
                while (head_end > i + 1u && trim_py_space(line_at(src, lines, head_end - 1u)).len == 0u) --head_end;
                if (!b.push_raw(ByteSpan{ext_eid.data, ext_eid.len}, prism::ds::cspan("class"),
                                start, head_end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, end)) {
                    return PRISM_ERR_NOMEM;
                }
                for (size_t mi = 0u; mi < methods.len; ++mi) {
                    const RustMeth& m = methods.data[mi];
                    base_buf.clear();
                    if (!str_append_bytes(base_buf, ext_eid.data, ext_eid.len) || !base_buf.push('.') ||
                        !str_append_span(base_buf, m.name)) return PRISM_ERR_NOMEM;
                    if (!b.make_unique_eid(ByteSpan{base_buf.data, base_buf.len}, static_cast<uint32_t>(m.m_first + 1u), eid_buf)) {
                        return PRISM_ERR_NOMEM;
                    }
                    if (!rust_sig_of(src, lines, line_at(src, lines, m.m_decl), m.m_first, m.m_decl, sig_buf)) return PRISM_ERR_NOMEM;
                    if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("method"),
                                    static_cast<uint32_t>(m.m_first + 1u), m.m_end,
                                    ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                        return PRISM_ERR_NOMEM;
                    }
                }
            }
            floor = end;
            i = (i + 1u > end) ? (i + 1u) : end;
            continue;
        }

        // impl block
        bool is_impl_blk = rust_match_impl(raw_ln, uc);
        if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
        if (is_impl_blk) {
            size_t open_idx = i;
            if (!rust_impl_header(src, lines, i, &open_idx, hdr_buf, clean_buf, uc)) {
                return uc.unsupported ? PRISM_ERR_UNSUPPORTED : PRISM_ERR_NOMEM;
            }
            uint32_t end = rust_item_end(src, lines, i, false, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            if (clean_buf.len == 0u) {
                if (!str_append_cstr(clean_buf, "impl@L") || !str_append_u32_dec(clean_buf, static_cast<uint32_t>(i + 1u))) {
                    return PRISM_ERR_NOMEM;
                }
            }
            if (!make_prefixed_eid(ByteSpan{clean_buf.data, clean_buf.len}, start, eid_buf)) return PRISM_ERR_NOMEM;
            Buf<uint8_t> impl_eid;
            if (!str_append_bytes(impl_eid, eid_buf.data, eid_buf.len)) return PRISM_ERR_NOMEM;

            size_t impl_item_indent = indent_cps + 4u;
            for (size_t j = open_idx + 1u; j + 1u < static_cast<size_t>(end); ++j) {
                ByteSpan lj = line_at(src, lines, j);
                if (trim_py_space(lj).len == 0u) continue;
                size_t jb = 0u, jc = 0u;
                leading_space_info(lj, &jb, &jc);
                ByteSpan ls{lj.ptr + jb, lj.len - jb};
                if (!ls.starts_with("//", 2u) && !ls.starts_with("/*", 2u) &&
                    !ls.starts_with("*", 1u) && !ls.starts_with("#[", 2u)) {
                    impl_item_indent = jc;
                    break;
                }
            }

            struct ImplChild {
                size_t m_first;
                size_t m_decl;
                uint32_t m_end;
                uint32_t name_off;
                uint32_t name_len;
                const char* kind;
            };
            Buf<ImplChild> methods;
            Buf<uint8_t> mnames;
            size_t m_floor = open_idx + 1u;
            size_t k = open_idx + 1u;
            while (k + 1u < static_cast<size_t>(end)) {
                ByteSpan lk = line_at(src, lines, k);
                bool ma = false;
                ByteSpan mn{nullptr, 0};
                if (rust_match_fn(lk, &ma, &mn)) {
                    uint32_t m_end = rust_item_end(src, lines, k, false, uc);
                    if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                    if (end > 0u && m_end > end - 1u) m_end = end - 1u;
                    size_t m_first = rust_attr_start_of(src, lines, k, m_floor);
                    uint32_t noff = static_cast<uint32_t>(mnames.len);
                    if (!str_append_span(mnames, mn)) return PRISM_ERR_NOMEM;
                    if (!methods.push(ImplChild{m_first, k, m_end, noff, static_cast<uint32_t>(mn.len), "method"})) {
                        return PRISM_ERR_NOMEM;
                    }
                    if (m_end > m_floor) m_floor = m_end;
                    k = (k + 1u > m_end) ? (k + 1u) : m_end;
                    continue;
                }
                size_t kb = 0u, kc = 0u;
                leading_space_info(lk, &kb, &kc);
                ByteSpan k_lstrip{lk.ptr + kb, lk.len - kb};
                if (kc == impl_item_indent) {
                    ByteSpan mc_name{nullptr, 0};
                    uint8_t mc_delim = 0u;
                    if (rust_match_macro_call(k_lstrip, &mc_name, &mc_delim)) {
                        uint32_t m_end = rust_item_end(src, lines, k, mc_delim != '{', uc);
                        if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                        if (end > 0u && m_end > end - 1u) m_end = end - 1u;
                        size_t m_first = rust_attr_start_of(src, lines, k, m_floor);
                        uint32_t noff = static_cast<uint32_t>(mnames.len);
                        if (!str_append_span(mnames, mc_name) || !mnames.push('!')) return PRISM_ERR_NOMEM;
                        if (!methods.push(ImplChild{m_first, k, m_end, noff, static_cast<uint32_t>(mc_name.len + 1u), "block"})) {
                            return PRISM_ERR_NOMEM;
                        }
                        if (m_end > m_floor) m_floor = m_end;
                        k = (k + 1u > m_end) ? (k + 1u) : m_end;
                        continue;
                    }
                    ByteSpan ac_name{nullptr, 0};
                    if (rust_match_const(k_lstrip, &ac_name)) {
                        size_t m_first = rust_attr_start_of(src, lines, k, m_floor);
                        uint32_t m_end = rust_item_end(src, lines, k, true, uc);
                        if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                        if (end > 0u && m_end > end - 1u) m_end = end - 1u;
                        size_t c_scan = m_end;
                        while (c_scan + 1u < static_cast<size_t>(end)) {
                            size_t p = c_scan;
                            while (p + 1u < static_cast<size_t>(end)) {
                                ByteSpan ps = trim_py_space(line_at(src, lines, p));
                                if (ps.len == 0u || ps.starts_with("//", 2u) || ps.starts_with("/*", 2u) ||
                                    ps.starts_with("*", 1u) || ps.starts_with("#[", 2u)) {
                                    ++p;
                                    continue;
                                }
                                break;
                            }
                            if (p + 1u >= static_cast<size_t>(end)) break;
                            ByteSpan lp = line_at(src, lines, p);
                            size_t pb = 0u, pc = 0u;
                            leading_space_info(lp, &pb, &pc);
                            ByteSpan p_ls{lp.ptr + pb, lp.len - pb};
                            ByteSpan dummy_c{nullptr, 0};
                            if (pc == impl_item_indent && rust_match_const(p_ls, &dummy_c)) {
                                uint32_t n_end = rust_item_end(src, lines, p, true, uc);
                                if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                                if (end > 0u && n_end > end - 1u) n_end = end - 1u;
                                if (n_end <= m_first + 160u) {
                                    m_end = n_end;
                                    c_scan = n_end;
                                    continue;
                                }
                            }
                            break;
                        }
                        const char* c_kind = (m_end <= m_first + 40u) ? "const" : "block";
                        uint32_t noff = static_cast<uint32_t>(mnames.len);
                        if (!str_append_span(mnames, ac_name)) return PRISM_ERR_NOMEM;
                        if (!methods.push(ImplChild{m_first, k, m_end, noff, static_cast<uint32_t>(ac_name.len), c_kind})) {
                            return PRISM_ERR_NOMEM;
                        }
                        if (m_end > m_floor) m_floor = m_end;
                        k = (k + 1u > m_end) ? (k + 1u) : m_end;
                        continue;
                    }
                }
                ++k;
            }
            if (!rust_sig_of(src, lines, ByteSpan{hdr_buf.data, hdr_buf.len}, attr_start, i, sig_buf)) return PRISM_ERR_NOMEM;
            if (methods.len == 0u) {
                if (!b.push_raw(ByteSpan{impl_eid.data, impl_eid.len}, prism::ds::cspan("class"),
                                start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                    return PRISM_ERR_NOMEM;
                }
            } else {
                uint32_t head_end = static_cast<uint32_t>(methods.data[0].m_first);
                while (head_end > open_idx + 1u && trim_py_space(line_at(src, lines, head_end - 1u)).len == 0u) --head_end;
                if (!b.push_raw(ByteSpan{impl_eid.data, impl_eid.len}, prism::ds::cspan("class"),
                                start, head_end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, end)) {
                    return PRISM_ERR_NOMEM;
                }
                for (size_t mi = 0u; mi < methods.len; ++mi) {
                    const ImplChild& m = methods.data[mi];
                    base_buf.clear();
                    if (!str_append_bytes(base_buf, impl_eid.data, impl_eid.len) || !base_buf.push('.') ||
                        !str_append_bytes(base_buf, mnames.data + m.name_off, m.name_len)) return PRISM_ERR_NOMEM;
                    if (!b.make_unique_eid(ByteSpan{base_buf.data, base_buf.len}, static_cast<uint32_t>(m.m_first + 1u), eid_buf)) {
                        return PRISM_ERR_NOMEM;
                    }
                    if (!rust_sig_of(src, lines, line_at(src, lines, m.m_decl), m.m_first, m.m_decl, sig_buf)) return PRISM_ERR_NOMEM;
                    if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan(m.kind),
                                    static_cast<uint32_t>(m.m_first + 1u), m.m_end,
                                    ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                        return PRISM_ERR_NOMEM;
                    }
                }
            }
            floor = end;
            i = (i + 1u > end) ? (i + 1u) : end;
            continue;
        }

        // General Rust decl or top-level macro_call!
        ByteSpan kw{nullptr, 0}, dname{nullptr, 0};
        if (!rust_match_decl(raw_ln, &kw, &dname)) {
            ByteSpan mc_name{nullptr, 0};
            uint8_t mc_delim = 0u;
            if (rust_match_macro_call(raw_ln, &mc_name, &mc_delim)) {
                uint32_t end = rust_item_end(src, lines, i, mc_delim != '{', uc);
                if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                head_buf.clear();
                if (!str_append_span(head_buf, mc_name) || !head_buf.push('!')) return PRISM_ERR_NOMEM;
                if (!make_prefixed_eid(ByteSpan{head_buf.data, head_buf.len}, start, eid_buf)) return PRISM_ERR_NOMEM;
                if (!rust_sig_of(src, lines, raw_ln, attr_start, i, sig_buf)) return PRISM_ERR_NOMEM;
                if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("block"),
                                start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                    return PRISM_ERR_NOMEM;
                }
                floor = end;
                i = (i + 1u > end) ? (i + 1u) : end;
                continue;
            }
            ++i;
            continue;
        }

        uint32_t end = rust_item_end(src, lines, i, false, uc);
        if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
        floor = end;
        if (!make_prefixed_eid(dname, start, eid_buf)) return PRISM_ERR_NOMEM;
        Buf<uint8_t> decl_eid;
        if (!str_append_bytes(decl_eid, eid_buf.data, eid_buf.len)) return PRISM_ERR_NOMEM;

        if (span_eq_cstr(kw, "trait")) {
            size_t open_idx = i;
            size_t lim = (i + 64u < static_cast<size_t>(end)) ? (i + 64u) : static_cast<size_t>(end);
            for (size_t oi = i; oi < lim; ++oi) {
                open_idx = oi;
                if (find_byte(split_before_slash2(line_at(src, lines, oi)), '{', 0u) != static_cast<size_t>(-1)) {
                    break;
                }
            }
            struct TraitMeth { size_t m_first; size_t m_decl; uint32_t m_end; ByteSpan name; };
            Buf<TraitMeth> tm;
            size_t m_floor = open_idx + 1u;
            size_t k = open_idx + 1u;
            while (k + 1u < static_cast<size_t>(end)) {
                bool ma = false;
                ByteSpan mn{nullptr, 0};
                if (!rust_match_fn(line_at(src, lines, k), &ma, &mn)) { ++k; continue; }
                uint32_t m_end = rust_item_end(src, lines, k, false, uc);
                if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                if (end > 0u && m_end > end - 1u) m_end = end - 1u;
                size_t m_first = rust_attr_start_of(src, lines, k, m_floor);
                if (!tm.push(TraitMeth{m_first, k, m_end, mn})) return PRISM_ERR_NOMEM;
                if (m_end > m_floor) m_floor = m_end;
                k = (k + 1u > m_end) ? (k + 1u) : m_end;
            }
            int8_t t_band = (explicit_band >= 0) ? explicit_band : static_cast<int8_t>(PRISM_BAND_TYPES);
            if (!rust_sig_of(src, lines, raw_ln, attr_start, i, sig_buf)) return PRISM_ERR_NOMEM;
            if (tm.len == 0u) {
                if (!b.push_raw(ByteSpan{decl_eid.data, decl_eid.len}, prism::ds::cspan("class"),
                                start, end, ByteSpan{sig_buf.data, sig_buf.len}, t_band, 0u)) {
                    return PRISM_ERR_NOMEM;
                }
            } else {
                uint32_t head_end = static_cast<uint32_t>(tm.data[0].m_first);
                while (head_end > open_idx + 1u && trim_py_space(line_at(src, lines, head_end - 1u)).len == 0u) --head_end;
                if (!b.push_raw(ByteSpan{decl_eid.data, decl_eid.len}, prism::ds::cspan("class"),
                                start, head_end, ByteSpan{sig_buf.data, sig_buf.len}, t_band, end)) {
                    return PRISM_ERR_NOMEM;
                }
                for (size_t mi = 0u; mi < tm.len; ++mi) {
                    const TraitMeth& m = tm.data[mi];
                    base_buf.clear();
                    if (!str_append_bytes(base_buf, decl_eid.data, decl_eid.len) || !base_buf.push('.') ||
                        !str_append_span(base_buf, m.name)) return PRISM_ERR_NOMEM;
                    if (!b.make_unique_eid(ByteSpan{base_buf.data, base_buf.len}, static_cast<uint32_t>(m.m_first + 1u), eid_buf)) {
                        return PRISM_ERR_NOMEM;
                    }
                    if (!rust_sig_of(src, lines, line_at(src, lines, m.m_decl), m.m_first, m.m_decl, sig_buf)) return PRISM_ERR_NOMEM;
                    if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("method"),
                                    static_cast<uint32_t>(m.m_first + 1u), m.m_end,
                                    ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                        return PRISM_ERR_NOMEM;
                    }
                }
            }
            i = (i + 1u > end) ? (i + 1u) : end;
            continue;
        }

        ByteSpan code_raw = rtrim_py_space(split_before_slash2(raw_ln));
        if (span_eq_cstr(kw, "mod") && !(code_raw.len > 0u && code_raw.ptr[code_raw.len - 1u] == ';')) {
            size_t child_indent = 0u;
            for (size_t k = i + 1u; k + 1u < static_cast<size_t>(end); ++k) {
                ByteSpan lk = line_at(src, lines, k);
                if (trim_py_space(lk).len > 0u) {
                    size_t kb = 0u, kc = 0u;
                    leading_space_info(lk, &kb, &kc);
                    child_indent = kc;
                    break;
                }
            }
            size_t pos = b.evs.len;
            if (child_indent > indent_cps) {
                sub_pfx.clear();
                if (!str_append_bytes(sub_pfx, decl_eid.data + path.len + 2u, decl_eid.len - (path.len + 2u)) ||
                    !sub_pfx.push('.')) {
                    return PRISM_ERR_NOMEM;
                }
                PrismStatus st = rust_scan_scope(
                    path, src, lines, explicit_band, i + 1u,
                    end > 0u ? static_cast<size_t>(end - 1u) : 0u,
                    ByteSpan{sub_pfx.data, sub_pfx.len}, child_indent, nest_depth + 1u, uc, b
                );
                if (st != PRISM_OK) return st;
            }
            if (!rust_sig_of(src, lines, raw_ln, attr_start, i, sig_buf)) return PRISM_ERR_NOMEM;
            if (b.evs.len > pos) {
                uint32_t head_end = b.evs.data[pos].start_line - 1u;
                while (head_end > i + 1u && trim_py_space(line_at(src, lines, head_end - 1u)).len == 0u) --head_end;
                PolyRawEvent mod_ev{};
                if (!b.make_raw(ByteSpan{decl_eid.data, decl_eid.len}, prism::ds::cspan("class"),
                                start, head_end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, end, &mod_ev)) {
                    return PRISM_ERR_NOMEM;
                }
                if (!b.insert_at(pos, mod_ev)) return PRISM_ERR_NOMEM;
            } else {
                if (!b.push_raw(ByteSpan{decl_eid.data, decl_eid.len}, prism::ds::cspan("class"),
                                start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                    return PRISM_ERR_NOMEM;
                }
            }
            i = (i + 1u > end) ? (i + 1u) : end;
            continue;
        }

        const bool is_type_kind = span_eq_cstr(kw, "struct") || span_eq_cstr(kw, "enum") || span_eq_cstr(kw, "trait");
        int8_t ev_band = (explicit_band >= 0) ? explicit_band : (is_type_kind ? static_cast<int8_t>(PRISM_BAND_TYPES) : static_cast<int8_t>(-1));
        if (!rust_sig_of(src, lines, raw_ln, attr_start, i, sig_buf)) return PRISM_ERR_NOMEM;
        if (!b.push_raw(ByteSpan{decl_eid.data, decl_eid.len},
                        prism::ds::cspan(is_type_kind ? "class" : "const"),
                        start, end, ByteSpan{sig_buf.data, sig_buf.len}, ev_band, 0u)) {
            return PRISM_ERR_NOMEM;
        }
        i = (i + 1u > end) ? (i + 1u) : end;
    }
    return PRISM_OK;
}

inline PrismStatus extract_rust_poly(
    ByteSpan path,
    ByteSpan src,
    const Buf<LineSpan>& lines,
    int8_t explicit_band,
    UniCheck& uc,
    PolyBuilder& b
) noexcept {
    if (lines.len == 0u) return PRISM_OK;
    PrismStatus st = rust_scan_scope(path, src, lines, explicit_band, 0u, lines.len, ByteSpan{nullptr, 0}, 0u, 0u, uc, b);
    if (st != PRISM_OK) return st;

    size_t cov_lines = 0u;
    for (size_t k = 0u; k < b.evs.len; ++k) {
        if (b.evs.data[k].end_line >= b.evs.data[k].start_line) {
            cov_lines += static_cast<size_t>(b.evs.data[k].end_line - b.evs.data[k].start_line) + 1u;
        }
    }
    if (lines.len >= 20u && static_cast<double>(cov_lines) < static_cast<double>(lines.len) * 0.35) {
        Buf<uint8_t> covered;
        if (!covered.resize_zero(lines.len)) return PRISM_ERR_NOMEM;
        for (size_t k = 0u; k < b.evs.len; ++k) {
            size_t s0 = b.evs.data[k].start_line > 0u ? (b.evs.data[k].start_line - 1u) : 0u;
            size_t e0 = b.evs.data[k].end_line < lines.len ? b.evs.data[k].end_line : lines.len;
            for (size_t l = s0; l < e0; ++l) covered.data[l] = 1u;
        }
        size_t g_start = 0u;
        while (g_start < lines.len) {
            if (covered.data[g_start]) { ++g_start; continue; }
            size_t g_end = g_start;
            while (g_end < lines.len && !covered.data[g_end]) ++g_end;
            if (g_end - g_start >= 10u) {
                size_t min_ind = static_cast<size_t>(-1);
                for (size_t k = g_start; k < g_end; ++k) {
                    ByteSpan lk = line_at(src, lines, k);
                    if (trim_py_space(lk).len == 0u) continue;
                    size_t kb = 0u, kc = 0u;
                    leading_space_info(lk, &kb, &kc);
                    bool ma = false;
                    ByteSpan mn{nullptr, 0};
                    if (kc > 0u && rust_match_fn(lk, &ma, &mn)) {
                        if (kc < min_ind) min_ind = kc;
                    }
                }
                if (min_ind != static_cast<size_t>(-1)) {
                    st = rust_scan_scope(path, src, lines, explicit_band, g_start, g_end, ByteSpan{nullptr, 0}, min_ind, 0u, uc, b);
                    if (st != PRISM_OK) return st;
                }
            }
            g_start = g_end;
        }
        if (!stable_sort_events_by_start(b.evs)) return PRISM_ERR_NOMEM;
    }

    if (b.evs.len == 0u) {
        Buf<uint8_t> sig_buf, eid_buf;
        size_t first_code = lines.len;
        for (size_t idx = 0u; idx < lines.len; ++idx) {
            ByteSpan ln = line_at(src, lines, idx);
            if (trim_py_space(ln).len == 0u) continue;
            ByteSpan ls = ltrim_py_space(ln);
            if (!ls.starts_with("//", 2u) && !ls.starts_with("/*", 2u) && !ls.starts_with("*", 1u)) {
                first_code = idx;
                break;
            }
        }
        if (first_code < lines.len) {
            size_t end_line = lines.len;
            while (end_line > first_code + 1u && trim_py_space(line_at(src, lines, end_line - 1u)).len == 0u) --end_line;
            if (!clip_sig(trim_py_space(line_at(src, lines, first_code)), sig_buf)) return PRISM_ERR_NOMEM;
            if (!str_append_span(eid_buf, path) || !str_append_cstr(eid_buf, "::__include_expr__")) return PRISM_ERR_NOMEM;
            if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("block"),
                            1u, static_cast<uint32_t>(end_line), ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                return PRISM_ERR_NOMEM;
            }
        } else {
            size_t first_any = lines.len;
            for (size_t idx = 0u; idx < lines.len; ++idx) {
                if (trim_py_space(line_at(src, lines, idx)).len > 0u) { first_any = idx; break; }
            }
            if (first_any < lines.len) {
                size_t end_line = lines.len;
                while (end_line > first_any + 1u && trim_py_space(line_at(src, lines, end_line - 1u)).len == 0u) --end_line;
                if (!clip_sig(trim_py_space(line_at(src, lines, first_any)), sig_buf)) return PRISM_ERR_NOMEM;
                if (!str_append_span(eid_buf, path) || !str_append_cstr(eid_buf, "::__module_doc__")) return PRISM_ERR_NOMEM;
                if (!b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan("doc"),
                                1u, static_cast<uint32_t>(end_line), ByteSpan{sig_buf.data, sig_buf.len}, explicit_band, 0u)) {
                    return PRISM_ERR_NOMEM;
                }
            }
        }
    }
    return PRISM_OK;
}

// ================================================================
// 6. TypeScript / JavaScript extractor (extract_ts_skeleton)
// ================================================================

inline bool ts_is_regex_preceder(ByteSpan tok) noexcept {
    if (tok.len == 0u) return true;
    if (tok.len == 1u) {
        switch (tok.ptr[0]) {
            case '(': case '[': case '{': case ',': case ';': case ':':
            case '=': case '!': case '?': case '&': case '|': case '^':
            case '~': case '+': case '-': case '*': case '%': case '>':
                return true;
            default: return false;
        }
    }
    if (tok.len == 2u) {
        return span_eq_cstr(tok, "=>") || span_eq_cstr(tok, "in") ||
               span_eq_cstr(tok, "of") || span_eq_cstr(tok, "do");
    }
    return span_eq_cstr(tok, "return") || span_eq_cstr(tok, "case") || span_eq_cstr(tok, "throw") ||
           span_eq_cstr(tok, "typeof") || span_eq_cstr(tok, "void") || span_eq_cstr(tok, "delete") ||
           span_eq_cstr(tok, "await") || span_eq_cstr(tok, "yield") || span_eq_cstr(tok, "else");
}

inline bool ts_is_return_type_brace_preceder(ByteSpan tok) noexcept {
    if (tok.len == 1u) {
        switch (tok.ptr[0]) {
            case ':': case '|': case '&': case '<': case ',': case '(': case '[': case '?':
                return true;
            default: return false;
        }
    }
    return span_eq_cstr(tok, "=>") || span_eq_cstr(tok, "extends");
}

inline bool ts_is_cont_tail(ByteSpan tok) noexcept {
    if (tok.len == 1u) {
        switch (tok.ptr[0]) {
            case '=': case '+': case '-': case '*': case '/': case '?': case ':':
            case '|': case '&': case ',': case '.': case '(': case '{': case '[': case '<':
                return true;
            default: return false;
        }
    }
    return span_eq_cstr(tok, "=>");
}

inline bool ts_is_cont_lead_tok(ByteSpan tok) noexcept {
    if (tok.len == 1u) {
        switch (tok.ptr[0]) {
            case '.': case '?': case ':': case '|': case '&':
            case ')': case '}': case ']': case '>':
                return true;
            default: return false;
        }
    }
    return span_eq_cstr(tok, "=>");
}

inline bool ts_is_punct_char(uint8_t c) noexcept {
    switch (c) {
        case '{': case '}': case '(': case ')': case '[': case ']': case ';':
        case ':': case '=': case '<': case '>': case ',': case '|': case '&':
        case '?': case '.': case '+': case '-': case '*': case '%': case '!':
        case '^': case '~':
            return true;
        default:
            return false;
    }
}

struct TsScanner {
    ByteSpan src{nullptr, 0};
    const Buf<LineSpan>* lines = nullptr;
    size_t li = 0u;
    size_t pos = 0u;
    bool in_block_comment = false;
    bool in_template = false;
    Buf<int32_t> tpl_brace_stack;
    int32_t tpl_inner_depth = 0;
    ByteSpan prev_tok{nullptr, 0};
    uint8_t prev_ch_buf[4]{};
    UniCheck* uc = nullptr;

    TsScanner() noexcept = default;
    ~TsScanner() noexcept = default;
    TsScanner(const TsScanner&) = delete;
    TsScanner& operator=(const TsScanner&) = delete;
    TsScanner(TsScanner&&) noexcept = default;
    TsScanner& operator=(TsScanner&&) noexcept = default;

    void init(ByteSpan s, const Buf<LineSpan>& ls, size_t start_idx, UniCheck* u) noexcept {
        src = s;
        lines = &ls;
        li = start_idx;
        pos = 0u;
        in_block_comment = false;
        in_template = false;
        tpl_brace_stack.clear();
        tpl_inner_depth = 0;
        prev_tok = ByteSpan{nullptr, 0};
        uc = u;
    }

    // Returns 1=token emitted, 0=EOF, -1=OOM, -2=UNSUPPORTED
    int next(size_t* out_li, ByteSpan* out_tok) noexcept {
        while (li < lines->len) {
            ByteSpan ln = line_at(src, *lines, li);
            const size_t n = ln.len;
            while (pos < n) {
                if (in_block_comment) {
                    size_t end_c = find_bytes(ln, "*/", 2u, pos);
                    if (end_c == static_cast<size_t>(-1)) { pos = n; break; }
                    in_block_comment = false;
                    pos = end_c + 2u;
                    continue;
                }
                if (in_template) {
                    const uint8_t ch = ln.ptr[pos];
                    if (ch == '\\' && pos + 1u < n) {
                        ++pos;
                        prism::ds::utf8_next(ln.ptr, n, pos);
                        continue;
                    }
                    if (ch == '`') {
                        in_template = false;
                        prev_tok = prism::ds::cspan("`");
                        ++pos;
                        if (tpl_brace_stack.len == 0u) {
                            *out_li = li;
                            *out_tok = prism::ds::cspan("`");
                            return 1;
                        }
                        continue;
                    }
                    if (ch == '$' && pos + 1u < n && ln.ptr[pos + 1u] == '{') {
                        if (!tpl_brace_stack.push(tpl_inner_depth)) return -1;
                        ++tpl_inner_depth;
                        in_template = false;
                        prev_tok = prism::ds::cspan("${");
                        pos += 2u;
                        continue;
                    }
                    ++pos;
                    continue;
                }

                const uint8_t ch = ln.ptr[pos];
                if (ch == ' ' || ch == '\t' || ch == '\r') { ++pos; continue; }
                if (ch == '/' && pos + 1u < n && ln.ptr[pos + 1u] == '/') { pos = n; break; }
                if (ch == '/' && pos + 1u < n && ln.ptr[pos + 1u] == '*') {
                    size_t end_c = find_bytes(ln, "*/", 2u, pos + 2u);
                    if (end_c == static_cast<size_t>(-1)) { in_block_comment = true; pos = n; break; }
                    pos = end_c + 2u;
                    continue;
                }
                if (ch == '`') {
                    in_template = true;
                    ++pos;
                    if (tpl_brace_stack.len == 0u) {
                        *out_li = li;
                        *out_tok = prism::ds::cspan("`");
                        return 1;
                    }
                    continue;
                }
                if (ch == '"') {
                    ++pos;
                    while (pos < n) {
                        if (ln.ptr[pos] == '\\' && pos + 1u < n) {
                            ++pos;
                            prism::ds::utf8_next(ln.ptr, n, pos);
                            continue;
                        }
                        if (ln.ptr[pos] == '"') { ++pos; break; }
                        ++pos;
                    }
                    prev_tok = prism::ds::cspan("\"");
                    if (tpl_brace_stack.len == 0u) {
                        *out_li = li;
                        *out_tok = prism::ds::cspan("STR");
                        return 1;
                    }
                    continue;
                }
                if (ch == '\'') {
                    bool prev_alnum = false;
                    if (pos > 0u) {
                        prev_alnum = uc->is_alnum(prev_utf8_cp(ln.ptr, pos));
                        if (uc->unsupported) return -2;
                    }
                    if (!prev_alnum) {
                        ++pos;
                        while (pos < n) {
                            if (ln.ptr[pos] == '\\' && pos + 1u < n) {
                                ++pos;
                                prism::ds::utf8_next(ln.ptr, n, pos);
                                continue;
                            }
                            if (ln.ptr[pos] == '\'') { ++pos; break; }
                            ++pos;
                        }
                        prev_tok = prism::ds::cspan("'");
                        if (tpl_brace_stack.len == 0u) {
                            *out_li = li;
                            *out_tok = prism::ds::cspan("STR");
                            return 1;
                        }
                        continue;
                    }
                }
                if (ch == '/' && ts_is_regex_preceder(prev_tok)) {
                    size_t scan = pos + 1u;
                    bool in_cc = false;
                    size_t found_end = static_cast<size_t>(-1);
                    while (scan < n) {
                        uint8_t rc = ln.ptr[scan];
                        if (rc == '\\' && scan + 1u < n) {
                            ++scan;
                            prism::ds::utf8_next(ln.ptr, n, scan);
                            continue;
                        }
                        if (rc == '[' && !in_cc) in_cc = true;
                        else if (rc == ']' && in_cc) in_cc = false;
                        else if (rc == '/' && !in_cc) { found_end = scan; break; }
                        ++scan;
                    }
                    if (found_end != static_cast<size_t>(-1)) {
                        pos = found_end + 1u;
                        while (pos < n) {
                            if (ln.ptr[pos] < 0x80u) {
                                if (!prism::ds::is_ascii_alpha(ln.ptr[pos])) break;
                                ++pos;
                            } else {
                                size_t nxt = pos;
                                bool a = uc->is_alpha(prism::ds::utf8_next(ln.ptr, n, nxt));
                                if (uc->unsupported) return -2;
                                if (!a) break;
                                pos = nxt;
                            }
                        }
                        prev_tok = prism::ds::cspan("/");
                        if (tpl_brace_stack.len == 0u) {
                            *out_li = li;
                            *out_tok = prism::ds::cspan("REGEX");
                            return 1;
                        }
                        continue;
                    }
                }
                if (tpl_brace_stack.len > 0u) {
                    if (ch == '{') {
                        ++tpl_inner_depth;
                        prev_tok = prism::ds::cspan("{");
                        ++pos;
                        continue;
                    }
                    if (ch == '}') {
                        --tpl_inner_depth;
                        if (tpl_inner_depth == tpl_brace_stack.data[tpl_brace_stack.len - 1u]) {
                            --tpl_brace_stack.len;
                            in_template = true;
                        }
                        prev_tok = prism::ds::cspan("}");
                        ++pos;
                        continue;
                    }
                }
                if (ch == '=' && pos + 1u < n && ln.ptr[pos + 1u] == '>') {
                    prev_tok = prism::ds::cspan("=>");
                    pos += 2u;
                    *out_li = li;
                    *out_tok = prev_tok;
                    return 1;
                }

                // Identifiers / keywords
                size_t cp_end = pos;
                uint32_t cp0 = (ch < 0x80u) ? (cp_end = pos + 1u, static_cast<uint32_t>(ch))
                                            : prism::ds::utf8_next(ln.ptr, n, cp_end);
                bool cp0_alpha = uc->is_alpha(cp0);
                if (uc->unsupported) return -2;
                if (cp0_alpha || cp0 == '_' || cp0 == '$') {
                    size_t eid = cp_end;
                    while (eid < n) {
                        if (ln.ptr[eid] < 0x80u) {
                            if (!is_ts_id_cont(ln.ptr[eid])) break;
                            ++eid;
                        } else {
                            size_t nxt = eid;
                            uint32_t cp = prism::ds::utf8_next(ln.ptr, n, nxt);
                            if (!uc->is_alnum(cp)) {
                                if (uc->unsupported) return -2;
                                break;
                            }
                            eid = nxt;
                        }
                    }
                    ByteSpan word{ln.ptr + pos, eid - pos};
                    prev_tok = word;
                    pos = eid;
                    *out_li = li;
                    *out_tok = word;
                    return 1;
                }
                bool cp0_digit = uc->is_isdigit(cp0);
                if (uc->unsupported) return -2;
                if (cp0_digit) {
                    size_t enum_end = cp_end;
                    while (enum_end < n) {
                        if (ln.ptr[enum_end] < 0x80u) {
                            uint8_t c2 = ln.ptr[enum_end];
                            if (!(prism::ds::is_ascii_alnum(c2) || c2 == '_' || c2 == '.')) break;
                            ++enum_end;
                        } else {
                            size_t nxt = enum_end;
                            uint32_t cp = prism::ds::utf8_next(ln.ptr, n, nxt);
                            if (!uc->is_alnum(cp)) {
                                if (uc->unsupported) return -2;
                                break;
                            }
                            enum_end = nxt;
                        }
                    }
                    prev_tok = prism::ds::cspan("NUM");
                    pos = enum_end;
                    if (tpl_brace_stack.len == 0u) {
                        *out_li = li;
                        *out_tok = prism::ds::cspan("NUM");
                        return 1;
                    }
                    continue;
                }
                if (cp0 < 0x80u && ts_is_punct_char(ch)) {
                    ByteSpan ptok{ln.ptr + pos, 1u};
                    prev_tok = ptok;
                    ++pos;
                    *out_li = li;
                    *out_tok = ptok;
                    return 1;
                }
                pos = cp_end;
            }
            ++li;
            pos = 0u;
        }
        return 0;
    }
};

inline int ts_match_balanced(TsScanner& sc, uint8_t open_ch, uint8_t close_ch, size_t nlines, uint32_t* out_line) noexcept {
    int32_t depth = 1;
    size_t li = 0u;
    ByteSpan tok{nullptr, 0};
    for (;;) {
        int r = sc.next(&li, &tok);
        if (r < 0) return r;
        if (r == 0) break;
        if (tok.len == 1u && tok.ptr[0] == open_ch) {
            ++depth;
        } else if (tok.len == 1u && tok.ptr[0] == close_ch) {
            --depth;
            if (depth <= 0) {
                *out_line = static_cast<uint32_t>(li + 1u);
                return 0;
            }
        }
    }
    *out_line = static_cast<uint32_t>(nlines);
    return 0;
}

inline int ts_decorator_end(ByteSpan src, const Buf<LineSpan>& lines, size_t start_idx, UniCheck& uc, uint32_t* out_end) noexcept {
    TsScanner sc;
    sc.init(src, lines, start_idx, &uc);
    int32_t depth = 0;
    bool seen_open = false;
    size_t li = 0u;
    ByteSpan tok{nullptr, 0};
    for (;;) {
        int r = sc.next(&li, &tok);
        if (r < 0) return r;
        if (r == 0) break;
        if (!seen_open && li > start_idx) {
            *out_end = static_cast<uint32_t>(start_idx + 1u);
            return 0;
        }
        if (tok.len == 1u && tok.ptr[0] == '(') {
            seen_open = true;
            ++depth;
        } else if (tok.len == 1u && tok.ptr[0] == ')' && seen_open) {
            --depth;
            if (depth <= 0) {
                *out_end = static_cast<uint32_t>(li + 1u);
                return 0;
            }
        }
    }
    *out_end = static_cast<uint32_t>(start_idx + 1u);
    return 0;
}

inline int ts_find_decl_end(
    ByteSpan src,
    const Buf<LineSpan>& lines,
    size_t start_idx,
    ByteSpan kw,
    UniCheck& uc,
    uint32_t* out_end
) noexcept {
    TsScanner sc;
    sc.init(src, lines, start_idx, &uc);
    size_t li = 0u;
    ByteSpan tok{nullptr, 0};

    if (span_eq_cstr(kw, "function")) {
        int32_t angle_d = 0;
        bool found_paren = false;
        for (;;) {
            int r = sc.next(&li, &tok);
            if (r < 0) return r;
            if (r == 0) break;
            if (tok.len == 1u && tok.ptr[0] == '<') {
                ++angle_d;
            } else if (tok.len == 1u && tok.ptr[0] == '>' && angle_d > 0) {
                --angle_d;
            } else if (tok.len == 1u && tok.ptr[0] == '(' && angle_d == 0) {
                found_paren = true;
                uint32_t dummy = 0u;
                int br = ts_match_balanced(sc, '(', ')', lines.len, &dummy);
                if (br < 0) return br;
                break;
            } else if (tok.len == 1u && tok.ptr[0] == ';' && angle_d == 0) {
                *out_end = static_cast<uint32_t>(li + 1u);
                return 0;
            }
        }
        if (!found_paren) {
            *out_end = static_cast<uint32_t>(start_idx + 1u);
            return 0;
        }
        bool in_ret = false;
        ByteSpan prev_sig = prism::ds::cspan(")");
        int32_t paren_d = 0, bracket_d = 0, ang_d = 0;
        for (;;) {
            int r = sc.next(&li, &tok);
            if (r < 0) return r;
            if (r == 0) break;
            if (tok.len == 1u && tok.ptr[0] == '(') ++paren_d;
            else if (tok.len == 1u && tok.ptr[0] == ')' && paren_d > 0) --paren_d;
            else if (tok.len == 1u && tok.ptr[0] == '[') ++bracket_d;
            else if (tok.len == 1u && tok.ptr[0] == ']' && bracket_d > 0) --bracket_d;
            else if (tok.len == 1u && tok.ptr[0] == '<') ++ang_d;
            else if (tok.len == 1u && tok.ptr[0] == '>' && ang_d > 0) --ang_d;
            else if (paren_d == 0 && bracket_d == 0 && ang_d == 0) {
                if (tok.len == 1u && tok.ptr[0] == ';' && prev_sig.len > 0u) {
                    *out_end = static_cast<uint32_t>(li + 1u);
                    return 0;
                }
                if (tok.len == 1u && tok.ptr[0] == ':' && !in_ret) {
                    in_ret = true;
                } else if (tok.len == 1u && tok.ptr[0] == '{') {
                    if (in_ret && ts_is_return_type_brace_preceder(prev_sig)) {
                        uint32_t dummy = 0u;
                        int br = ts_match_balanced(sc, '{', '}', lines.len, &dummy);
                        if (br < 0) return br;
                        prev_sig = prism::ds::cspan("}");
                        continue;
                    }
                    return ts_match_balanced(sc, '{', '}', lines.len, out_end);
                }
            }
            prev_sig = tok;
        }
        *out_end = static_cast<uint32_t>(lines.len);
        return 0;
    }

    if (span_eq_cstr(kw, "class") || span_eq_cstr(kw, "namespace") ||
        span_eq_cstr(kw, "interface") || span_eq_cstr(kw, "enum")) {
        int32_t paren_d = 0, bracket_d = 0, ang_d = 0;
        for (;;) {
            int r = sc.next(&li, &tok);
            if (r < 0) return r;
            if (r == 0) break;
            if (tok.len == 1u && tok.ptr[0] == '(') ++paren_d;
            else if (tok.len == 1u && tok.ptr[0] == ')' && paren_d > 0) --paren_d;
            else if (tok.len == 1u && tok.ptr[0] == '[') ++bracket_d;
            else if (tok.len == 1u && tok.ptr[0] == ']' && bracket_d > 0) --bracket_d;
            else if (tok.len == 1u && tok.ptr[0] == '<') ++ang_d;
            else if (tok.len == 1u && tok.ptr[0] == '>' && ang_d > 0) --ang_d;
            else if (paren_d == 0 && bracket_d == 0 && ang_d == 0) {
                if (tok.len == 1u && tok.ptr[0] == ';') {
                    *out_end = static_cast<uint32_t>(li + 1u);
                    return 0;
                }
                if (tok.len == 1u && tok.ptr[0] == '{') {
                    return ts_match_balanced(sc, '{', '}', lines.len, out_end);
                }
            }
        }
        *out_end = static_cast<uint32_t>(lines.len);
        return 0;
    }

    bool seen_eq = span_eq_cstr(kw, "call");
    const bool is_let = span_eq_cstr(kw, "let");
    const bool is_type = span_eq_cstr(kw, "type");
    int32_t paren_d = 0, brace_d = 0, bracket_d = 0, ang_d = 0;
    bool in_tpl = false;
    bool saw_val = false;
    bool awaiting_cls = false;
    size_t last_li = start_idx;
    ByteSpan last_tok{nullptr, 0};
    bool closed_top = false;

    for (;;) {
        int r = sc.next(&li, &tok);
        if (r < 0) return r;
        if (r == 0) break;

        if (li > last_li &&
            ((seen_eq && saw_val) || (is_let && !seen_eq && !span_eq_cstr(tok, "="))) &&
            paren_d == 0 && brace_d == 0 && bracket_d == 0 && ang_d == 0 &&
            !in_tpl && !awaiting_cls && !ts_is_cont_tail(last_tok) &&
            !ts_is_cont_lead_tok(tok)) {
            ByteSpan cur_ln = line_at(src, lines, li);
            bool indented = (cur_ln.len > 0u && (cur_ln.ptr[0] == ' ' || cur_ln.ptr[0] == '\t'));
            if (closed_top || !indented) {
                *out_end = static_cast<uint32_t>(last_li + 1u);
                return 0;
            }
        }

        closed_top = false;
        if (tok.len == 1u && tok.ptr[0] == '`') {
            if (seen_eq) saw_val = true;
            in_tpl = !in_tpl;
            if (!in_tpl && paren_d == 0 && brace_d == 0 && bracket_d == 0 && ang_d == 0) closed_top = true;
            last_li = li;
            last_tok = tok;
            continue;
        }
        if (!seen_eq) {
            if (tok.len == 1u && tok.ptr[0] == '(') ++paren_d;
            else if (tok.len == 1u && tok.ptr[0] == ')' && paren_d > 0) --paren_d;
            else if (tok.len == 1u && tok.ptr[0] == '{') ++brace_d;
            else if (tok.len == 1u && tok.ptr[0] == '}' && brace_d > 0) --brace_d;
            else if (tok.len == 1u && tok.ptr[0] == '[') ++bracket_d;
            else if (tok.len == 1u && tok.ptr[0] == ']' && bracket_d > 0) --bracket_d;
            else if (tok.len == 1u && tok.ptr[0] == '<') ++ang_d;
            else if (tok.len == 1u && tok.ptr[0] == '>' && ang_d > 0) --ang_d;
            else if (paren_d == 0 && brace_d == 0 && bracket_d == 0 && ang_d == 0) {
                if (tok.len == 1u && tok.ptr[0] == '=') seen_eq = true;
                else if (tok.len == 1u && tok.ptr[0] == ';') {
                    *out_end = static_cast<uint32_t>(li + 1u);
                    return 0;
                }
            }
        } else {
            if (!saw_val && span_eq_cstr(tok, "class") && paren_d == 0 && brace_d == 0 && bracket_d == 0) {
                awaiting_cls = true;
            } else if (awaiting_cls && tok.len == 1u && tok.ptr[0] == '{' && paren_d == 0 && brace_d == 0 && bracket_d == 0) {
                awaiting_cls = false;
            }
            saw_val = true;
            if (tok.len == 1u && tok.ptr[0] == '(') ++paren_d;
            else if (tok.len == 1u && tok.ptr[0] == ')' && paren_d > 0) {
                --paren_d;
                if (paren_d == 0 && brace_d == 0 && bracket_d == 0 && ang_d == 0) closed_top = true;
            } else if (tok.len == 1u && tok.ptr[0] == '{') ++brace_d;
            else if (tok.len == 1u && tok.ptr[0] == '}' && brace_d > 0) {
                --brace_d;
                if (paren_d == 0 && brace_d == 0 && bracket_d == 0 && ang_d == 0) closed_top = true;
            } else if (tok.len == 1u && tok.ptr[0] == '[') ++bracket_d;
            else if (tok.len == 1u && tok.ptr[0] == ']' && bracket_d > 0) {
                --bracket_d;
                if (paren_d == 0 && brace_d == 0 && bracket_d == 0 && ang_d == 0) closed_top = true;
            } else if (is_type && tok.len == 1u && tok.ptr[0] == '<') ++ang_d;
            else if (is_type && tok.len == 1u && tok.ptr[0] == '>' && ang_d > 0) --ang_d;
            else if (tok.len == 1u && tok.ptr[0] == ';' && paren_d == 0 && brace_d == 0 && bracket_d == 0 && ang_d == 0) {
                *out_end = static_cast<uint32_t>(li + 1u);
                return 0;
            }
        }
        last_li = li;
        last_tok = tok;
    }
    *out_end = static_cast<uint32_t>(last_li + 1u);
    return 0;
}

inline bool ts_clean_comment_line_lines(
    ByteSpan src,
    const Buf<LineSpan>& lines,
    size_t lo,
    size_t hi,
    ByteSpan* out_doc
) noexcept {
    static constexpr const char* kPfxs[5] = {"/**", "/*", "*/", "//", "*"};
    static constexpr size_t kPLens[5] = {3u, 2u, 2u, 2u, 1u};
    for (size_t k = lo; k < hi; ++k) {
        ByteSpan s = trim_py_space(line_at(src, lines, k));
        for (int p = 0; p < 5; ++p) {
            if (s.starts_with(kPfxs[p], kPLens[p])) {
                s = trim_py_space(ByteSpan{s.ptr + kPLens[p], s.len - kPLens[p]});
            }
        }
        if (s.ends_with("*/", 2u)) {
            s = trim_py_space(ByteSpan{s.ptr, s.len - 2u});
        }
        if (s.len > 0u) {
            bool all_sep = true;
            for (size_t c = 0u; c < s.len; ++c) {
                uint8_t b = s.ptr[c];
                if (!(b == '-' || b == '=' || b == '*' || b == '/' || b == '_')) {
                    all_sep = false;
                    break;
                }
            }
            if (!all_sep) {
                *out_doc = s;
                return true;
            }
        }
    }
    *out_doc = ByteSpan{nullptr, 0};
    return false;
}

inline bool ts_match_import_rx(ByteSpan ln, UniCheck& uc) noexcept {
    // Matches r"^(?:import(?:\s+type\b|\s*[{*]|\s+[A-Za-z_$]|\s*[\"'])|goog\.(?:provide|require|module)\s*\()"
    if (ln.starts_with("import", 6u)) {
        size_t q = skip_py_ws(ln, 6u);
        if (q > 6u && ln.len - q >= 4u && prism::rt::mem_cmp(ln.ptr + q, "type", 4u) == 0) {
            if (q + 4u == ln.len) return true;
            size_t tmp = q + 4u;
            bool w = uc.is_word(prism::ds::utf8_next(ln.ptr, ln.len, tmp));
            if (uc.unsupported) return false;
            if (!w) return true;
        }
        if (q < ln.len && (ln.ptr[q] == '{' || ln.ptr[q] == '*' || ln.ptr[q] == '"' || ln.ptr[q] == '\'')) return true;
        if (q > 6u && q < ln.len && is_ts_id_start(ln.ptr[q])) return true;
        return false;
    }
    if (ln.starts_with("goog.", 5u)) {
        size_t p = 5u;
        ByteSpan tail{ln.ptr + 5u, ln.len - 5u};
        if (tail.starts_with("provide", 7u)) p += 7u;
        else if (tail.starts_with("require", 7u)) p += 7u;
        else if (tail.starts_with("module", 6u)) p += 6u;
        else return false;
        p = skip_py_ws(ln, p);
        return p < ln.len && ln.ptr[p] == '(';
    }
    return false;
}

inline bool ts_match_reexport_rx(ByteSpan ln) noexcept {
    // Matches r"^export\s+(?:type\s+)?(?:\*|\{)"
    if (!ln.starts_with("export", 6u)) return false;
    size_t p = skip_py_ws(ln, 6u);
    if (p == 6u) return false;
    if (ln.len - p >= 4u && prism::rt::mem_cmp(ln.ptr + p, "type", 4u) == 0) {
        size_t q = skip_py_ws(ln, p + 4u);
        if (q > p + 4u) p = q;
    }
    return p < ln.len && (ln.ptr[p] == '*' || ln.ptr[p] == '{');
}

inline bool ts_search_import_from(ByteSpan s, size_t start_pos, ByteSpan* out_mod, size_t* out_next) noexcept {
    // Matches r"""(?:from\s*|import\s*|goog\.(?:provide|require|module)\s*\(\s*)["']([^"']+)["']"""
    for (size_t i = start_pos; i < s.len; ++i) {
        size_t p = 0u;
        ByteSpan tail{s.ptr + i, s.len - i};
        if (tail.starts_with("from", 4u)) {
            p = skip_py_ws(s, i + 4u);
        } else if (tail.starts_with("import", 6u)) {
            p = skip_py_ws(s, i + 6u);
        } else if (tail.starts_with("goog.", 5u)) {
            size_t k = i + 5u;
            ByteSpan t2{s.ptr + k, s.len - k};
            if (t2.starts_with("provide", 7u)) k += 7u;
            else if (t2.starts_with("require", 7u)) k += 7u;
            else if (t2.starts_with("module", 6u)) k += 6u;
            else continue;
            k = skip_py_ws(s, k);
            if (k >= s.len || s.ptr[k] != '(') continue;
            p = skip_py_ws(s, k + 1u);
        } else {
            continue;
        }
        if (p < s.len && (s.ptr[p] == '"' || s.ptr[p] == '\'')) {
            size_t q = p + 1u;
            while (q < s.len && s.ptr[q] != '"' && s.ptr[q] != '\'') ++q;
            if (q < s.len && q > p + 1u) {
                *out_mod = ByteSpan{s.ptr + p + 1u, q - (p + 1u)};
                *out_next = q + 1u;
                return true;
            }
        }
    }
    return false;
}

inline uint32_t ts_import_end(ByteSpan src, const Buf<LineSpan>& lines, size_t start_idx) noexcept {
    int32_t brace_d = 0;
    for (size_t li = start_idx; li < lines.len; ++li) {
        ByteSpan code = split_before_slash2(line_at(src, lines, li));
        for (size_t c = 0u; c < code.len; ++c) {
            if (code.ptr[c] == '{') ++brace_d;
            else if (code.ptr[c] == '}' && brace_d > 0) --brace_d;
        }
        ByteSpan stripped = rtrim_py_space(code);
        ByteSpan dummy_m{nullptr, 0};
        size_t dummy_n = 0u;
        if (brace_d == 0 && ((stripped.len > 0u && stripped.ptr[stripped.len - 1u] == ';') ||
                             ts_search_import_from(stripped, 0u, &dummy_m, &dummy_n))) {
            return static_cast<uint32_t>(li + 1u);
        }
    }
    return static_cast<uint32_t>(start_idx + 1u);
}

inline bool ts_match_decl_rx(ByteSpan s, bool* out_async, ByteSpan* out_kw, ByteSpan* out_name) noexcept {
    // Matches _TS_DECL_RX
    size_t p = 0u;
    if (s.starts_with("export", 6u) && skip_py_ws(s, 6u) > 6u) {
        p = skip_py_ws(s, 6u);
        if (s.len - p >= 7u && prism::rt::mem_cmp(s.ptr + p, "default", 7u) == 0) {
            size_t q2 = skip_py_ws(s, p + 7u);
            if (q2 > p + 7u) p = q2;
        } else if (p < s.len && s.ptr[p] == '=') {
            p = skip_py_ws(s, p + 1u);
        }
    } else {
        size_t ep = 0u;
        if (s.starts_with("module.exports", 14u)) ep = 14u;
        else if (s.starts_with("exports", 7u)) ep = 7u;
        if (ep > 0u) {
            size_t q = skip_py_ws(s, ep);
            if (q < s.len && s.ptr[q] == '=') {
                p = skip_py_ws(s, q + 1u);
            }
        }
    }
    if (s.len - p >= 7u && prism::rt::mem_cmp(s.ptr + p, "declare", 7u) == 0) {
        size_t q = skip_py_ws(s, p + 7u);
        if (q > p + 7u) p = q;
    }
    bool is_async = false;
    if (s.len - p >= 5u && prism::rt::mem_cmp(s.ptr + p, "async", 5u) == 0) {
        size_t q = skip_py_ws(s, p + 5u);
        if (q > p + 5u) { is_async = true; p = q; }
    }
    if (s.len - p >= 8u && prism::rt::mem_cmp(s.ptr + p, "abstract", 8u) == 0) {
        size_t q = skip_py_ws(s, p + 8u);
        if (q > p + 8u) p = q;
    }

    // (function|class|namespace|interface|type|const\s+enum|enum|const|let|var)
    ByteSpan kw{nullptr, 0};
    size_t kw_end = p;
    ByteSpan tail{s.ptr + p, s.len - p};
    if (tail.starts_with("const", 5u)) {
        size_t q = skip_py_ws(s, p + 5u);
        if (q > p + 5u && s.len - q >= 4u && prism::rt::mem_cmp(s.ptr + q, "enum", 4u) == 0) {
            // Check if followed by (?:\s*\*\s*|\s+) + ident; if so kw="enum", else kw="const" (e.g. `const enumVal`)
            size_t q2 = skip_py_ws(s, q + 4u);
            size_t aft = q2;
            bool sep_ok = (q2 > q + 4u);
            if (q2 < s.len && s.ptr[q2] == '*') { aft = skip_py_ws(s, q2 + 1u); sep_ok = true; }
            if (sep_ok && aft < s.len && is_ts_id_start(s.ptr[aft])) {
                kw = prism::ds::cspan("enum");
                kw_end = q + 4u;
            } else {
                kw = prism::ds::cspan("const");
                kw_end = p + 5u;
            }
        } else {
            kw = prism::ds::cspan("const");
            kw_end = p + 5u;
        }
    } else {
        static constexpr const char* kKws[] = {
            "interface", "namespace", "function", "class", "enum", "type", "let", "var"
        };
        for (const char* k : kKws) {
            size_t kl = prism::rt::c_strlen(k);
            if (tail.starts_with(k, kl)) {
                kw = ByteSpan{s.ptr + p, kl};
                kw_end = p + kl;
                break;
            }
        }
    }
    if (kw.len == 0u) return false;
    size_t after_kw = skip_py_ws(s, kw_end);
    if (after_kw < s.len && s.ptr[after_kw] == '*') {
        after_kw = skip_py_ws(s, after_kw + 1u);
    } else if (after_kw == kw_end) {
        return false;
    }
    if (after_kw >= s.len || !is_ts_id_start(s.ptr[after_kw])) return false;
    size_t j = after_kw + 1u;
    while (j < s.len && is_ts_id_cont(s.ptr[j])) ++j;
    *out_async = is_async;
    *out_kw = kw;
    *out_name = ByteSpan{s.ptr + after_kw, j - after_kw};
    return true;
}

inline bool ts_match_ambient_rx(ByteSpan s, ByteSpan* out_name) noexcept {
    // Matches r"^declare\s+(?:(global)|module\s+[\"']([^\"']+)[\"']|module\s+([A-Za-z_$][A-Za-z0-9_$.]*))\s*\{"
    if (!s.starts_with("declare", 7u)) return false;
    size_t p = skip_py_ws(s, 7u);
    if (p == 7u) return false;
    ByteSpan tail{s.ptr + p, s.len - p};
    ByteSpan raw{nullptr, 0};
    if (tail.starts_with("global", 6u)) {
        raw = ByteSpan{s.ptr + p, 6u};
        p = skip_py_ws(s, p + 6u);
    } else if (tail.starts_with("module", 6u)) {
        size_t q = skip_py_ws(s, p + 6u);
        if (q == p + 6u || q >= s.len) return false;
        if (s.ptr[q] == '"' || s.ptr[q] == '\'') {
            size_t cl = q + 1u;
            while (cl < s.len && s.ptr[cl] != '"' && s.ptr[cl] != '\'') ++cl;
            if (cl >= s.len || cl == q + 1u) return false;
            raw = ByteSpan{s.ptr + q + 1u, cl - (q + 1u)};
            p = skip_py_ws(s, cl + 1u);
        } else if (is_ts_id_start(s.ptr[q])) {
            size_t j = q + 1u;
            while (j < s.len && (is_ts_id_cont(s.ptr[j]) || s.ptr[j] == '.')) ++j;
            raw = ByteSpan{s.ptr + q, j - q};
            p = skip_py_ws(s, j);
        } else {
            return false;
        }
    } else {
        return false;
    }
    if (p < s.len && s.ptr[p] == '{') {
        *out_name = raw;
        return true;
    }
    return false;
}

inline bool ts_match_anon_default(ByteSpan s) noexcept {
    // Matches r"^export\s+default\s*(?:[\{\[\(]|new\b|[A-Za-z_$])"
    if (!s.starts_with("export", 6u)) return false;
    size_t p = skip_py_ws(s, 6u);
    if (p == 6u || s.len - p < 7u || prism::rt::mem_cmp(s.ptr + p, "default", 7u) != 0) return false;
    p = skip_py_ws(s, p + 7u);
    if (p >= s.len) return false;
    uint8_t c = s.ptr[p];
    return c == '{' || c == '[' || c == '(' || is_ts_id_start(c);
}

inline bool ts_match_suite_rx(ByteSpan s, ByteSpan* out_head) noexcept {
    static constexpr const char* kSuites[] = {
        "beforeEach", "afterEach", "beforeAll", "afterAll", "defineStep",
        "BeforeAll", "AfterAll", "BeforeStep", "AfterStep",
        "describe", "context", "Before", "After", "suite", "Given",
        "When", "Then", "test", "And", "But", "it"
    };
    size_t klen = 0u;
    for (const char* k : kSuites) {
        size_t l = prism::rt::c_strlen(k);
        if (s.starts_with(k, l)) { klen = l; break; }
    }
    if (klen == 0u) return false;
    size_t p = klen;
    static constexpr const char* kMods[] = {"concurrent", "skipIf", "runIf", "only", "skip", "each", "todo"};
    while (p < s.len && s.ptr[p] == '.') {
        bool matched = false;
        for (const char* m : kMods) {
            size_t ml = prism::rt::c_strlen(m);
            if (s.len - (p + 1u) >= ml && prism::rt::mem_cmp(s.ptr + p + 1u, m, ml) == 0) {
                p += 1u + ml;
                matched = true;
                break;
            }
        }
        if (!matched) return false;
    }
    p = skip_py_ws(s, p);
    if (p < s.len && s.ptr[p] == '(') {
        *out_head = ByteSpan{s.ptr, klen};
        return true;
    }
    return false;
}

inline bool ts_match_ns_assign_rx(ByteSpan s, ByteSpan* out_lhs, bool* out_async, ByteSpan* out_kw, UniCheck& uc) noexcept {
    // Matches r"^([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+)\s*=\s*(?:(async)\s+)?(?:(class|function)\b|(?:<[^>]*>\s*)?(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*(?::[^=]+)?=>)"
    if (s.len == 0u || !is_ts_id_start(s.ptr[0])) return false;
    size_t p = 1u;
    while (p < s.len && is_ts_id_cont(s.ptr[p])) ++p;
    size_t dots = 0u;
    while (p < s.len && s.ptr[p] == '.') {
        if (p + 1u >= s.len || !is_ts_id_start(s.ptr[p + 1u])) return false;
        p += 2u;
        while (p < s.len && is_ts_id_cont(s.ptr[p])) ++p;
        ++dots;
    }
    if (dots == 0u) return false;
    ByteSpan lhs{s.ptr, p};
    p = skip_py_ws(s, p);
    if (p >= s.len || s.ptr[p] != '=') return false;
    const size_t rhs_start = skip_py_ws(s, p + 1u);

    auto try_rhs = [&](size_t pos, bool async_kw) noexcept -> bool {
        auto check_word_at = [&](const char* w, size_t wl) noexcept -> bool {
            if (s.len - pos < wl || prism::rt::mem_cmp(s.ptr + pos, w, wl) != 0) return false;
            if (pos + wl == s.len) return true;
            size_t t = pos + wl;
            return !uc.is_word(prism::ds::utf8_next(s.ptr, s.len, t));
        };
        if (check_word_at("class", 5u)) {
            *out_lhs = lhs; *out_async = async_kw; *out_kw = prism::ds::cspan("class"); return true;
        }
        if (uc.unsupported) return false;
        if (check_word_at("function", 8u)) {
            *out_lhs = lhs; *out_async = async_kw; *out_kw = prism::ds::cspan("function"); return true;
        }
        if (uc.unsupported) return false;
        if (pos < s.len && s.ptr[pos] == '<') {
            size_t cl = find_byte(s, '>', pos + 1u);
            if (cl != static_cast<size_t>(-1)) pos = skip_py_ws(s, cl + 1u);
        }
        if (pos < s.len && s.ptr[pos] == '(') {
            size_t cl = find_byte(s, ')', pos + 1u);
            if (cl == static_cast<size_t>(-1)) return false;
            pos = skip_py_ws(s, cl + 1u);
        } else if (pos < s.len && is_ts_id_start(s.ptr[pos])) {
            ++pos;
            while (pos < s.len && is_ts_id_cont(s.ptr[pos])) ++pos;
            pos = skip_py_ws(s, pos);
        } else {
            return false;
        }
        if (pos < s.len && s.ptr[pos] == ':') {
            size_t q = pos + 1u;
            while (q < s.len && s.ptr[q] != '=') ++q;
            if (q > pos + 1u) pos = q;
        }
        if (pos + 1u < s.len && s.ptr[pos] == '=' && s.ptr[pos + 1u] == '>') {
            *out_lhs = lhs; *out_async = async_kw; *out_kw = ByteSpan{nullptr, 0}; return true;
        }
        return false;
    };

    if (s.len - rhs_start >= 5u && prism::rt::mem_cmp(s.ptr + rhs_start, "async", 5u) == 0) {
        size_t q = skip_py_ws(s, rhs_start + 5u);
        if (q > rhs_start + 5u) {
            if (try_rhs(q, true)) return true;
            if (uc.unsupported) return false;
        }
    }
    return try_rhs(rhs_start, false);
}

inline bool ts_match_ns_assign_head_rx(ByteSpan s) noexcept {
    // Matches r"^([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+)\s*=\s*(?:async\s*)?(?:\(|<|$)"
    if (s.len == 0u || !is_ts_id_start(s.ptr[0])) return false;
    size_t p = 1u;
    while (p < s.len && is_ts_id_cont(s.ptr[p])) ++p;
    size_t dots = 0u;
    while (p < s.len && s.ptr[p] == '.') {
        if (p + 1u >= s.len || !is_ts_id_start(s.ptr[p + 1u])) return false;
        p += 2u;
        while (p < s.len && is_ts_id_cont(s.ptr[p])) ++p;
        ++dots;
    }
    if (dots == 0u) return false;
    p = skip_py_ws(s, p);
    if (p >= s.len || s.ptr[p] != '=') return false;
    p = skip_py_ws(s, p + 1u);
    if (s.len - p >= 5u && prism::rt::mem_cmp(s.ptr + p, "async", 5u) == 0) {
        p = skip_py_ws(s, p + 5u);
    }
    return p == s.len || s.ptr[p] == '(' || s.ptr[p] == '<';
}

inline bool ts_match_iife_rx(ByteSpan s, UniCheck& uc) noexcept {
    // Matches r"^(?:(?:(?:void|await)\s+|[!;~+-]\s*)?\(\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*=>)|angular\.module\s*\(|\$\s*\()"
    if (s.starts_with("angular.module", 14u)) {
        size_t q = skip_py_ws(s, 14u);
        if (q < s.len && s.ptr[q] == '(') return true;
    }
    if (s.len > 0u && s.ptr[0] == '$') {
        size_t q = skip_py_ws(s, 1u);
        if (q < s.len && s.ptr[q] == '(') return true;
    }
    size_t p = 0u;
    if (s.starts_with("void", 4u) && skip_py_ws(s, 4u) > 4u) p = skip_py_ws(s, 4u);
    else if (s.starts_with("await", 5u) && skip_py_ws(s, 5u) > 5u) p = skip_py_ws(s, 5u);
    else if (s.len > 0u && (s.ptr[0] == '!' || s.ptr[0] == ';' || s.ptr[0] == '~' || s.ptr[0] == '+' || s.ptr[0] == '-')) {
        p = skip_py_ws(s, 1u);
    }
    if (p >= s.len || s.ptr[p] != '(') return false;
    p = skip_py_ws(s, p + 1u);
    if (s.len - p >= 5u && prism::rt::mem_cmp(s.ptr + p, "async", 5u) == 0) {
        size_t q = skip_py_ws(s, p + 5u);
        if (q > p + 5u) p = q;
    }
    if (s.len - p >= 8u && prism::rt::mem_cmp(s.ptr + p, "function", 8u) == 0) {
        if (p + 8u == s.len) return true;
        size_t tmp = p + 8u;
        bool w = uc.is_word(prism::ds::utf8_next(s.ptr, s.len, tmp));
        if (uc.unsupported) return false;
        if (!w) return true;
    }
    if (p < s.len && s.ptr[p] == '(') {
        size_t cl = find_byte(s, ')', p + 1u);
        if (cl != static_cast<size_t>(-1)) {
            size_t q = skip_py_ws(s, cl + 1u);
            if (q + 1u < s.len && s.ptr[q] == '=' && s.ptr[q + 1u] == '>') return true;
        }
    }
    return false;
}

inline bool ts_match_call_block_rx(ByteSpan s, ByteSpan* out_head) noexcept {
    // Matches r"^([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*)\s*(?:\(|$)"
    if (s.len == 0u || !is_ts_id_start(s.ptr[0])) return false;
    size_t p = 1u;
    while (p < s.len && is_ts_id_cont(s.ptr[p])) ++p;
    while (p < s.len && s.ptr[p] == '.') {
        if (p + 1u >= s.len || !is_ts_id_start(s.ptr[p + 1u])) return false;
        p += 2u;
        while (p < s.len && is_ts_id_cont(s.ptr[p])) ++p;
    }
    size_t q = skip_py_ws(s, p);
    if (q == s.len || s.ptr[q] == '(') {
        *out_head = ByteSpan{s.ptr, p};
        return true;
    }
    return false;
}

inline bool ts_search_quoted_label(ByteSpan s, bool allow_bt, size_t max_cp, bool ascii_iife, ByteSpan* out_lbl) noexcept {
    for (size_t i = 0u; i < s.len; ++i) {
        uint8_t q = s.ptr[i];
        if (!(q == '"' || q == '\'' || (allow_bt && q == '`'))) continue;
        size_t p = i + 1u;
        size_t cps = 0u;
        while (p < s.len && cps < max_cp) {
            uint8_t b = s.ptr[p];
            if (b == '"' || b == '\'' || (allow_bt && b == '`')) break;
            if (ascii_iife) {
                if (!(prism::ds::is_ascii_alnum(b) || b == '_' || b == '.' || b == '-')) break;
                ++p;
                ++cps;
            } else {
                if (b < 0x80u) ++p;
                else prism::ds::utf8_next(s.ptr, s.len, p);
                ++cps;
            }
        }
        if (cps >= 1u && p < s.len && (s.ptr[p] == '"' || s.ptr[p] == '\'' || (allow_bt && s.ptr[p] == '`'))) {
            *out_lbl = ByteSpan{s.ptr + i + 1u, p - (i + 1u)};
            return true;
        }
    }
    return false;
}

inline bool ts_search_eq_class(ByteSpan s, UniCheck& uc) noexcept {
    // Matches r"=\s*(?:abstract\s+)?class\b"
    for (size_t i = 0u; i < s.len; ++i) {
        if (s.ptr[i] != '=') continue;
        size_t p = skip_py_ws(s, i + 1u);
        if (s.len - p >= 8u && prism::rt::mem_cmp(s.ptr + p, "abstract", 8u) == 0) {
            size_t q = skip_py_ws(s, p + 8u);
            if (q > p + 8u) p = q;
        }
        if (s.len - p >= 5u && prism::rt::mem_cmp(s.ptr + p, "class", 5u) == 0) {
            if (p + 5u == s.len) return true;
            size_t tmp = p + 5u;
            bool w = uc.is_word(prism::ds::utf8_next(s.ptr, s.len, tmp));
            if (uc.unsupported) return false;
            if (!w) return true;
        }
    }
    return false;
}

inline bool ts_search_word(ByteSpan s, const char* w, size_t wl, UniCheck& uc) noexcept {
    for (size_t i = 0u; i + wl <= s.len; ++i) {
        if (prism::rt::mem_cmp(s.ptr + i, w, wl) == 0) {
            bool l_ok = (i == 0u) || !uc.is_word(prev_utf8_cp(s.ptr, i));
            if (uc.unsupported) return false;
            bool r_ok = (i + wl == s.len) || !uc.is_word([&]() noexcept {
                size_t t = i + wl; return prism::ds::utf8_next(s.ptr, s.len, t);
            }());
            if (uc.unsupported) return false;
            if (l_ok && r_ok) return true;
        }
    }
    return false;
}

inline bool ts_search_eq_fn_val(ByteSpan s, UniCheck& uc) noexcept {
    // Matches r"=\s*(?:async\s+)?(?:function\b|\(|<[^>]*>\s*\(|[A-Za-z_$][A-Za-z0-9_$]*\s*=>)"
    auto try_fn_rhs = [&](size_t p) noexcept -> bool {
        if (p >= s.len) return false;
        if (s.ptr[p] == '(') return true;
        if (s.len - p >= 8u && prism::rt::mem_cmp(s.ptr + p, "function", 8u) == 0) {
            if (p + 8u == s.len) return true;
            size_t tmp = p + 8u;
            bool w = uc.is_word(prism::ds::utf8_next(s.ptr, s.len, tmp));
            if (uc.unsupported) return false;
            if (!w) return true;
        }
        if (s.ptr[p] == '<') {
            size_t cl = find_byte(s, '>', p + 1u);
            if (cl != static_cast<size_t>(-1)) {
                size_t q = skip_py_ws(s, cl + 1u);
                if (q < s.len && s.ptr[q] == '(') return true;
            }
        }
        if (is_ts_id_start(s.ptr[p])) {
            size_t j = p + 1u;
            while (j < s.len && is_ts_id_cont(s.ptr[j])) ++j;
            j = skip_py_ws(s, j);
            if (j + 1u < s.len && s.ptr[j] == '=' && s.ptr[j + 1u] == '>') return true;
        }
        return false;
    };
    for (size_t i = 0u; i < s.len; ++i) {
        if (s.ptr[i] != '=') continue;
        size_t p0 = skip_py_ws(s, i + 1u);
        if (s.len - p0 >= 5u && prism::rt::mem_cmp(s.ptr + p0, "async", 5u) == 0) {
            size_t q = skip_py_ws(s, p0 + 5u);
            if (q > p0 + 5u) {
                if (try_fn_rhs(q)) return true;
                if (uc.unsupported) return false;
            }
        }
        if (try_fn_rhs(p0)) return true;
        if (uc.unsupported) return false;
    }
    return false;
}

inline bool ts_search_eq_async(ByteSpan s, UniCheck& uc) noexcept {
    for (size_t i = 0u; i < s.len; ++i) {
        if (s.ptr[i] != '=') continue;
        size_t p = skip_py_ws(s, i + 1u);
        if (s.len - p >= 5u && prism::rt::mem_cmp(s.ptr + p, "async", 5u) == 0) {
            if (p + 5u == s.len) return true;
            size_t tmp = p + 5u;
            bool w = uc.is_word(prism::ds::utf8_next(s.ptr, s.len, tmp));
            if (uc.unsupported) return false;
            if (!w) return true;
        }
    }
    return false;
}

struct TsObjProp {
    uint32_t s1;
    uint32_t e1;
    ByteSpan name;
    const char* kind;
    ByteSpan sig_line;
};

inline int ts_extract_obj_methods(
    ByteSpan src,
    const Buf<LineSpan>& lines,
    size_t start_idx,
    uint32_t end_line,
    UniCheck& uc,
    Buf<TsObjProp>& out_props
) noexcept {
    out_props.clear();
    TsScanner sc;
    sc.init(src, lines, start_idx, &uc);
    bool seen_eq = false;
    bool has_open = false;
    size_t open_li = 0u;
    int32_t pre_d = 0, ang_d = 0;
    ByteSpan prev_tok{nullptr, 0};
    size_t li = 0u;
    ByteSpan tok{nullptr, 0};

    for (;;) {
        int r = sc.next(&li, &tok);
        if (r < 0) return r;
        if (r == 0 || li >= static_cast<size_t>(end_line)) return 0;
        if (!seen_eq) {
            if (tok.len == 1u && (tok.ptr[0] == '(' || tok.ptr[0] == '[' || tok.ptr[0] == '{')) ++pre_d;
            else if (tok.len == 1u && (tok.ptr[0] == ')' || tok.ptr[0] == ']' || tok.ptr[0] == '}') && pre_d > 0) --pre_d;
            else if (tok.len == 1u && tok.ptr[0] == '=' && pre_d == 0) { seen_eq = true; prev_tok = prism::ds::cspan("="); }
            else if (tok.len == 1u && tok.ptr[0] == ';' && pre_d == 0) return 0;
            continue;
        }
        if (li > start_idx + 6u) return 0;
        if (tok.len == 1u && tok.ptr[0] == '<') { ++ang_d; prev_tok = tok; continue; }
        if (tok.len == 1u && tok.ptr[0] == '>' && ang_d > 0) { --ang_d; prev_tok = tok; continue; }
        if (ang_d > 0) { prev_tok = tok; continue; }
        if (tok.len == 1u && tok.ptr[0] == '{') {
            if (prev_tok.len == 1u && (prev_tok.ptr[0] == '=' || prev_tok.ptr[0] == '(' || prev_tok.ptr[0] == ',')) {
                has_open = true;
                open_li = li;
                break;
            }
            return 0;
        }
        if (tok.len == 1u && (tok.ptr[0] == '[' || tok.ptr[0] == ';')) return 0;
        prev_tok = tok;
    }
    if (!has_open) return 0;

    struct RawProp { size_t s_li; size_t e_li; size_t tok_off; size_t tok_cnt; };
    Buf<RawProp> raw_props;
    Buf<ByteSpan> all_toks;

    int32_t brace = 1, paren = 0, brack = 0;
    bool has_cur = false;
    size_t cur_start = 0u, cur_end = open_li, cur_off = 0u, cur_cnt = 0u;

    auto flush = [&]() noexcept -> bool {
        if (has_cur && cur_cnt > 0u) {
            if (!raw_props.push(RawProp{cur_start, cur_end, cur_off, cur_cnt})) return false;
        }
        has_cur = false;
        cur_cnt = 0u;
        return true;
    };

    for (;;) {
        int r = sc.next(&li, &tok);
        if (r < 0) return r;
        if (r == 0 || li >= static_cast<size_t>(end_line)) break;
        if (brace == 1 && paren == 0 && brack == 0) {
            if (tok.len == 1u && tok.ptr[0] == '}') {
                if (!flush()) return -1;
                brace = 0;
                break;
            }
            if (tok.len == 1u && tok.ptr[0] == ',') {
                cur_end = li;
                if (!flush()) return -1;
                continue;
            }
        }
        if (!has_cur && !(tok.len == 1u && (tok.ptr[0] == '}' || tok.ptr[0] == ','))) {
            has_cur = true;
            cur_start = li;
            cur_off = all_toks.len;
            cur_cnt = 0u;
        }
        if (has_cur) {
            cur_end = li;
            if (cur_cnt < 64u) {
                if (!all_toks.push(tok)) return -1;
                ++cur_cnt;
            }
        }
        if (tok.len == 1u) {
            switch (tok.ptr[0]) {
                case '{': ++brace; break;
                case '}': --brace; if (brace <= 0) { if (!flush()) return -1; goto done_scan; } break;
                case '(': ++paren; break;
                case ')': if (paren > 0) --paren; break;
                case '[': ++brack; break;
                case ']': if (brack > 0) --brack; break;
                default: break;
            }
        }
    }
done_scan:

    auto is_id = [&](ByteSpan t) noexcept -> bool {
        if (t.len == 0u) return false;
        if (span_eq_cstr(t, "STR") || span_eq_cstr(t, "NUM") || span_eq_cstr(t, "REGEX")) return false;
        size_t tmp = 0u;
        uint32_t cp = prism::ds::utf8_next(t.ptr, t.len, tmp);
        return uc.is_alpha(cp) || cp == '_' || cp == '$';
    };
    auto is_skip_kw = [](ByteSpan t) noexcept -> bool {
        return span_eq_cstr(t, "if") || span_eq_cstr(t, "for") || span_eq_cstr(t, "while") ||
               span_eq_cstr(t, "switch") || span_eq_cstr(t, "catch") || span_eq_cstr(t, "return") ||
               span_eq_cstr(t, "throw") || span_eq_cstr(t, "new") || span_eq_cstr(t, "typeof") ||
               span_eq_cstr(t, "void");
    };

    size_t method_cnt = 0u;
    for (size_t pi = 0u; pi < raw_props.len; ++pi) {
        const RawProp& rp = raw_props.data[pi];
        if (rp.tok_cnt == 0u || rp.s_li <= open_li) continue;
        const ByteSpan* toks = all_toks.data + rp.tok_off;
        const size_t nt = rp.tok_cnt;
        ByteSpan prop_name{nullptr, 0};
        const char* kind = "const";
        if (nt >= 3u && is_id(toks[0]) && span_eq_cstr(toks[1], ":")) {
            prop_name = toks[0];
            size_t r_off = 2u;
            bool is_async = (r_off < nt && span_eq_cstr(toks[r_off], "async"));
            if (is_async) ++r_off;
            if (r_off < nt) {
                bool is_fn = span_eq_cstr(toks[r_off], "function");
                if (!is_fn && (span_eq_cstr(toks[r_off], "(") || span_eq_cstr(toks[r_off], "<"))) {
                    for (size_t q = r_off; q < nt; ++q) {
                        if (span_eq_cstr(toks[q], "=>")) { is_fn = true; break; }
                    }
                }
                if (!is_fn && r_off + 1u < nt && is_id(toks[r_off]) && span_eq_cstr(toks[r_off + 1u], "=>")) {
                    is_fn = true;
                }
                if (is_fn) {
                    kind = is_async ? "async_func" : "func";
                    ++method_cnt;
                }
            }
        } else {
            size_t idx0 = 0u;
            bool is_async = false;
            if (span_eq_cstr(toks[0], "async") && nt >= 3u) {
                is_async = true;
                idx0 = 1u;
            } else if ((span_eq_cstr(toks[0], "get") || span_eq_cstr(toks[0], "set")) && nt >= 3u && is_id(toks[1])) {
                idx0 = 1u;
            }
            if (idx0 < nt && is_id(toks[idx0]) && !is_skip_kw(toks[idx0])) {
                if (idx0 + 1u < nt && (span_eq_cstr(toks[idx0 + 1u], "(") || span_eq_cstr(toks[idx0 + 1u], "<"))) {
                    bool has_brace = false;
                    for (size_t q = idx0 + 1u; q < nt; ++q) {
                        if (span_eq_cstr(toks[q], "{")) { has_brace = true; break; }
                    }
                    if (has_brace) {
                        prop_name = toks[idx0];
                        kind = is_async ? "async_func" : "func";
                        ++method_cnt;
                    }
                }
            }
        }
        if (prop_name.len == 0u) continue;
        uint32_t s1 = static_cast<uint32_t>(rp.s_li + 1u);
        uint32_t e1 = static_cast<uint32_t>(rp.e_li + 1u);
        if (e1 > end_line) e1 = end_line;
        if (out_props.len > 0u && s1 <= out_props.data[out_props.len - 1u].e1) {
            if (e1 > out_props.data[out_props.len - 1u].e1) out_props.data[out_props.len - 1u].e1 = e1;
            continue;
        }
        if (!out_props.push(TsObjProp{s1, e1, prop_name, kind, trim_py_space(line_at(src, lines, rp.s_li))})) {
            return -1;
        }
    }
    if (uc.unsupported) return -2;
    if (method_cnt < 3u || out_props.len == 0u) {
        out_props.clear();
    }
    return 0;
}

inline PrismStatus extract_ts_poly(
    ByteSpan path,
    ByteSpan src,
    const Buf<LineSpan>& lines,
    int8_t explicit_band,
    UniCheck& uc,
    PolyBuilder& b
) noexcept {
    if (lines.len == 0u) return PRISM_OK;

    Buf<uint8_t> eid_buf, sig_buf, tmp_buf, name_buf, hdr_buf, slug_buf;
    Buf<TsObjProp> obj_props;

    auto add_ev = [&](ByteSpan name, const char* kind, uint32_t start, uint32_t end,
                      ByteSpan sig, int8_t ev_band, uint32_t cel = 0u) noexcept -> bool {
        if (!b.make_unique_colon_eid(path, name, start, eid_buf)) return false;
        return b.push_raw(ByteSpan{eid_buf.data, eid_buf.len}, prism::ds::cspan(kind),
                          start, end, sig, ev_band, cel);
    };

    auto attached_comment_start = [&](size_t decl_idx, size_t min_line, uint32_t* out_start, ByteSpan* out_doc) noexcept -> bool {
        size_t cur = decl_idx;
        struct Range { size_t lo; size_t hi; };
        Buf<Range> ranges;
        while (cur > min_line) {
            ByteSpan prev = trim_py_space(line_at(src, lines, cur - 1u));
            if (prev.len == 0u) break;
            if (prev.starts_with("//", 2u)) {
                if (!ranges.push(Range{cur - 1u, cur})) return false;
                --cur;
                continue;
            }
            if (prev.ends_with("*/", 2u)) {
                size_t k = cur - 1u;
                bool found_open = false;
                for (;;) {
                    if (find_bytes(line_at(src, lines, k), "/*", 2u, 0u) != static_cast<size_t>(-1)) {
                        found_open = ltrim_py_space(line_at(src, lines, k)).starts_with("/*", 2u);
                        break;
                    }
                    if (k == min_line) break;
                    --k;
                }
                if (found_open) {
                    if (!ranges.push(Range{k, cur})) return false;
                    cur = k;
                    continue;
                }
            }
            break;
        }
        *out_start = static_cast<uint32_t>(cur + 1u);
        *out_doc = ByteSpan{nullptr, 0};
        for (size_t ri = ranges.len; ri > 0u; --ri) {
            ByteSpan d{nullptr, 0};
            if (ts_clean_comment_line_lines(src, lines, ranges.data[ri - 1u].lo, ranges.data[ri - 1u].hi, &d)) {
                *out_doc = d;
                break;
            }
        }
        return true;
    };

    size_t floor = 0u;
    bool seen_code_decl = false;
    bool has_pending_dec = false;
    size_t pending_dec_start = 0u;
    size_t i = 0u;

    while (i < lines.len) {
        ByteSpan raw_ln = line_at(src, lines, i);
        ByteSpan stripped = trim_py_space(raw_ln);
        if (stripped.len == 0u) { ++i; continue; }

        const bool starts_ws = first_cp_is_space(raw_ln);
        const bool is_reexport = (!starts_ws && ts_match_reexport_rx(raw_ln));
        const bool is_import_ln = (!starts_ws && ts_match_import_rx(raw_ln, uc));
        if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
        if (is_import_ln || is_reexport) {
            has_pending_dec = false;
            const uint32_t imp_start = static_cast<uint32_t>(i + 1u);
            uint32_t imp_end = imp_start;
            Buf<uint8_t> mod_arena;
            struct ModSlice { uint32_t off; uint32_t len; };
            Buf<ModSlice> mod_slices;
            Buf<uint8_t> chunk_buf;
            size_t k = i;
            while (k < lines.len) {
                ByteSpan lk = line_at(src, lines, k);
                if (trim_py_space(lk).len == 0u || ltrim_py_space(lk).starts_with("//", 2u)) {
                    size_t nxt = k + 1u;
                    while (nxt < lines.len) {
                        ByteSpan lnxt = line_at(src, lines, nxt);
                        if (trim_py_space(lnxt).len == 0u || ltrim_py_space(lnxt).starts_with("//", 2u)) ++nxt;
                        else break;
                    }
                    if (nxt < lines.len) {
                        ByteSpan lnxt = line_at(src, lines, nxt);
                        bool nxt_imp = !first_cp_is_space(lnxt) && (ts_match_import_rx(lnxt, uc) || ts_match_reexport_rx(lnxt));
                        if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                        if (nxt_imp) {
                            k = nxt;
                            continue;
                        }
                    }
                    break;
                }
                bool k_imp = !first_cp_is_space(lk) && (ts_match_import_rx(lk, uc) || ts_match_reexport_rx(lk));
                if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                if (k_imp) {
                    uint32_t one_end = ts_import_end(src, lines, k);
                    chunk_buf.clear();
                    for (size_t c = k; c < static_cast<size_t>(one_end) && c < lines.len; ++c) {
                        if (c > k && !chunk_buf.push('\n')) return PRISM_ERR_NOMEM;
                        if (!str_append_span(chunk_buf, line_at(src, lines, c))) return PRISM_ERR_NOMEM;
                    }
                    ByteSpan cspan{chunk_buf.data, chunk_buf.len};
                    size_t mpos = 0u;
                    ByteSpan mod{nullptr, 0};
                    while (ts_search_import_from(cspan, mpos, &mod, &mpos)) {
                        bool dup = false;
                        for (size_t mi = 0u; mi < mod_slices.len; ++mi) {
                            ByteSpan ex{mod_arena.data + mod_slices.data[mi].off, mod_slices.data[mi].len};
                            if (ex == mod) { dup = true; break; }
                        }
                        if (!dup) {
                            if (mod_arena.len > 0xFFFFFFFFu || mod.len > 0xFFFFFFFFu || mod_arena.len + mod.len > 0xFFFFFFFFu) {
                                return PRISM_ERR_NOMEM;
                            }
                            uint32_t off = static_cast<uint32_t>(mod_arena.len);
                            if (!str_append_span(mod_arena, mod)) return PRISM_ERR_NOMEM;
                            if (!mod_slices.push(ModSlice{off, static_cast<uint32_t>(mod.len)})) return PRISM_ERR_NOMEM;
                        }
                    }
                    imp_end = one_end;
                    k = one_end;
                    continue;
                }
                break;
            }
            const char* label = (is_reexport && !is_import_ln) ? "exports" : "imports";
            if (mod_slices.len > 0u) {
                tmp_buf.clear();
                if (!str_append_cstr(tmp_buf, label) || !str_append_cstr(tmp_buf, ": ")) return PRISM_ERR_NOMEM;
                for (size_t mi = 0u; mi < mod_slices.len; ++mi) {
                    if (mi > 0u && !str_append_cstr(tmp_buf, ", ")) return PRISM_ERR_NOMEM;
                    if (!str_append_bytes(tmp_buf, mod_arena.data + mod_slices.data[mi].off, mod_slices.data[mi].len)) {
                        return PRISM_ERR_NOMEM;
                    }
                }
                if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
            } else {
                if (!clip_sig(raw_ln, sig_buf)) return PRISM_ERR_NOMEM;
            }
            if (!add_ev(prism::ds::cspan(label), "imports", imp_start, imp_end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band)) {
                return PRISM_ERR_NOMEM;
            }
            if (imp_end > floor) floor = imp_end;
            i = (i + 1u > imp_end) ? (i + 1u) : imp_end;
            continue;
        }

        // Top-of-file standalone module JSDoc
        if (!seen_code_decl && !starts_ws && stripped.starts_with("/*", 2u)) {
            size_t c_close = find_bytes(stripped, "*/", 2u, 2u);
            if (!(c_close != static_cast<size_t>(-1) &&
                  trim_py_space(ByteSpan{stripped.ptr + c_close + 2u, stripped.len - (c_close + 2u)}).len > 0u)) {
                has_pending_dec = false;
                size_t end_k = i;
                while (end_k < lines.len && find_bytes(line_at(src, lines, end_k), "*/", 2u, 0u) == static_cast<size_t>(-1)) {
                    ++end_k;
                }
                uint32_t end_line = static_cast<uint32_t>((end_k + 1u < lines.len) ? (end_k + 1u) : lines.len);
                bool has_gap = (end_line >= lines.len) || (trim_py_space(line_at(src, lines, end_line)).len == 0u);
                tmp_buf.clear();
                if (!str_append_span(tmp_buf, path) || !str_append_cstr(tmp_buf, "::__doc__")) return PRISM_ERR_NOMEM;
                if (has_gap && !b.seen.contains(ByteSpan{tmp_buf.data, tmp_buf.len})) {
                    ByteSpan doc{nullptr, 0};
                    ts_clean_comment_line_lines(src, lines, i, end_line, &doc);
                    ByteSpan sum = (doc.len > 0u) ? doc : stripped;
                    if (!clip_sig(sum, sig_buf)) return PRISM_ERR_NOMEM;
                    if (!add_ev(prism::ds::cspan("__doc__"), "doc", static_cast<uint32_t>(i + 1u), end_line,
                                ByteSpan{sig_buf.data, sig_buf.len}, explicit_band)) {
                        return PRISM_ERR_NOMEM;
                    }
                    if (end_line > floor) floor = end_line;
                    i = (i + 1u > end_line) ? (i + 1u) : end_line;
                    continue;
                }
                i = (i + 1u > end_line) ? (i + 1u) : end_line;
                continue;
            }
        }

        ByteSpan decl_ln = raw_ln;
        if (starts_ws) {
            bool da = false;
            ByteSpan dk{nullptr, 0}, dn{nullptr, 0};
            if (!(stripped.starts_with("export ", 7u) && ts_match_decl_rx(stripped, &da, &dk, &dn))) {
                ++i;
                continue;
            }
            decl_ln = stripped;
        } else {
            // Strip leading inline block comments `^(?:/\*.*?\*/\s*)+`
            if (raw_ln.starts_with("/*", 2u)) {
                size_t p = 0u;
                while (p + 1u < raw_ln.len && raw_ln.ptr[p] == '/' && raw_ln.ptr[p + 1u] == '*') {
                    size_t cl = find_bytes(raw_ln, "*/", 2u, p + 2u);
                    if (cl == static_cast<size_t>(-1)) break;
                    p = skip_py_ws(raw_ln, cl + 2u);
                }
                decl_ln = ByteSpan{raw_ln.ptr + p, raw_ln.len - p};
            }
            // Top-level decorator `@[A-Za-z_$][\w$.]*`
            if (decl_ln.len >= 2u && decl_ln.ptr[0] == '@' && is_ts_id_start(decl_ln.ptr[1])) {
                // Check inline decorator(s) followed by decl or ambient
                size_t p = 0u;
                size_t dec_cnt = 0u;
                ByteSpan inline_tail{nullptr, 0};
                while (p + 1u < decl_ln.len && decl_ln.ptr[p] == '@' && is_ts_id_start(decl_ln.ptr[p + 1u])) {
                    size_t q = p + 2u;
                    while (q < decl_ln.len) {
                        if (decl_ln.ptr[q] < 0x80u) {
                            uint8_t c = decl_ln.ptr[q];
                            if (!(is_ts_id_cont(c) || c == '.')) break;
                            ++q;
                        } else {
                            size_t nxt = q;
                            bool w = uc.is_word(prism::ds::utf8_next(decl_ln.ptr, decl_ln.len, nxt));
                            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                            if (!w) break;
                            q = nxt;
                        }
                    }
                    if (q < decl_ln.len && decl_ln.ptr[q] == '(') {
                        size_t cl = find_byte(decl_ln, ')', q + 1u);
                        if (cl == static_cast<size_t>(-1)) break;
                        q = cl + 1u;
                    }
                    size_t ws_end = skip_py_ws(decl_ln, q);
                    if (ws_end == q) break;
                    p = ws_end;
                    ++dec_cnt;
                }
                bool matched_inline = false;
                if (dec_cnt > 0u && p < decl_ln.len) {
                    inline_tail = ByteSpan{decl_ln.ptr + p, decl_ln.len - p};
                    bool da = false;
                    ByteSpan dk{nullptr, 0}, dn{nullptr, 0}, an{nullptr, 0};
                    if (ts_match_decl_rx(inline_tail, &da, &dk, &dn) || ts_match_ambient_rx(inline_tail, &an)) {
                        decl_ln = inline_tail;
                        matched_inline = true;
                    }
                }
                if (!matched_inline) {
                    if (!has_pending_dec) {
                        has_pending_dec = true;
                        pending_dec_start = i;
                    }
                    uint32_t dend = 0u;
                    int dr = ts_decorator_end(src, lines, i, uc, &dend);
                    if (dr == -1) return PRISM_ERR_NOMEM;
                    if (dr == -2 || uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                    i = (i + 1u > dend) ? (i + 1u) : dend;
                    continue;
                }
            }
        }

        bool is_async = false;
        ByteSpan kw{nullptr, 0}, name{nullptr, 0};
        if (!ts_match_decl_rx(decl_ln, &is_async, &kw, &name)) {
            has_pending_dec = false;
            if (ts_match_anon_default(decl_ln)) {
                seen_code_decl = true;
                uint32_t start = 0u, end = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_comment_start(i, floor, &start, &doc)) return PRISM_ERR_NOMEM;
                int er = ts_find_decl_end(src, lines, i, prism::ds::cspan("call"), uc, &end);
                if (er == -1) return PRISM_ERR_NOMEM;
                if (er == -2 || uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                tmp_buf.clear();
                if (!str_append_span(tmp_buf, stripped)) return PRISM_ERR_NOMEM;
                if (doc.len > 0u && (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc))) return PRISM_ERR_NOMEM;
                if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                if (!add_ev(prism::ds::cspan("default"), "block", start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band)) {
                    return PRISM_ERR_NOMEM;
                }
                if (end > floor) floor = end;
                i = (i + 1u > end) ? (i + 1u) : end;
                continue;
            }
            ByteSpan amb_raw{nullptr, 0};
            if (ts_match_ambient_rx(decl_ln, &amb_raw)) {
                seen_code_decl = true;
                uint32_t start = 0u, end = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_comment_start(i, floor, &start, &doc)) return PRISM_ERR_NOMEM;
                int er = ts_find_decl_end(src, lines, i, prism::ds::cspan("namespace"), uc, &end);
                if (er == -1) return PRISM_ERR_NOMEM;
                if (er == -2 || uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                if (!append_clean_slug(amb_raw.len > 0u ? amb_raw : prism::ds::cspan("ambient"), true, false, '_', slug_buf)) {
                    return PRISM_ERR_NOMEM;
                }
                if (slug_buf.len == 0u && !str_append_cstr(slug_buf, "ambient")) return PRISM_ERR_NOMEM;
                name_buf.clear();
                if (!str_append_cstr(name_buf, "declare_") || !str_append_bytes(name_buf, slug_buf.data, slug_buf.len)) {
                    return PRISM_ERR_NOMEM;
                }
                tmp_buf.clear();
                if (!str_append_span(tmp_buf, stripped)) return PRISM_ERR_NOMEM;
                if (doc.len > 0u && (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc))) return PRISM_ERR_NOMEM;
                if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                int8_t amb_band = (explicit_band >= 0) ? explicit_band : static_cast<int8_t>(PRISM_BAND_TYPES);
                if (!add_ev(ByteSpan{name_buf.data, name_buf.len}, "class", start, end, ByteSpan{sig_buf.data, sig_buf.len}, amb_band)) {
                    return PRISM_ERR_NOMEM;
                }
                if (end > floor) floor = end;
                i = (i + 1u > end) ? (i + 1u) : end;
                continue;
            }
            ByteSpan suite_head{nullptr, 0};
            if (ts_match_suite_rx(raw_ln, &suite_head)) {
                seen_code_decl = true;
                uint32_t start = 0u, end = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_comment_start(i, floor, &start, &doc)) return PRISM_ERR_NOMEM;
                int er = ts_find_decl_end(src, lines, i, prism::ds::cspan("call"), uc, &end);
                if (er == -1) return PRISM_ERR_NOMEM;
                if (er == -2 || uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                ByteSpan lbl_raw{nullptr, 0};
                slug_buf.clear();
                if (ts_search_quoted_label(raw_ln, true, 40u, false, &lbl_raw)) {
                    if (!append_clean_slug(lbl_raw, true, false, '_', slug_buf)) return PRISM_ERR_NOMEM;
                } else {
                    if (!str_append_char(slug_buf, 'L') || !str_append_u32_dec(slug_buf, static_cast<uint32_t>(i + 1u))) {
                        return PRISM_ERR_NOMEM;
                    }
                }
                name_buf.clear();
                if (!str_append_span(name_buf, suite_head) || !name_buf.push('_') ||
                    !str_append_bytes(name_buf, slug_buf.data, slug_buf.len)) return PRISM_ERR_NOMEM;
                tmp_buf.clear();
                if (!str_append_span(tmp_buf, stripped)) return PRISM_ERR_NOMEM;
                if (doc.len > 0u && (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc))) return PRISM_ERR_NOMEM;
                if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                if (!add_ev(ByteSpan{name_buf.data, name_buf.len}, "block", start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band)) {
                    return PRISM_ERR_NOMEM;
                }
                if (end > floor) floor = end;
                i = (i + 1u > end) ? (i + 1u) : end;
                continue;
            }
            ByteSpan ns_lhs{nullptr, 0}, ns_kw{nullptr, 0};
            bool ns_async = false;
            bool matched_ns = ts_match_ns_assign_rx(raw_ln, &ns_lhs, &ns_async, &ns_kw, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            ByteSpan ns_sig_ln = stripped;
            if (!matched_ns && ts_match_ns_assign_head_rx(rtrim_py_space(split_before_slash2(raw_ln)))) {
                hdr_buf.clear();
                if (!str_append_span(hdr_buf, trim_py_space(split_before_slash2(raw_ln)))) return PRISM_ERR_NOMEM;
                size_t lim = (i + 6u < lines.len) ? (i + 6u) : lines.len;
                for (size_t k = i + 1u; k < lim; ++k) {
                    ByteSpan lk = line_at(src, lines, k);
                    ByteSpan nxt_c = trim_py_space(split_before_slash2(lk));
                    if (nxt_c.len == 0u) break;
                    bool ind = (lk.len > 0u && (lk.ptr[0] == ' ' || lk.ptr[0] == '\t'));
                    bool lead_ok = (nxt_c.ptr[0] == ')' || nxt_c.ptr[0] == '>' || nxt_c.starts_with("=>", 2u));
                    if (!ind && !lead_ok) break;
                    if (!hdr_buf.push(' ') || !str_append_span(hdr_buf, nxt_c)) return PRISM_ERR_NOMEM;
                    if (ts_match_ns_assign_rx(ByteSpan{hdr_buf.data, hdr_buf.len}, &ns_lhs, &ns_async, &ns_kw, uc)) {
                        matched_ns = true;
                        ns_sig_ln = ByteSpan{hdr_buf.data, hdr_buf.len};
                        break;
                    }
                    if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                    if (find_byte(nxt_c, ';', 0u) != static_cast<size_t>(-1) ||
                        find_byte(nxt_c, '{', 0u) != static_cast<size_t>(-1)) {
                        break;
                    }
                }
            }
            if (matched_ns) {
                seen_code_decl = true;
                uint32_t start = 0u, end = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_comment_start(i, floor, &start, &doc)) return PRISM_ERR_NOMEM;
                ByteSpan n_kw = ns_kw.len > 0u ? ns_kw : prism::ds::cspan("const");
                int er = ts_find_decl_end(src, lines, i, n_kw, uc, &end);
                if (er == -1) return PRISM_ERR_NOMEM;
                if (er == -2 || uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                const char* n_kind = span_eq_cstr(ns_kw, "class") ? "class" : (ns_async ? "async_func" : "func");
                tmp_buf.clear();
                if (!str_append_span(tmp_buf, ns_sig_ln)) return PRISM_ERR_NOMEM;
                if (doc.len > 0u && (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc))) return PRISM_ERR_NOMEM;
                if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                if (!add_ev(ns_lhs, n_kind, start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band)) {
                    return PRISM_ERR_NOMEM;
                }
                if (end > floor) floor = end;
                i = (i + 1u > end) ? (i + 1u) : end;
                continue;
            }
            bool matched_iife = ts_match_iife_rx(raw_ln, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            if (matched_iife) {
                seen_code_decl = true;
                uint32_t start = 0u, end = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_comment_start(i, floor, &start, &doc)) return PRISM_ERR_NOMEM;
                int er = ts_find_decl_end(src, lines, i, prism::ds::cspan("call"), uc, &end);
                if (er == -1) return PRISM_ERR_NOMEM;
                if (er == -2 || uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                ByteSpan lbl_raw{nullptr, 0};
                slug_buf.clear();
                if (ts_search_quoted_label(raw_ln, false, 36u, true, &lbl_raw)) {
                    if (!append_clean_slug(lbl_raw, true, false, '_', slug_buf)) return PRISM_ERR_NOMEM;
                } else {
                    if (!str_append_cstr(slug_buf, "iife_L") || !str_append_u32_dec(slug_buf, static_cast<uint32_t>(i + 1u))) {
                        return PRISM_ERR_NOMEM;
                    }
                }
                tmp_buf.clear();
                if (!str_append_span(tmp_buf, stripped)) return PRISM_ERR_NOMEM;
                if (doc.len > 0u && (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc))) return PRISM_ERR_NOMEM;
                if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                if (!add_ev(ByteSpan{slug_buf.data, slug_buf.len}, "block", start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band)) {
                    return PRISM_ERR_NOMEM;
                }
                if (end > floor) floor = end;
                i = (i + 1u > end) ? (i + 1u) : end;
                continue;
            }
            ByteSpan call_head{nullptr, 0};
            if (ts_match_call_block_rx(raw_ln, &call_head) &&
                !span_eq_cstr(call_head, "if") && !span_eq_cstr(call_head, "for") && !span_eq_cstr(call_head, "while") &&
                !span_eq_cstr(call_head, "switch") && !span_eq_cstr(call_head, "return") && !span_eq_cstr(call_head, "throw") &&
                !span_eq_cstr(call_head, "catch") && !span_eq_cstr(call_head, "else") && !span_eq_cstr(call_head, "try") &&
                !span_eq_cstr(call_head, "do") && !span_eq_cstr(call_head, "case") && !span_eq_cstr(call_head, "new") &&
                !span_eq_cstr(call_head, "typeof") && !span_eq_cstr(call_head, "void") && !span_eq_cstr(call_head, "delete") &&
                !span_eq_cstr(call_head, "await") && !span_eq_cstr(call_head, "yield")) {
                bool is_fluent = (find_byte(raw_ln, '(', 0u) != static_cast<size_t>(-1)) ||
                                 (i + 1u < lines.len && ltrim_py_space(line_at(src, lines, i + 1u)).starts_with(".", 1u));
                if (is_fluent) {
                    uint32_t end = 0u;
                    int er = ts_find_decl_end(src, lines, i, prism::ds::cspan("call"), uc, &end);
                    if (er == -1) return PRISM_ERR_NOMEM;
                    if (er == -2 || uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                    if (end >= i + 5u) {
                        seen_code_decl = true;
                        uint32_t start = 0u;
                        ByteSpan doc{nullptr, 0};
                        if (!attached_comment_start(i, floor, &start, &doc)) return PRISM_ERR_NOMEM;
                        hdr_buf.clear();
                        size_t clim = (i + 3u < static_cast<size_t>(end)) ? (i + 3u) : static_cast<size_t>(end);
                        for (size_t k = i; k < clim; ++k) {
                            if (k > i && !hdr_buf.push(' ')) return PRISM_ERR_NOMEM;
                            if (!str_append_span(hdr_buf, trim_py_space(line_at(src, lines, k)))) return PRISM_ERR_NOMEM;
                        }
                        ByteSpan chdr{hdr_buf.data, hdr_buf.len};
                        ByteSpan lbl_raw{nullptr, 0};
                        slug_buf.clear();
                        if (ts_search_quoted_label(chdr, true, 32u, false, &lbl_raw)) {
                            if (!append_clean_slug(lbl_raw, true, false, '_', slug_buf)) return PRISM_ERR_NOMEM;
                        } else {
                            if (!str_append_char(slug_buf, 'L') || !str_append_u32_dec(slug_buf, static_cast<uint32_t>(i + 1u))) {
                                return PRISM_ERR_NOMEM;
                            }
                        }
                        name_buf.clear();
                        if (!str_append_span(name_buf, call_head) || !name_buf.push('_') ||
                            !str_append_bytes(name_buf, slug_buf.data, slug_buf.len)) return PRISM_ERR_NOMEM;
                        if (name_buf.len > 56u) name_buf.len = 56u; // pure ASCII
                        tmp_buf.clear();
                        if (!str_append_span(tmp_buf, chdr)) return PRISM_ERR_NOMEM;
                        if (doc.len > 0u && (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc))) return PRISM_ERR_NOMEM;
                        if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                        if (!add_ev(ByteSpan{name_buf.data, name_buf.len}, "block", start, end, ByteSpan{sig_buf.data, sig_buf.len}, explicit_band)) {
                            return PRISM_ERR_NOMEM;
                        }
                        if (end > floor) floor = end;
                        i = (i + 1u > end) ? (i + 1u) : end;
                        continue;
                    }
                }
            }
            ++i;
            continue;
        }

        const bool is_var_decl = span_eq_cstr(kw, "const") || span_eq_cstr(kw, "let") || span_eq_cstr(kw, "var");
        if (is_var_decl) {
            ByteSpan rtr = rtrim_py_space(raw_ln);
            uint8_t last_c = rtr.len > 0u ? rtr.ptr[rtr.len - 1u] : 0u;
            bool ends_open = (last_c == '{' || last_c == '[' || last_c == '(' || last_c == '`' || last_c == '<' || last_c == ':');
            bool ends_eq_next = false;
            if (last_c == '=' && i + 1u < lines.len) {
                ByteSpan nls = ltrim_py_space(line_at(src, lines, i + 1u));
                if (nls.len > 0u && (nls.ptr[0] == '`' || nls.ptr[0] == '{' || nls.ptr[0] == '[' || nls.ptr[0] == '(' ||
                                     nls.starts_with("function", 8u) || nls.starts_with("async", 5u) || nls.starts_with("class", 5u))) {
                    ends_eq_next = true;
                }
            }
            bool fluent_next = (find_byte(decl_ln, '=', 0u) != static_cast<size_t>(-1)) &&
                               (i + 1u < lines.len && ltrim_py_space(line_at(src, lines, i + 1u)).starts_with(".", 1u));
            size_t bt_cnt = 0u;
            for (size_t c = 0u; c < raw_ln.len; ++c) if (raw_ln.ptr[c] == '`') ++bt_cnt;
            bool name_isupper = false;
            {
                bool has_upper = false, has_lower = false;
                for (size_t c = 0u; c < name.len; ++c) {
                    if (prism::ds::is_ascii_upper(name.ptr[c])) has_upper = true;
                    else if (prism::ds::is_ascii_lower(name.ptr[c])) has_lower = true;
                }
                name_isupper = has_upper && !has_lower;
            }
            bool is_interesting =
                decl_ln.starts_with("export ", 7u) ||
                find_bytes(decl_ln, "=>", 2u, 0u) != static_cast<size_t>(-1) ||
                find_bytes(decl_ln, "function", 8u, 0u) != static_cast<size_t>(-1) ||
                ts_search_eq_class(decl_ln, uc) ||
                ends_open || ends_eq_next || fluent_next ||
                ((bt_cnt & 1u) != 0u) ||
                name_isupper ||
                (prism::ds::is_ascii_upper(name.ptr[0]) && find_byte(raw_ln, '=', 0u) != static_cast<size_t>(-1));
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            if (!is_interesting) {
                has_pending_dec = false;
                ++i;
                continue;
            }
        }

        seen_code_decl = true;
        if (has_pending_dec && pending_dec_start < floor) has_pending_dec = false;
        const size_t anchor_idx = has_pending_dec ? pending_dec_start : i;
        has_pending_dec = false;

        uint32_t start = 0u, end = 0u;
        ByteSpan doc{nullptr, 0};
        if (!attached_comment_start(anchor_idx, floor, &start, &doc)) return PRISM_ERR_NOMEM;
        int er = ts_find_decl_end(src, lines, i, kw, uc, &end);
        if (er == -1) return PRISM_ERR_NOMEM;
        if (er == -2 || uc.unsupported) return PRISM_ERR_UNSUPPORTED;

        const char* kind = "func";
        if (span_eq_cstr(kw, "class") || span_eq_cstr(kw, "namespace")) {
            kind = "class";
        } else if (span_eq_cstr(kw, "interface") || span_eq_cstr(kw, "type") || span_eq_cstr(kw, "enum")) {
            kind = "const";
        } else if (is_var_decl) {
            hdr_buf.clear();
            size_t hlim = (i + 30u < static_cast<size_t>(end)) ? (i + 30u) : static_cast<size_t>(end);
            for (size_t k = i; k < hlim; ++k) {
                if (k > i && !hdr_buf.push(' ')) return PRISM_ERR_NOMEM;
                if (!str_append_span(hdr_buf, split_before_slash2(line_at(src, lines, k)))) return PRISM_ERR_NOMEM;
            }
            ByteSpan htxt{hdr_buf.data, hdr_buf.len};
            bool is_cls_v = ts_search_eq_class(htxt, uc);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            bool is_fn_v = ts_search_eq_fn_val(htxt, uc) &&
                           (find_bytes(htxt, "=>", 2u, 0u) != static_cast<size_t>(-1) || ts_search_word(htxt, "function", 8u, uc));
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            if (is_cls_v) kind = "class";
            else if (is_fn_v) {
                bool eq_async = ts_search_eq_async(htxt, uc);
                if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                kind = eq_async ? "async_func" : "func";
            }
            else kind = "const";
        } else {
            kind = is_async ? "async_func" : "func";
        }

        const bool is_type_kw = span_eq_cstr(kw, "interface") || span_eq_cstr(kw, "type") || span_eq_cstr(kw, "enum");
        int8_t ev_band = (explicit_band >= 0) ? explicit_band : (is_type_kw ? static_cast<int8_t>(PRISM_BAND_TYPES) : static_cast<int8_t>(-1));
        tmp_buf.clear();
        if (!str_append_span(tmp_buf, stripped)) return PRISM_ERR_NOMEM;
        if (doc.len > 0u && prism::ds::utf8_codepoint_len(stripped.ptr, stripped.len) < 72u) {
            if (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc)) return PRISM_ERR_NOMEM;
        }
        if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;

        if (span_eq_cstr(prism::ds::cspan(kind), "const") && is_var_decl &&
            end >= start && (end - start + 1u) >= 80u) {
            int or_st = ts_extract_obj_methods(src, lines, i, end, uc, obj_props);
            if (or_st == -1) return PRISM_ERR_NOMEM;
            if (or_st == -2 || uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            if (obj_props.len > 0u && obj_props.data[0].s1 > start) {
                if (!add_ev(name, "class", start, obj_props.data[0].s1 - 1u,
                            ByteSpan{sig_buf.data, sig_buf.len}, ev_band, end)) {
                    return PRISM_ERR_NOMEM;
                }
                for (size_t pi = 0u; pi < obj_props.len; ++pi) {
                    const TsObjProp& p = obj_props.data[pi];
                    name_buf.clear();
                    if (!str_append_span(name_buf, name) || !name_buf.push('.') || !str_append_span(name_buf, p.name)) {
                        return PRISM_ERR_NOMEM;
                    }
                    if (!clip_sig(p.sig_line, sig_buf)) return PRISM_ERR_NOMEM;
                    if (!add_ev(ByteSpan{name_buf.data, name_buf.len}, p.kind, p.s1, p.e1,
                                ByteSpan{sig_buf.data, sig_buf.len}, explicit_band)) {
                        return PRISM_ERR_NOMEM;
                    }
                }
                if (end > floor) floor = end;
                i = (i + 1u > end) ? (i + 1u) : end;
                continue;
            }
        }

        if (!add_ev(name, kind, start, end, ByteSpan{sig_buf.data, sig_buf.len}, ev_band)) return PRISM_ERR_NOMEM;
        if (end > floor) floor = end;
        i = (i + 1u > end) ? (i + 1u) : end;
    }

    if (b.evs.len == 0u) {
        for (size_t k = 0u; k < lines.len; ++k) {
            ByteSpan tr = trim_py_space(line_at(src, lines, k));
            if (tr.len > 0u) {
                if (!clip_sig(tr, sig_buf)) return PRISM_ERR_NOMEM;
                if (!add_ev(prism::ds::cspan("__script__"), "block", 1u, static_cast<uint32_t>(lines.len),
                            ByteSpan{sig_buf.data, sig_buf.len}, explicit_band)) {
                    return PRISM_ERR_NOMEM;
                }
                break;
            }
        }
    }
    return PRISM_OK;
}

// ================================================================
// 7. C++20 / C / CUDA extractor (extract_cpp_skeleton)
// ================================================================

enum CppTokKind : uint8_t {
    CPP_TOK_COMMENT = 0u,
    CPP_TOK_PREPROC = 1u,
    CPP_TOK_STRING  = 2u,
    CPP_TOK_IDENT   = 3u,
    CPP_TOK_NUMBER  = 4u,
    CPP_TOK_PUNCT   = 5u,
};

struct CppTok {
    uint32_t off;
    uint32_t len;
    uint32_t start_line;
    uint32_t end_line;
    uint8_t kind;
};

inline ByteSpan cpp_tok_text(ByteSpan norm, const CppTok& t) noexcept {
    return ByteSpan{t.len ? (norm.ptr + t.off) : nullptr, t.len};
}

inline bool cpp_tok_eq(ByteSpan norm, const CppTok& t, const char* s) noexcept {
    return span_eq_cstr(cpp_tok_text(norm, t), s);
}

inline bool cpp_is_caps_macro(ByteSpan s) noexcept {
    if (s.len < 3u) return false;
    uint8_t c0 = s.ptr[0];
    if (!((c0 >= 'A' && c0 <= 'Z') || c0 == '_')) return false;
    for (size_t i = 1u; i < s.len; ++i) {
        uint8_t c = s.ptr[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_')) return false;
    }
    return true;
}

inline bool cpp_is_under_attr(ByteSpan s) noexcept {
    if (s.len < 3u || s.ptr[0] != '_' || !prism::ds::is_ascii_alpha(s.ptr[1]) || s.ptr[s.len - 1u] != '_') {
        return false;
    }
    for (size_t i = 2u; i < s.len - 1u; ++i) {
        uint8_t c = s.ptr[i];
        if (c == '_') {
            if (s.ptr[i + 1u] == '_') return false;
        } else if (!prism::ds::is_ascii_alnum(c)) {
            return false;
        }
    }
    return true;
}

inline bool cpp_is_dunder_non_attr(ByteSpan s) noexcept {
    static constexpr const char* kList[] = {
        "__attribute__", "__declspec", "__asm__", "__asm", "__typeof__", "__typeof", "__extension__",
        "__int8", "__int16", "__int32", "__int64", "__int128", "__inline", "__inline__", "__restrict",
        "__restrict__", "__const", "__const__", "__volatile__", "__signed__", "__alignof__",
        "__builtin_va_list", "__func__", "__FUNCTION__",
    };
    for (const char* k : kList) {
        if (span_eq_cstr(s, k)) return true;
    }
    return false;
}

inline bool cpp_is_attr_macro(ByteSpan s) noexcept {
    if (s.starts_with("__", 2u)) return !cpp_is_dunder_non_attr(s);
    return cpp_is_under_attr(s);
}

inline bool cpp_is_attr_kw(ByteSpan s) noexcept {
    static constexpr const char* kList[] = {
        "alignas", "__attribute__", "__declspec", "__launch_bounds__", "decltype", "noexcept", "sizeof", "alignof"
    };
    for (const char* k : kList) {
        if (span_eq_cstr(s, k)) return true;
    }
    return false;
}

inline bool cpp_is_qual_kw(ByteSpan s) noexcept {
    static constexpr const char* kList[] = {
        "const", "volatile", "noexcept", "override", "final", "mutable", "throw"
    };
    for (const char* k : kList) {
        if (span_eq_cstr(s, k)) return true;
    }
    return false;
}

inline bool cpp_is_non_func_name(ByteSpan s) noexcept {
    static constexpr const char* kList[] = {
        "if", "else", "for", "while", "switch", "catch", "return", "sizeof",
        "alignof", "alignas", "decltype", "noexcept", "static_assert", "_Static_assert",
        "requires", "__attribute__", "__declspec", "delete", "new"
    };
    for (const char* k : kList) {
        if (span_eq_cstr(s, k)) return true;
    }
    return false;
}

inline bool cpp_ends_with_ci(ByteSpan s, const char* suf_lower) noexcept {
    size_t slen = prism::rt::c_strlen(suf_lower);
    if (s.len < slen) return false;
    // Compare suffix bytes with ASCII lowercase (checking if U+212A/U+0130 could match; our suffixes are ASCII without k/i collisions except _begin, _namespace, _push -> i!)
    // Actually walk exact lowercase for trailing ASCII + U+0130/U+212A!
    // Fast path: pure ASCII suffix
    const uint8_t* tail = s.ptr + (s.len - slen);
    bool all_ascii = true;
    for (size_t i = 0u; i < slen; ++i) {
        if (tail[i] >= 0x80u) { all_ascii = false; break; }
    }
    if (all_ascii) {
        for (size_t i = 0u; i < slen; ++i) {
            if (prism::ds::ascii_lower(tail[i]) != static_cast<uint8_t>(suf_lower[i])) return false;
        }
        return true;
    }
    return false;
}

inline bool cpp_tokenize(
    ByteSpan norm,
    Buf<CppTok>& code_toks,
    Buf<CppTok>& comments,
    UniCheck& uc
) noexcept {
    code_toks.clear();
    comments.clear();
    if (norm.len == 0u) return true;
    if (norm.len > 0xFFFFFFFFu) return false;

    size_t thint = norm.len / 16u + 16u;
    if (thint > 16384u) thint = 16384u;
    if (!code_toks.reserve(thint)) return false;

    const uint8_t* s = norm.ptr;
    const size_t n = norm.len;
    size_t pos = 0u;
    uint32_t line = 1u;
    bool at_line_start = true;

    static constexpr const char* kMultiPunct[21] = {
        "...", "::", "->*", "->", "<=>", "<=", ">=", "==", "!=",
        "&&", "||", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "++", "--"
    };

    while (pos < n) {
        const uint8_t ch = s[pos];
        if (ch == ' ' || ch == '\t' || ch == '\r' || ch == '\v' || ch == '\f' || ch == '\n') {
            if (ch == '\n') {
                ++line;
                at_line_start = true;
            }
            ++pos;
            continue;
        }

        // Line comment //
        if (ch == '/' && pos + 1u < n && s[pos + 1u] == '/') {
            const size_t start_pos = pos;
            const uint32_t start_line = line;
            pos += 2u;
            while (pos < n) {
                if (s[pos] == '\n') {
                    if (pos > start_pos &&
                        (s[pos - 1u] == '\\' || (pos >= 2u && s[pos - 1u] == '\r' && s[pos - 2u] == '\\'))) {
                        ++line;
                        ++pos;
                        continue;
                    }
                    break;
                }
                ++pos;
            }
            if (!comments.push(CppTok{static_cast<uint32_t>(start_pos), static_cast<uint32_t>(pos - start_pos),
                                      start_line, line, CPP_TOK_COMMENT})) {
                return false;
            }
            continue;
        }

        // Block comment /* ... */
        if (ch == '/' && pos + 1u < n && s[pos + 1u] == '*') {
            const size_t start_pos = pos;
            const uint32_t start_line = line;
            size_t end_pos = find_bytes(norm, "*/", 2u, pos + 2u);
            end_pos = (end_pos == static_cast<size_t>(-1)) ? n : (end_pos + 2u);
            for (size_t k = start_pos; k < end_pos; ++k) if (s[k] == '\n') ++line;
            if (!comments.push(CppTok{static_cast<uint32_t>(start_pos), static_cast<uint32_t>(end_pos - start_pos),
                                      start_line, line, CPP_TOK_COMMENT})) {
                return false;
            }
            pos = end_pos;
            continue;
        }

        // Preprocessor directive at start of line
        if (ch == '#' && at_line_start) {
            const size_t start_pos = pos;
            const uint32_t start_line = line;
            ++pos;
            while (pos < n) {
                uint8_t c2 = s[pos];
                if (c2 == '/' && pos + 1u < n && s[pos + 1u] == '*') {
                    size_t end_c = find_bytes(norm, "*/", 2u, pos + 2u);
                    end_c = (end_c == static_cast<size_t>(-1)) ? n : (end_c + 2u);
                    for (size_t k = pos; k < end_c; ++k) if (s[k] == '\n') ++line;
                    pos = end_c;
                    continue;
                }
                if (c2 == '\n') {
                    if (s[pos - 1u] == '\\' || (pos >= 2u && s[pos - 1u] == '\r' && s[pos - 2u] == '\\')) {
                        ++line;
                        ++pos;
                        continue;
                    }
                    break;
                }
                ++pos;
            }
            if (!code_toks.push(CppTok{static_cast<uint32_t>(start_pos), static_cast<uint32_t>(pos - start_pos),
                                       start_line, line, CPP_TOK_PREPROC})) {
                return false;
            }
            at_line_start = false;
            continue;
        }

        // String / raw-string prefixes
        size_t str_prefix_len = 0u;
        bool is_raw = false;
        if (ch == 'R' && pos + 1u < n && s[pos + 1u] == '"') {
            str_prefix_len = 1u;
            is_raw = true;
        } else if (ch == 'u' || ch == 'U' || ch == 'L') {
            if (ch == 'u' && pos + 1u < n && s[pos + 1u] == '8') {
                if (pos + 2u < n && (s[pos + 2u] == '"' || s[pos + 2u] == '\'')) {
                    str_prefix_len = 2u;
                } else if (pos + 3u < n && s[pos + 2u] == 'R' && s[pos + 3u] == '"') {
                    str_prefix_len = 3u;
                    is_raw = true;
                }
            } else if (pos + 1u < n && (s[pos + 1u] == '"' || s[pos + 1u] == '\'')) {
                str_prefix_len = 1u;
            } else if (pos + 2u < n && s[pos + 1u] == 'R' && s[pos + 2u] == '"') {
                str_prefix_len = 2u;
                is_raw = true;
            }
        }

        // C++11 raw string R"delim(...)delim"
        if (is_raw) {
            const size_t start_pos = pos;
            const uint32_t start_line = line;
            const size_t q_pos = pos + str_prefix_len;
            size_t scan = q_pos + 1u;
            size_t cps = 0u;
            size_t open_paren = static_cast<size_t>(-1);
            bool bad_delim = false;
            while (scan < n && cps < 17u) {
                uint8_t c2 = s[scan];
                if (c2 == '(') { open_paren = scan; break; }
                if (c2 == ' ' || c2 == '\t' || c2 == '\r' || c2 == '\n' || c2 == ')' || c2 == '\\') {
                    bad_delim = true;
                    break;
                }
                if (c2 < 0x80u) ++scan;
                else prism::ds::utf8_next(s, n, scan);
                ++cps;
            }
            if (!bad_delim && open_paren != static_cast<size_t>(-1)) {
                const uint8_t* delim = s + q_pos + 1u;
                const size_t dlen = open_paren - (q_pos + 1u);
                size_t close_pos = static_cast<size_t>(-1);
                size_t sp = open_paren + 1u;
                while (sp + dlen + 1u < n) {
                    if (s[sp] == ')' &&
                        (dlen == 0u || prism::rt::mem_cmp(s + sp + 1u, delim, dlen) == 0) &&
                        s[sp + 1u + dlen] == '"') {
                        close_pos = sp;
                        break;
                    }
                    ++sp;
                }
                size_t end_pos = (close_pos == static_cast<size_t>(-1)) ? n : (close_pos + dlen + 2u);
                for (size_t k = start_pos; k < end_pos; ++k) if (s[k] == '\n') ++line;
                if (!code_toks.push(CppTok{static_cast<uint32_t>(start_pos), static_cast<uint32_t>(end_pos - start_pos),
                                           start_line, line, CPP_TOK_STRING})) {
                    return false;
                }
                pos = end_pos;
                at_line_start = false;
                continue;
            }
        }

        // Normal string or char literal
        if (str_prefix_len > 0u || ch == '"' || ch == '\'') {
            const size_t start_pos = pos;
            const uint32_t start_line = line;
            const size_t q_pos = pos + str_prefix_len;
            const uint8_t quote = s[q_pos];
            pos = q_pos + 1u;
            while (pos < n) {
                uint8_t c2 = s[pos];
                if (c2 == '\\' && pos + 1u < n) {
                    if (s[pos + 1u] == '\n') {
                        ++line;
                        pos += 2u;
                    } else if (s[pos + 1u] == '\r' && pos + 2u < n && s[pos + 2u] == '\n') {
                        ++line;
                        pos += 3u;
                    } else {
                        ++pos;
                        prism::ds::utf8_next(s, n, pos);
                    }
                    continue;
                }
                if (c2 == quote) { ++pos; break; }
                if (c2 == '\n') break;
                ++pos;
            }
            if (!code_toks.push(CppTok{static_cast<uint32_t>(start_pos), static_cast<uint32_t>(pos - start_pos),
                                       start_line, line, CPP_TOK_STRING})) {
                return false;
            }
            at_line_start = false;
            continue;
        }

        // Numeric literal
        if ((ch >= '0' && ch <= '9') || (ch == '.' && pos + 1u < n && s[pos + 1u] >= '0' && s[pos + 1u] <= '9')) {
            size_t end_num = pos;
            bool matched_hex_bin = false;
            if (ch == '0' && pos + 2u < n && (s[pos + 1u] == 'x' || s[pos + 1u] == 'X' || s[pos + 1u] == 'b' || s[pos + 1u] == 'B')) {
                size_t q = pos + 2u;
                while (q < n && (is_hex_digit(s[q]) || s[q] == '\'')) ++q;
                if (q > pos + 2u) {
                    while (q < n && is_ascii_id_cont(s[q])) ++q;
                    end_num = q;
                    matched_hex_bin = true;
                }
            }
            if (!matched_hex_bin) {
                auto scan_dec_sep = [&](size_t& q) noexcept {
                    while (q < n) {
                        if (s[q] < 0x80u) {
                            if (prism::ds::is_ascii_digit(s[q]) || s[q] == '\'') ++q;
                            else break;
                        } else {
                            size_t nxt = q;
                            bool d = uc.is_decimal(prism::ds::utf8_next(s, n, nxt));
                            if (uc.unsupported) return;
                            if (d) q = nxt;
                            else break;
                        }
                    }
                };
                size_t q = pos;
                if (ch == '.') {
                    ++q; // followed by ASCII digit
                    ++q;
                    scan_dec_sep(q);
                    if (uc.unsupported) return true;
                } else {
                    ++q;
                    scan_dec_sep(q);
                    if (uc.unsupported) return true;
                    if (q < n && s[q] == '.') {
                        ++q;
                        scan_dec_sep(q);
                        if (uc.unsupported) return true;
                    }
                }
                if (q < n && (s[q] == 'e' || s[q] == 'E')) {
                    size_t eq = q + 1u;
                    if (eq < n && (s[eq] == '+' || s[eq] == '-')) ++eq;
                    size_t d0 = eq;
                    scan_dec_sep(eq);
                    if (uc.unsupported) return true;
                    if (eq > d0) q = eq;
                }
                while (q < n && is_ascii_id_cont(s[q])) ++q;
                end_num = q;
            }
            if (!code_toks.push(CppTok{static_cast<uint32_t>(pos), static_cast<uint32_t>(end_num - pos),
                                       line, line, CPP_TOK_NUMBER})) {
                return false;
            }
            pos = end_num;
            at_line_start = false;
            continue;
        }

        // Identifier (ASCII or Unicode letter)
        size_t cp_end = pos;
        uint32_t cp0 = (ch < 0x80u) ? (cp_end = pos + 1u, static_cast<uint32_t>(ch))
                                    : prism::ds::utf8_next(s, n, cp_end);
        bool id_start = (cp0 == '_') || uc.is_alpha(cp0);
        if (uc.unsupported) return true;
        if (id_start) {
            size_t j = cp_end;
            if (cp0 < 0x80u) {
                while (j < n && is_ascii_id_cont(s[j])) ++j;
            } else {
                while (j < n) {
                    if (s[j] < 0x80u) {
                        if (!is_ascii_id_cont(s[j])) break;
                        ++j;
                    } else {
                        size_t nxt = j;
                        uint32_t cp = prism::ds::utf8_next(s, n, nxt);
                        if (!uc.is_alnum(cp)) {
                            if (uc.unsupported) return true;
                            break;
                        }
                        j = nxt;
                    }
                }
            }
            if (!code_toks.push(CppTok{static_cast<uint32_t>(pos), static_cast<uint32_t>(j - pos),
                                       line, line, CPP_TOK_IDENT})) {
                return false;
            }
            pos = j;
            at_line_start = false;
            continue;
        }

        // Punctuation / operators
        size_t mlen = cp_end - pos;
        if (cp0 < 0x80u) {
            for (const char* op : kMultiPunct) {
                size_t ol = prism::rt::c_strlen(op);
                if (pos + ol <= n && prism::rt::mem_cmp(s + pos, op, ol) == 0) {
                    mlen = ol;
                    break;
                }
            }
        }
        if (!code_toks.push(CppTok{static_cast<uint32_t>(pos), static_cast<uint32_t>(mlen),
                                   line, line, CPP_TOK_PUNCT})) {
            return false;
        }
        pos += mlen;
        at_line_start = false;
    }
    return true;
}

inline ByteSpan cpp_clean_comment_line(ByteSpan text) noexcept {
    static constexpr const char* kPfxs[7] = {"///", "//!", "//", "/**", "/*", "*/", "*"};
    static constexpr size_t kPLens[7] = {3u, 3u, 2u, 3u, 2u, 2u, 1u};
    size_t pos = 0u;
    while (pos <= text.len) {
        size_t e = pos;
        while (e < text.len && text.ptr[e] != '\n' && text.ptr[e] != '\r') ++e;
        ByteSpan s = trim_py_space(ByteSpan{text.ptr + pos, e - pos});
        for (int p = 0; p < 7; ++p) {
            if (s.starts_with(kPfxs[p], kPLens[p])) {
                s = trim_py_space(ByteSpan{s.ptr + kPLens[p], s.len - kPLens[p]});
            }
        }
        if (s.ends_with("*/", 2u)) s = trim_py_space(ByteSpan{s.ptr, s.len - 2u});
        if (s.len > 0u) {
            bool all_sep = true;
            for (size_t k = 0u; k < s.len; ++k) {
                uint8_t b = s.ptr[k];
                if (!(b == '-' || b == '=' || b == '*' || b == '/' || b == '_')) { all_sep = false; break; }
            }
            if (!all_sep) return s;
        }
        if (e >= text.len) break;
        if (text.ptr[e] == '\r' && e + 1u < text.len && text.ptr[e + 1u] == '\n') pos = e + 2u;
        else pos = e + 1u;
    }
    return ByteSpan{nullptr, 0};
}

inline ByteSpan cpp_preproc_kind(ByteSpan norm, const CppTok& tok) noexcept {
    ByteSpan t = cpp_tok_text(norm, tok);
    if (t.len == 0u || t.ptr[0] != '#') return ByteSpan{nullptr, 0};
    size_t p = skip_py_ws(t, 1u);
    if (p >= t.len || !is_ascii_id_start(t.ptr[p])) return ByteSpan{nullptr, 0};
    size_t j = p + 1u;
    while (j < t.len && is_ascii_id_cont(t.ptr[j])) ++j;
    return ByteSpan{t.ptr + p, j - p};
}

inline ByteSpan py_first_splitlines_line(ByteSpan s) noexcept {
    size_t i = 0u;
    while (i < s.len) {
        uint8_t c = s.ptr[i];
        if (c == '\n' || c == '\r' || c == 0x0Bu || c == 0x0Cu || (c >= 0x1Cu && c <= 0x1Eu)) break;
        if (c == 0xC2u && i + 1u < s.len && s.ptr[i + 1u] == 0x85u) break;
        if (c == 0xE2u && i + 2u < s.len && s.ptr[i + 1u] == 0x80u &&
            (s.ptr[i + 2u] == 0xA8u || s.ptr[i + 2u] == 0xA9u)) break;
        ++i;
    }
    return ByteSpan{s.ptr, i};
}

inline bool cpp_is_if_zero(ByteSpan norm, const CppTok& tok) noexcept {
    if (tok.kind != CPP_TOK_PREPROC) return false;
    ByteSpan fl = trim_py_space(py_first_splitlines_line(cpp_tok_text(norm, tok)));
    // Matches r"^#\s*if\s+\(?\s*0\s*\)?\s*(?://.*|/\*.*\*/)?$"
    if (fl.len == 0u || fl.ptr[0] != '#') return false;
    size_t p = skip_py_ws(fl, 1u);
    if (fl.len - p < 2u || prism::rt::mem_cmp(fl.ptr + p, "if", 2u) != 0) return false;
    size_t q = skip_py_ws(fl, p + 2u);
    if (q == p + 2u) return false;
    p = q;
    if (p < fl.len && fl.ptr[p] == '(') p = skip_py_ws(fl, p + 1u);
    if (p >= fl.len || fl.ptr[p] != '0') return false;
    p = skip_py_ws(fl, p + 1u);
    if (p < fl.len && fl.ptr[p] == ')') p = skip_py_ws(fl, p + 1u);
    if (p == fl.len) return true;
    ByteSpan rem{fl.ptr + p, fl.len - p};
    if (rem.starts_with("//", 2u)) return true;
    if (rem.len >= 4u && rem.starts_with("/*", 2u) && rem.ends_with("*/", 2u)) return true;
    return false;
}

inline size_t cpp_match_balanced(
    ByteSpan norm,
    const Buf<CppTok>& toks,
    size_t idx,
    uint8_t open_ch,
    uint8_t close_ch,
    size_t limit
) noexcept {
    int32_t depth = 0;
    int32_t pp_nested = 0;
    size_t k = idx;
    while (k < limit) {
        const CppTok& t = toks.data[k];
        if (t.kind == CPP_TOK_PREPROC) {
            ByteSpan pk = cpp_preproc_kind(norm, t);
            if (span_eq_cstr(pk, "if") && cpp_is_if_zero(norm, t)) {
                int32_t skip_d = 1;
                ++k;
                while (k < limit && skip_d > 0) {
                    if (toks.data[k].kind == CPP_TOK_PREPROC) {
                        ByteSpan spk = cpp_preproc_kind(norm, toks.data[k]);
                        if (span_eq_cstr(spk, "if") || span_eq_cstr(spk, "ifdef") || span_eq_cstr(spk, "ifndef")) ++skip_d;
                        else if (span_eq_cstr(spk, "endif")) --skip_d;
                        else if ((span_eq_cstr(spk, "else") || span_eq_cstr(spk, "elif")) && skip_d == 1) {
                            ++pp_nested;
                            ++k;
                            break;
                        }
                    }
                    ++k;
                }
                continue;
            }
            if (span_eq_cstr(pk, "if") || span_eq_cstr(pk, "ifdef") || span_eq_cstr(pk, "ifndef")) {
                ++pp_nested;
            } else if (span_eq_cstr(pk, "endif")) {
                if (pp_nested > 0) --pp_nested;
            } else if ((span_eq_cstr(pk, "else") || span_eq_cstr(pk, "elif")) && pp_nested == 0 && depth > 0) {
                int32_t skip_d = 1;
                ++k;
                while (k < limit && skip_d > 0) {
                    if (toks.data[k].kind == CPP_TOK_PREPROC) {
                        ByteSpan spk = cpp_preproc_kind(norm, toks.data[k]);
                        if (span_eq_cstr(spk, "if") || span_eq_cstr(spk, "ifdef") || span_eq_cstr(spk, "ifndef")) ++skip_d;
                        else if (span_eq_cstr(spk, "endif")) --skip_d;
                    }
                    ++k;
                }
                continue;
            }
            ++k;
            continue;
        }
        if (t.len == 1u) {
            uint8_t c = norm.ptr[t.off];
            if (c == open_ch) ++depth;
            else if (c == close_ch) {
                --depth;
                if (depth <= 0) return k;
            }
        }
        ++k;
    }
    return limit - 1u;
}

inline size_t cpp_skip_angles(
    ByteSpan norm,
    const Buf<CppTok>& toks,
    size_t idx,
    size_t limit,
    bool allow_braces = false
) noexcept {
    int32_t depth = 0;
    size_t k = idx;
    while (k < limit) {
        const CppTok& t = toks.data[k];
        if (t.kind == CPP_TOK_PREPROC) { ++k; continue; }
        if (t.len == 1u) {
            uint8_t c = norm.ptr[t.off];
            if (c == '(') { k = cpp_match_balanced(norm, toks, k, '(', ')', limit) + 1u; continue; }
            if (c == '[') { k = cpp_match_balanced(norm, toks, k, '[', ']', limit) + 1u; continue; }
            if (allow_braces && c == '{' && depth > 0) {
                size_t close_b = cpp_match_balanced(norm, toks, k, '{', '}', limit);
                if (close_b < limit) {
                    bool has_semi = false;
                    for (size_t j = k + 1u; j < close_b; ++j) {
                        if (toks.data[j].len == 1u && norm.ptr[toks.data[j].off] == ';') { has_semi = true; break; }
                    }
                    if (!has_semi) { k = close_b + 1u; continue; }
                }
            }
            if (c == '<') { ++depth; }
            else if (c == '>') { --depth; if (depth <= 0) return k; }
            else if ((c == ';' || c == '{' || c == '}') && depth > 0) { return idx; }
        }
        ++k;
    }
    return limit - 1u;
}

inline size_t cpp_skip_attributes(ByteSpan norm, const Buf<CppTok>& toks, size_t idx, size_t limit) noexcept {
    size_t k = idx;
    while (k < limit) {
        const CppTok& t = toks.data[k];
        if (t.kind == CPP_TOK_PREPROC) break;
        if (t.len == 1u && norm.ptr[t.off] == '[' && k + 1u < limit &&
            toks.data[k + 1u].len == 1u && norm.ptr[toks.data[k + 1u].off] == '[') {
            k = cpp_match_balanced(norm, toks, k, '[', ']', limit) + 1u;
            continue;
        }
        if (t.kind == CPP_TOK_IDENT && k + 1u < limit &&
            toks.data[k + 1u].len == 1u && norm.ptr[toks.data[k + 1u].off] == '(') {
            ByteSpan ts = cpp_tok_text(norm, t);
            if (span_eq_cstr(ts, "alignas") || span_eq_cstr(ts, "__attribute__") ||
                span_eq_cstr(ts, "__declspec") || span_eq_cstr(ts, "__launch_bounds__")) {
                k = cpp_match_balanced(norm, toks, k + 1u, '(', ')', limit) + 1u;
                continue;
            }
        }
        break;
    }
    return k;
}

inline int64_t cpp_leading_dunder_attr_end(ByteSpan norm, const Buf<CppTok>& toks, size_t idx, size_t limit) noexcept {
    const CppTok& tok = toks.data[idx];
    if (tok.kind != CPP_TOK_IDENT || !cpp_is_attr_macro(cpp_tok_text(norm, tok))) return -1;
    if (!(idx + 1u < limit && toks.data[idx + 1u].len == 1u && norm.ptr[toks.data[idx + 1u].off] == '(')) return -1;
    size_t close = cpp_match_balanced(norm, toks, idx + 1u, '(', ')', limit);
    size_t j = close + 1u;
    while (j < limit) {
        const CppTok& t = toks.data[j];
        if (t.kind == CPP_TOK_PREPROC || (t.kind == CPP_TOK_IDENT && cpp_is_qual_kw(cpp_tok_text(norm, t)))) {
            ++j;
            continue;
        }
        if (t.kind == CPP_TOK_IDENT && cpp_is_attr_macro(cpp_tok_text(norm, t))) {
            ++j;
            if (j < limit && toks.data[j].len == 1u && norm.ptr[toks.data[j].off] == '(') {
                j = cpp_match_balanced(norm, toks, j, '(', ')', limit) + 1u;
            }
            continue;
        }
        return (t.kind == CPP_TOK_IDENT) ? static_cast<int64_t>(close + 1u) : -1;
    }
    return -1;
}

inline size_t cpp_skip_requires_clause(ByteSpan norm, const Buf<CppTok>& toks, size_t idx, size_t limit) noexcept {
    size_t k = idx + 1u;
    while (k < limit) {
        const CppTok& t = toks.data[k];
        if (t.kind == CPP_TOK_PREPROC) { ++k; continue; }
        if (t.kind == CPP_TOK_IDENT && cpp_tok_eq(norm, t, "requires")) {
            ++k;
            if (k < limit && toks.data[k].len == 1u && norm.ptr[toks.data[k].off] == '(') {
                k = cpp_match_balanced(norm, toks, k, '(', ')', limit) + 1u;
            }
            if (k < limit && toks.data[k].len == 1u && norm.ptr[toks.data[k].off] == '{') {
                k = cpp_match_balanced(norm, toks, k, '{', '}', limit) + 1u;
            }
        } else if (t.len == 1u && norm.ptr[t.off] == '(') {
            k = cpp_match_balanced(norm, toks, k, '(', ')', limit) + 1u;
        } else if (t.len == 1u && norm.ptr[t.off] == '!') {
            ++k;
            continue;
        } else if (t.kind == CPP_TOK_IDENT) {
            ++k;
            while (k < limit) {
                if (cpp_tok_eq(norm, toks.data[k], "::") && k + 1u < limit && toks.data[k + 1u].kind == CPP_TOK_IDENT) {
                    k += 2u;
                } else if (toks.data[k].len == 1u && norm.ptr[toks.data[k].off] == '<') {
                    k = cpp_skip_angles(norm, toks, k, limit) + 1u;
                } else {
                    break;
                }
            }
        } else {
            break;
        }
        if (k < limit && (cpp_tok_eq(norm, toks.data[k], "&&") || cpp_tok_eq(norm, toks.data[k], "||"))) {
            ++k;
            continue;
        }
        break;
    }
    return k;
}

inline size_t cpp_match_preproc_if_end(ByteSpan norm, const Buf<CppTok>& toks, size_t idx, size_t limit) noexcept {
    int32_t depth = 0;
    for (size_t k = idx; k < limit; ++k) {
        if (toks.data[k].kind != CPP_TOK_PREPROC) continue;
        ByteSpan d = cpp_preproc_kind(norm, toks.data[k]);
        if (span_eq_cstr(d, "if") || span_eq_cstr(d, "ifdef") || span_eq_cstr(d, "ifndef")) ++depth;
        else if (span_eq_cstr(d, "endif")) {
            --depth;
            if (depth <= 0) return k;
        }
    }
    return limit - 1u;
}

inline bool cpp_is_include_only_if(ByteSpan norm, const Buf<CppTok>& toks, size_t idx, size_t endif_idx) noexcept {
    bool has_inc = false;
    for (size_t k = idx + 1u; k < endif_idx; ++k) {
        if (toks.data[k].kind != CPP_TOK_PREPROC) return false;
        ByteSpan d = cpp_preproc_kind(norm, toks.data[k]);
        if (span_eq_cstr(d, "include")) has_inc = true;
        else if (!span_eq_cstr(d, "if") && !span_eq_cstr(d, "ifdef") && !span_eq_cstr(d, "ifndef") &&
                 !span_eq_cstr(d, "elif") && !span_eq_cstr(d, "else") && !span_eq_cstr(d, "endif")) {
            return false;
        }
    }
    return has_inc;
}

inline bool cpp_match_include_hdr(ByteSpan text, ByteSpan* out_hdr) noexcept {
    // Matches r'^#\s*include\s*[<"]([^>"]+)[>"]'
    if (text.len == 0u || text.ptr[0] != '#') return false;
    size_t p = skip_py_ws(text, 1u);
    if (text.len - p < 7u || prism::rt::mem_cmp(text.ptr + p, "include", 7u) != 0) return false;
    p = skip_py_ws(text, p + 7u);
    if (p >= text.len || !(text.ptr[p] == '<' || text.ptr[p] == '"')) return false;
    size_t q = p + 1u;
    while (q < text.len && text.ptr[q] != '>' && text.ptr[q] != '"') ++q;
    if (q < text.len && q > p + 1u) {
        *out_hdr = ByteSpan{text.ptr + p + 1u, q - (p + 1u)};
        return true;
    }
    return false;
}

inline bool cpp_match_define_first(ByteSpan fl, ByteSpan* out_name, ByteSpan* out_body) noexcept {
    // Matches r"^#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)(.*)"
    if (fl.len == 0u || fl.ptr[0] != '#') return false;
    size_t p = skip_py_ws(fl, 1u);
    if (fl.len - p < 6u || prism::rt::mem_cmp(fl.ptr + p, "define", 6u) != 0) return false;
    size_t q = skip_py_ws(fl, p + 6u);
    if (q == p + 6u || q >= fl.len || !is_ascii_id_start(fl.ptr[q])) return false;
    size_t j = q + 1u;
    while (j < fl.len && is_ascii_id_cont(fl.ptr[j])) ++j;
    *out_name = ByteSpan{fl.ptr + q, j - q};
    *out_body = ByteSpan{fl.ptr + j, fl.len - j};
    return true;
}

inline bool cpp_match_ifndef(ByteSpan text, UniCheck& uc, ByteSpan* out_name) noexcept {
    // Matches r"^#\s*ifndef\s+([A-Za-z_][A-Za-z0-9_]*)\b"
    if (text.len == 0u || text.ptr[0] != '#') return false;
    size_t p = skip_py_ws(text, 1u);
    if (text.len - p < 6u || prism::rt::mem_cmp(text.ptr + p, "ifndef", 6u) != 0) return false;
    size_t q = skip_py_ws(text, p + 6u);
    if (q == p + 6u || q >= text.len || !is_ascii_id_start(text.ptr[q])) return false;
    size_t j = q + 1u;
    while (j < text.len && is_ascii_id_cont(text.ptr[j])) ++j;
    if (j < text.len) {
        size_t tmp = j;
        bool w = uc.is_word(prism::ds::utf8_next(text.ptr, text.len, tmp));
        if (uc.unsupported || w) return false;
    }
    *out_name = ByteSpan{text.ptr + q, j - q};
    return true;
}

inline bool cpp_sig_text(
    ByteSpan src,
    const Buf<LineSpan>& lines,
    uint32_t start_line,
    uint32_t end_line,
    ByteSpan doc,
    Buf<uint8_t>& out
) noexcept {
    Buf<uint8_t> raw;
    size_t lo = start_line > 0u ? static_cast<size_t>(start_line - 1u) : 0u;
    size_t hi = end_line < lines.len ? static_cast<size_t>(end_line) : lines.len;
    for (size_t k = lo; k < hi; ++k) {
        ByteSpan tr = trim_py_space(line_at(src, lines, k));
        if (tr.len == 0u) continue;
        if (raw.len > 0u && !raw.push(' ')) return false;
        if (!str_append_span(raw, tr)) return false;
    }
    // Single left-to-right pass replacing "( " with "("
    Buf<uint8_t> rep;
    if (!rep.reserve(raw.len)) return false;
    for (size_t i = 0u; i < raw.len; ++i) {
        if (raw.data[i] == '(' && i + 1u < raw.len && raw.data[i + 1u] == ' ') {
            if (!rep.push('(')) return false;
            ++i;
        } else {
            if (!rep.push(raw.data[i])) return false;
        }
    }
    ByteSpan cur{rep.data, rep.len};
    size_t bpos = find_byte(cur, '{', 0u);
    if (bpos != static_cast<size_t>(-1) && bpos > 0u) {
        bool is_empty_brace = (bpos + 1u < cur.len && cur.ptr[bpos + 1u] == '}');
        ByteSpan before_b = rtrim_py_space(ByteSpan{cur.ptr, bpos});
        bool ends_eq = (before_b.len > 0u && before_b.ptr[before_b.len - 1u] == '=');
        if (!is_empty_brace && !ends_eq) {
            cur = before_b;
        }
    }
    while (cur.len > 0u && cur.ptr[cur.len - 1u] == ';') --cur.len;
    cur = trim_py_space(cur);

    if (doc.len > 0u && prism::ds::utf8_codepoint_len(cur.ptr, cur.len) < 72u) {
        raw.clear();
        if (!str_append_span(raw, cur) || !str_append_cstr(raw, "  // ") || !str_append_span(raw, doc)) return false;
        return clip_sig(ByteSpan{raw.data, raw.len}, out);
    }
    return clip_sig(cur, out);
}

inline bool cpp_skip_operator_name(
    ByteSpan norm,
    const Buf<CppTok>& toks,
    size_t op_idx,
    size_t limit,
    Buf<uint8_t>& out_name,
    size_t* out_next
) noexcept {
    out_name.clear();
    size_t k = op_idx + 1u;
    if (k >= limit) {
        *out_next = k;
        return str_append_cstr(out_name, "operator");
    }
    if (cpp_tok_eq(norm, toks.data[k], "(") && k + 1u < limit && cpp_tok_eq(norm, toks.data[k + 1u], ")")) {
        *out_next = k + 2u;
        return str_append_cstr(out_name, "operator()");
    }
    if (cpp_tok_eq(norm, toks.data[k], "[") && k + 1u < limit && cpp_tok_eq(norm, toks.data[k + 1u], "]")) {
        *out_next = k + 2u;
        return str_append_cstr(out_name, "operator[]");
    }
    if (toks.data[k].kind == CPP_TOK_IDENT && (cpp_tok_eq(norm, toks.data[k], "new") || cpp_tok_eq(norm, toks.data[k], "delete"))) {
        ByteSpan kw = cpp_tok_text(norm, toks.data[k]);
        ++k;
        bool arr = false;
        if (k + 1u < limit && cpp_tok_eq(norm, toks.data[k], "[") && cpp_tok_eq(norm, toks.data[k + 1u], "]")) {
            arr = true;
            k += 2u;
        }
        *out_next = k;
        if (!str_append_cstr(out_name, "operator_") || !str_append_span(out_name, kw)) return false;
        if (arr && !str_append_cstr(out_name, "[]")) return false;
        return true;
    }
    if (toks.data[k].kind == CPP_TOK_PUNCT) {
        ByteSpan p0 = cpp_tok_text(norm, toks.data[k]);
        if (!str_append_cstr(out_name, "operator") || !str_append_span(out_name, p0)) return false;
        ++k;
        if (p0.len == 1u && (p0.ptr[0] == '<' || p0.ptr[0] == '>') && k < limit &&
            toks.data[k].len == 1u && norm.ptr[toks.data[k].off] == p0.ptr[0]) {
            if (!out_name.push(p0.ptr[0])) return false;
            ++k;
            if (k < limit && toks.data[k].len == 1u && norm.ptr[toks.data[k].off] == '=') {
                if (!out_name.push('=')) return false;
                ++k;
            }
        }
        *out_next = k;
        return true;
    }
    Buf<ByteSpan> conv;
    while (k < limit && !cpp_tok_eq(norm, toks.data[k], "(") &&
           !cpp_tok_eq(norm, toks.data[k], ";") && !cpp_tok_eq(norm, toks.data[k], "{")) {
        if (toks.data[k].kind == CPP_TOK_IDENT) {
            if (!conv.push(cpp_tok_text(norm, toks.data[k]))) return false;
        } else if (cpp_tok_eq(norm, toks.data[k], "<")) {
            k = cpp_skip_angles(norm, toks, k, limit);
        }
        ++k;
    }
    *out_next = k;
    if (!str_append_cstr(out_name, "operator_")) return false;
    if (conv.len == 0u) return str_append_cstr(out_name, "conv");
    size_t st = conv.len > 2u ? (conv.len - 2u) : 0u;
    for (size_t i = st; i < conv.len; ++i) {
        if (i > st && !out_name.push('_')) return false;
        if (!str_append_span(out_name, conv.data[i])) return false;
    }
    return true;
}

struct CppTagInfo {
    bool is_enum = false;
    const char* kw_str = ""; // "struct"|"class"|"union"|"enum"|"enum class"|"enum struct"
    int64_t open_b = -1;
    int64_t close_b = -1;
    size_t semi = 0u;
};

// Returns 1=matched, 0=not tag decl, -1=OOM
inline int cpp_try_tag_decl(
    ByteSpan norm,
    const Buf<CppTok>& toks,
    size_t cur,
    size_t limit,
    CppTagInfo* out_info,
    Buf<uint8_t>& out_name
) noexcept {
    out_name.clear();
    ByteSpan kw0 = cpp_tok_text(norm, toks.data[cur]);
    const char* kw_str = nullptr;
    bool is_enum = false;
    if (span_eq_cstr(kw0, "struct")) kw_str = "struct";
    else if (span_eq_cstr(kw0, "class")) kw_str = "class";
    else if (span_eq_cstr(kw0, "union")) kw_str = "union";
    else if (span_eq_cstr(kw0, "enum")) { kw_str = "enum"; is_enum = true; }
    else return 0;

    size_t k = cur + 1u;
    if (is_enum && k < limit) {
        if (cpp_tok_eq(norm, toks.data[k], "class")) { kw_str = "enum class"; ++k; }
        else if (cpp_tok_eq(norm, toks.data[k], "struct")) { kw_str = "enum struct"; ++k; }
    }
    k = cpp_skip_attributes(norm, toks, k, limit);

    Buf<ByteSpan> name_parts;
    bool has_dot = false;
    while (k < limit) {
        const CppTok& t = toks.data[k];
        if (t.kind == CPP_TOK_PREPROC) { ++k; continue; }
        if (t.len == 1u) {
            uint8_t c = norm.ptr[t.off];
            if (c == '{' || c == ';' || c == ':') break;
            if (c == '(' || c == '=' || c == '*' || c == '&' || c == '[') return 0;
            if (c == '<') { k = cpp_skip_angles(norm, toks, k, limit) + 1u; continue; }
        }
        if (t.kind == CPP_TOK_IDENT) {
            ByteSpan ts = cpp_tok_text(norm, t);
            if (cpp_is_caps_macro(ts) && k + 1u < limit &&
                toks.data[k + 1u].len == 1u && norm.ptr[toks.data[k + 1u].off] == '(') {
                k = cpp_match_balanced(norm, toks, k + 1u, '(', ')', limit) + 1u;
                continue;
            }
            if (!span_eq_cstr(ts, "final")) {
                if (!name_parts.push(ts)) return -1;
            }
            ++k;
            continue;
        }
        if (cpp_tok_eq(norm, t, "::")) {
            if (name_parts.len > 0u) {
                if (!name_parts.push(prism::ds::cspan("."))) return -1;
                has_dot = true;
            }
            ++k;
            continue;
        }
        return 0;
    }

    if (name_parts.len >= 2u && !has_dot) {
        if (!str_append_span(out_name, name_parts.data[name_parts.len - 1u])) return -1;
    } else {
        for (size_t i = 0u; i < name_parts.len; ++i) {
            if (!str_append_span(out_name, name_parts.data[i])) return -1;
        }
        while (out_name.len > 0u && out_name.data[out_name.len - 1u] == '.') --out_name.len;
        size_t lead = 0u;
        while (lead < out_name.len && out_name.data[lead] == '.') ++lead;
        if (lead > 0u) {
            size_t rem = out_name.len - lead;
            for (size_t i = 0u; i < rem; ++i) out_name.data[i] = out_name.data[lead + i];
            out_name.len = rem;
        }
    }

    // Skip base-class list / enum underlying type `: ...`
    if (k < limit && toks.data[k].len == 1u && norm.ptr[toks.data[k].off] == ':') {
        ++k;
        while (k < limit) {
            const CppTok& t = toks.data[k];
            if (t.kind == CPP_TOK_PREPROC) { ++k; continue; }
            if (t.len == 1u) {
                uint8_t c = norm.ptr[t.off];
                if (c == '{' || c == ';') break;
                if (c == '<') { k = cpp_skip_angles(norm, toks, k, limit) + 1u; continue; }
                if (c == '(') { k = cpp_match_balanced(norm, toks, k, '(', ')', limit) + 1u; continue; }
            }
            ++k;
        }
    }

    if (k >= limit) return 0;
    if (toks.data[k].len == 1u && norm.ptr[toks.data[k].off] == ';') {
        *out_info = CppTagInfo{is_enum, kw_str, -1, -1, k};
        return 1;
    }
    if (!(toks.data[k].len == 1u && norm.ptr[toks.data[k].off] == '{')) return 0;

    const size_t open_b = k;
    const size_t close_b = cpp_match_balanced(norm, toks, open_b, '{', '}', limit);
    size_t semi = close_b + 1u;
    while (semi < limit && !(toks.data[semi].len == 1u && norm.ptr[toks.data[semi].off] == ';')) {
        if (toks.data[semi].len == 1u && norm.ptr[toks.data[semi].off] == '{') {
            semi = cpp_match_balanced(norm, toks, semi, '{', '}', limit);
        } else if (toks.data[semi].len == 1u && norm.ptr[toks.data[semi].off] == '(') {
            semi = cpp_match_balanced(norm, toks, semi, '(', ')', limit);
        }
        ++semi;
    }
    if (semi >= limit) semi = close_b;
    *out_info = CppTagInfo{is_enum, kw_str, static_cast<int64_t>(open_b), static_cast<int64_t>(close_b), semi};
    return 1;
}

struct CppCtx {
    ByteSpan path;
    ByteSpan src;
    const Buf<LineSpan>& lines;
    ByteSpan norm;
    const Buf<CppTok>& code_toks;
    const Buf<CppTok>& comments;
    const Buf<uint32_t>& comment_by_end;
    int8_t default_band;
    int8_t type_band;
    ByteSpan guard_name;
    UniCheck& uc;
    PolyBuilder& b;
    bool unsupported = false;

    bool settle_fnptr_fields(size_t before_len, bool keep) noexcept {
        bool any_mine = false;
        for (size_t i = before_len; i < b.evs.len; ++i) {
            if (b.evs.data[i].is_fnptr) any_mine = true;
        }
        if (!any_mine) return false;
        if (!keep) {
            size_t dst = before_len;
            for (size_t i = before_len; i < b.evs.len; ++i) {
                if (b.evs.data[i].is_fnptr) {
                    b.seen.erase(b.str_of(b.evs.data[i].eid_off, b.evs.data[i].eid_len));
                } else {
                    if (dst != i) b.evs.data[dst] = b.evs.data[i];
                    ++dst;
                }
            }
            b.evs.len = dst;
            return false;
        }
        for (size_t i = before_len; i < b.evs.len; ++i) b.evs.data[i].is_fnptr = 0u;
        return true;
    }

    // Returns event index (>=0) or -1 on OOM
    int64_t add_ev(
        ByteSpan name,
        const char* kind,
        uint32_t start,
        uint32_t end,
        ByteSpan sig,
        int8_t ev_band,
        uint32_t cel = 0u
    ) noexcept {
        if (b.evs.len > 0u) {
            uint32_t prev_end = b.evs.data[b.evs.len - 1u].end_line;
            if (start <= prev_end) {
                if (end <= prev_end) return static_cast<int64_t>(b.evs.len - 1u);
                start = prev_end + 1u;
            }
        }
        Buf<uint8_t> eid;
        if (!b.make_unique_colon_eid(path, name, start, eid)) return -1;
        int8_t resolved_band = (ev_band >= 0) ? ev_band : default_band;
        if (!b.push_raw(ByteSpan{eid.data, eid.len}, prism::ds::cspan(kind), start, end, sig, resolved_band, cel)) {
            return -1;
        }
        return static_cast<int64_t>(b.evs.len - 1u);
    }

    bool attached_doc(uint32_t decl_line, uint32_t floor, uint32_t* out_s, ByteSpan* out_doc) noexcept {
        uint32_t s = decl_line;
        Buf<uint32_t> chunks;
        while (s > 1u && s - 1u > floor) {
            uint32_t cidx = (s - 1u < comment_by_end.len) ? comment_by_end.data[s - 1u] : PRISM_NONE_U32;
            if (cidx == PRISM_NONE_U32) break;
            const CppTok& c = comments.data[cidx];
            if (c.start_line <= floor) break;
            if (!chunks.push(cidx)) return false;
            s = c.start_line;
        }
        *out_s = s;
        *out_doc = ByteSpan{nullptr, 0};
        for (size_t i = chunks.len; i > 0u; --i) {
            ByteSpan cleaned = cpp_clean_comment_line(cpp_tok_text(norm, comments.data[chunks.data[i - 1u]]));
            if (cleaned.len > 0u) { *out_doc = cleaned; break; }
        }
        return true;
    }

    PrismStatus parse_scope(size_t lo, size_t hi, ByteSpan prefix, bool in_class, uint32_t floor, uint32_t depth) noexcept {
        if (depth > kMaxNestDepth) return PRISM_ERR_UNSUPPORTED;
        Buf<uint8_t> name_buf, sig_buf, tmp_buf, sub_pfx, op_buf, tag_name_buf, slug_buf;
        size_t idx = lo;

        auto pref_name = [&](ByteSpan n) noexcept -> bool {
            name_buf.clear();
            return str_append_span(name_buf, prefix) && str_append_span(name_buf, n);
        };

        while (idx < hi) {
            const CppTok& t = code_toks.data[idx];
            ByteSpan ttxt = cpp_tok_text(norm, t);

            // Stray semicolons
            if (t.len == 1u && ttxt.ptr[0] == ';') { ++idx; continue; }

            // Class access specifiers: public: / protected: / private:
            if (in_class && t.kind == CPP_TOK_IDENT &&
                (span_eq_cstr(ttxt, "public") || span_eq_cstr(ttxt, "protected") || span_eq_cstr(ttxt, "private")) &&
                idx + 1u < hi && code_toks.data[idx + 1u].len == 1u && norm.ptr[code_toks.data[idx + 1u].off] == ':') {
                idx += 2u;
                continue;
            }

            // Preprocessor directives
            if (t.kind == CPP_TOK_PREPROC) {
                ByteSpan d = cpp_preproc_kind(norm, t);
                bool is_inc_block = span_eq_cstr(d, "include") ||
                    ((span_eq_cstr(d, "if") || span_eq_cstr(d, "ifdef") || span_eq_cstr(d, "ifndef")) &&
                     cpp_is_include_only_if(norm, code_toks, idx, cpp_match_preproc_if_end(norm, code_toks, idx, hi)));
                if (is_inc_block) {
                    uint32_t inc_start = t.start_line;
                    uint32_t inc_end = t.end_line;
                    Buf<ByteSpan> hdrs;
                    size_t k = idx;
                    auto add_hdr = [&](ByteSpan h) noexcept -> bool {
                        for (size_t hi_i = 0u; hi_i < hdrs.len; ++hi_i) {
                            if (hdrs.data[hi_i] == h) return true;
                        }
                        return hdrs.push(h);
                    };
                    while (k < hi && code_toks.data[k].kind == CPP_TOK_PREPROC) {
                        ByteSpan dk = cpp_preproc_kind(norm, code_toks.data[k]);
                        if (span_eq_cstr(dk, "include")) {
                            ByteSpan h{nullptr, 0};
                            if (cpp_match_include_hdr(cpp_tok_text(norm, code_toks.data[k]), &h)) {
                                if (!add_hdr(h)) return PRISM_ERR_NOMEM;
                            }
                            inc_end = code_toks.data[k].end_line;
                            ++k;
                            continue;
                        }
                        if (span_eq_cstr(dk, "if") || span_eq_cstr(dk, "ifdef") || span_eq_cstr(dk, "ifndef")) {
                            size_t end_if = cpp_match_preproc_if_end(norm, code_toks, k, hi);
                            if (cpp_is_include_only_if(norm, code_toks, k, end_if)) {
                                for (size_t j = k + 1u; j < end_if; ++j) {
                                    ByteSpan h{nullptr, 0};
                                    if (cpp_match_include_hdr(cpp_tok_text(norm, code_toks.data[j]), &h)) {
                                        if (!add_hdr(h)) return PRISM_ERR_NOMEM;
                                    }
                                }
                                inc_end = code_toks.data[end_if].end_line;
                                k = end_if + 1u;
                                continue;
                            }
                        }
                        break;
                    }
                    if (hdrs.len > 0u) {
                        tmp_buf.clear();
                        if (!str_append_cstr(tmp_buf, "imports: ")) return PRISM_ERR_NOMEM;
                        for (size_t j = 0u; j < hdrs.len; ++j) {
                            if (j > 0u && !str_append_cstr(tmp_buf, ", ")) return PRISM_ERR_NOMEM;
                            if (!str_append_span(tmp_buf, hdrs.data[j])) return PRISM_ERR_NOMEM;
                        }
                        if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                    } else {
                        if (!clip_sig(ttxt, sig_buf)) return PRISM_ERR_NOMEM;
                    }
                    if (!pref_name(prism::ds::cspan("imports"))) return PRISM_ERR_NOMEM;
                    if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "imports", inc_start, inc_end,
                               ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                    if (inc_end > floor) floor = inc_end;
                    idx = k;
                    continue;
                }
                if (span_eq_cstr(d, "define")) {
                    // split_source_lines(t.text)[0]: norm has only \n!
                    size_t nl_p = find_byte(ttxt, '\n', 0u);
                    ByteSpan first_ln = (nl_p == static_cast<size_t>(-1)) ? ttxt : ByteSpan{ttxt.ptr, nl_p};
                    ByteSpan mname{nullptr, 0}, mbody{nullptr, 0};
                    if (cpp_match_define_first(first_ln, &mname, &mbody)) {
                        if (mname == guard_name && trim_py_space(mbody).len == 0u) {
                            ++idx;
                            continue;
                        }
                        uint32_t s_line = 0u;
                        ByteSpan doc{nullptr, 0};
                        if (!attached_doc(t.start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                        tmp_buf.clear();
                        if (!str_append_span(tmp_buf, trim_py_space(first_ln))) return PRISM_ERR_NOMEM;
                        if (t.end_line > t.start_line && !str_append_cstr(tmp_buf, " ...")) return PRISM_ERR_NOMEM;
                        if (doc.len > 0u && prism::ds::utf8_codepoint_len(first_ln.ptr, first_ln.len) < 70u) {
                            if (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc)) return PRISM_ERR_NOMEM;
                        }
                        if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                        if (!pref_name(mname)) return PRISM_ERR_NOMEM;
                        if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", s_line, t.end_line,
                                   ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                        if (t.end_line > floor) floor = t.end_line;
                    }
                    ++idx;
                    continue;
                }
                ++idx;
                continue;
            }

            // extern "C" { ... }
            if (!in_class && t.kind == CPP_TOK_IDENT && span_eq_cstr(ttxt, "extern") &&
                idx + 2u < hi && code_toks.data[idx + 1u].kind == CPP_TOK_STRING &&
                cpp_tok_eq(norm, code_toks.data[idx + 2u], "{")) {
                ByteSpan lang_lit = cpp_tok_text(norm, code_toks.data[idx + 1u]);
                size_t open_b = idx + 2u;
                size_t close_b = cpp_match_balanced(norm, code_toks, open_b, '{', '}', hi);
                uint32_t close_line = code_toks.data[close_b].end_line;
                uint32_t open_line = code_toks.data[open_b].start_line;
                uint32_t s_line = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_doc(t.start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                if (!append_clean_slug(lang_lit, false, true, '_', slug_buf)) return PRISM_ERR_NOMEM;
                if (slug_buf.len == 0u && !str_append_cstr(slug_buf, "c")) return PRISM_ERR_NOMEM;
                tmp_buf.clear();
                if (!str_append_cstr(tmp_buf, "extern ") || !str_append_span(tmp_buf, lang_lit) ||
                    !str_append_cstr(tmp_buf, " {")) return PRISM_ERR_NOMEM;
                if (doc.len > 0u && (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc))) return PRISM_ERR_NOMEM;
                if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                name_buf.clear();
                if (!str_append_span(name_buf, prefix) || !str_append_cstr(name_buf, "extern_") ||
                    !str_append_bytes(name_buf, slug_buf.data, slug_buf.len)) return PRISM_ERR_NOMEM;
                if (open_line >= close_line) {
                    if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "block", s_line, close_line,
                               ByteSpan{sig_buf.data, sig_buf.len}, -1, close_line) < 0) return PRISM_ERR_NOMEM;
                    if (close_line > floor) floor = close_line;
                    idx = close_b + 1u;
                    continue;
                }
                size_t before_len = b.evs.len;
                size_t hdr_idx = b.evs.len;
                if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "block", s_line, open_line,
                           ByteSpan{sig_buf.data, sig_buf.len}, -1, close_line) < 0) return PRISM_ERR_NOMEM;
                bool hdr_added = (b.evs.len > before_len);
                PrismStatus st = parse_scope(open_b + 1u, close_b, prefix, false, open_line, depth + 1u);
                if (st != PRISM_OK) return st;
                if (hdr_added && b.evs.len == before_len + 1u) {
                    b.evs.data[hdr_idx].end_line = close_line;
                    b.evs.data[hdr_idx].container_end_line = close_line;
                }
                if (close_line > floor) floor = close_line;
                idx = close_b + 1u;
                continue;
            }

            // Bare namespace/guard/warning marker on its own line
            if (!in_class && t.kind == CPP_TOK_IDENT &&
                !span_eq_cstr(ttxt, "inline") && !span_eq_cstr(ttxt, "export") &&
                (idx + 1u >= hi || code_toks.data[idx + 1u].start_line > t.end_line)) {
                auto is_guard_suf = [](ByteSpan s) noexcept -> bool {
                    return cpp_ends_with_ci(s, "_begin") || cpp_ends_with_ci(s, "_end") ||
                           cpp_ends_with_ci(s, "_open") || cpp_ends_with_ci(s, "_close") ||
                           cpp_ends_with_ci(s, "_namespace") || cpp_ends_with_ci(s, "_push") ||
                           cpp_ends_with_ci(s, "_pop");
                };
                bool is_caps_m = cpp_is_caps_macro(ttxt);
                bool is_lower_g = (!is_caps_m) && (is_guard_suf(ttxt) || find_byte(ttxt, '_', 0u) != static_cast<size_t>(-1));
                if (is_caps_m || is_lower_g) {
                    size_t nxt = idx + 1u;
                    while (nxt < hi) {
                        const CppTok& nt = code_toks.data[nxt];
                        if (nt.kind == CPP_TOK_PREPROC) { ++nxt; continue; }
                        ByteSpan ntxt = cpp_tok_text(norm, nt);
                        if (nt.kind == CPP_TOK_IDENT &&
                            (cpp_is_caps_macro(ntxt) || cpp_ends_with_ci(ntxt, "_begin") || cpp_ends_with_ci(ntxt, "_end") ||
                             cpp_ends_with_ci(ntxt, "_push") || cpp_ends_with_ci(ntxt, "_pop") || cpp_ends_with_ci(ntxt, "_namespace")) &&
                            (nxt + 1u >= hi || code_toks.data[nxt + 1u].start_line > nt.end_line)) {
                            ++nxt;
                            continue;
                        }
                        break;
                    }
                    bool nxt_is_decl_kw = false, nxt_is_ns_or_ext = false;
                    if (nxt < hi && code_toks.data[nxt].kind == CPP_TOK_IDENT) {
                        ByteSpan nt = cpp_tok_text(norm, code_toks.data[nxt]);
                        nxt_is_ns_or_ext = span_eq_cstr(nt, "namespace") || span_eq_cstr(nt, "extern");
                        nxt_is_decl_kw = nxt_is_ns_or_ext || span_eq_cstr(nt, "template") || span_eq_cstr(nt, "class") ||
                                         span_eq_cstr(nt, "struct") || span_eq_cstr(nt, "union") || span_eq_cstr(nt, "enum") ||
                                         span_eq_cstr(nt, "using") || span_eq_cstr(nt, "typedef");
                    }
                    bool is_ns_marker = false;
                    if (is_caps_m) {
                        is_ns_marker = ttxt.ends_with("_BEGIN", 6u) || ttxt.ends_with("_END", 4u) ||
                                       ttxt.ends_with("_OPEN", 5u) || ttxt.ends_with("_CLOSE", 6u) ||
                                       ttxt.ends_with("_NAMESPACE", 10u) || ttxt.ends_with("_NS", 3u) ||
                                       ttxt.ends_with("_PUSH", 5u) || ttxt.ends_with("_POP", 4u) ||
                                       nxt >= hi || nxt_is_decl_kw;
                    } else {
                        is_ns_marker = nxt_is_ns_or_ext || nxt >= hi || (is_guard_suf(ttxt) && nxt_is_decl_kw);
                    }
                    if (is_ns_marker) {
                        if (!cpp_sig_text(src, lines, t.start_line, t.end_line, ByteSpan{nullptr, 0}, sig_buf)) return PRISM_ERR_NOMEM;
                        if (!pref_name(ttxt)) return PRISM_ERR_NOMEM;
                        if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", t.start_line, t.end_line,
                                   ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                        if (t.end_line > floor) floor = t.end_line;
                        ++idx;
                        continue;
                    }
                }
            }

            // C++20 export { ... }
            if (!in_class && t.kind == CPP_TOK_IDENT && span_eq_cstr(ttxt, "export") &&
                idx + 1u < hi && cpp_tok_eq(norm, code_toks.data[idx + 1u], "{")) {
                size_t open_b = idx + 1u;
                size_t close_b = cpp_match_balanced(norm, code_toks, open_b, '{', '}', hi);
                uint32_t open_line = code_toks.data[open_b].start_line;
                uint32_t close_line = code_toks.data[close_b].end_line;
                uint32_t s_line = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_doc(t.start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                tmp_buf.clear();
                if (!str_append_cstr(tmp_buf, "export {")) return PRISM_ERR_NOMEM;
                if (doc.len > 0u && (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc))) return PRISM_ERR_NOMEM;
                if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                name_buf.clear();
                if (!str_append_span(name_buf, prefix) || !str_append_cstr(name_buf, "export@L") ||
                    !str_append_u32_dec(name_buf, s_line)) return PRISM_ERR_NOMEM;
                if (open_line >= close_line) {
                    if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "block", s_line, close_line,
                               ByteSpan{sig_buf.data, sig_buf.len}, -1, close_line) < 0) return PRISM_ERR_NOMEM;
                    if (close_line > floor) floor = close_line;
                    idx = close_b + 1u;
                    continue;
                }
                size_t before_len = b.evs.len;
                size_t hdr_idx = b.evs.len;
                if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "block", s_line, open_line,
                           ByteSpan{sig_buf.data, sig_buf.len}, -1, close_line) < 0) return PRISM_ERR_NOMEM;
                bool hdr_added = (b.evs.len > before_len);
                PrismStatus st = parse_scope(open_b + 1u, close_b, prefix, false, open_line, depth + 1u);
                if (st != PRISM_OK) return st;
                if (hdr_added && b.evs.len == before_len + 1u) {
                    b.evs.data[hdr_idx].end_line = close_line;
                    b.evs.data[hdr_idx].container_end_line = close_line;
                }
                if (close_line > floor) floor = close_line;
                idx = close_b + 1u;
                continue;
            }

            // [export] [inline] namespace ...
            size_t ns_tok_idx = idx;
            if (!in_class && t.kind == CPP_TOK_IDENT && span_eq_cstr(ttxt, "export") && idx + 1u < hi) {
                ns_tok_idx = idx + 1u;
            }
            const CppTok& nt = code_toks.data[ns_tok_idx];
            if (!in_class &&
                ((nt.kind == CPP_TOK_IDENT && cpp_tok_eq(norm, nt, "namespace")) ||
                 (nt.kind == CPP_TOK_IDENT && cpp_tok_eq(norm, nt, "inline") &&
                  ns_tok_idx + 1u < hi && cpp_tok_eq(norm, code_toks.data[ns_tok_idx + 1u], "namespace")))) {
                size_t k = ns_tok_idx + (cpp_tok_eq(norm, nt, "inline") ? 2u : 1u);
                Buf<ByteSpan> ns_parts;
                while (k < hi) {
                    const CppTok& tk = code_toks.data[k];
                    if (tk.len == 1u && norm.ptr[tk.off] == '[' && k + 1u < hi &&
                        code_toks.data[k + 1u].len == 1u && norm.ptr[code_toks.data[k + 1u].off] == '[') {
                        k = cpp_match_balanced(norm, code_toks, k, '[', ']', hi) + 1u;
                        continue;
                    }
                    if (tk.kind == CPP_TOK_IDENT && k + 1u < hi &&
                        code_toks.data[k + 1u].len == 1u && norm.ptr[code_toks.data[k + 1u].off] == '(') {
                        k = cpp_match_balanced(norm, code_toks, k + 1u, '(', ')', hi) + 1u;
                        continue;
                    }
                    if (tk.kind == CPP_TOK_IDENT) {
                        if (!ns_parts.push(cpp_tok_text(norm, tk))) return PRISM_ERR_NOMEM;
                        ++k;
                        continue;
                    }
                    if (cpp_tok_eq(norm, tk, "::")) { ++k; continue; }
                    break;
                }
                if (k < hi && cpp_tok_eq(norm, code_toks.data[k], "=")) {
                    size_t semi = k + 1u;
                    while (semi < hi && !cpp_tok_eq(norm, code_toks.data[semi], ";")) ++semi;
                    uint32_t end_l = code_toks.data[semi < hi ? semi : (hi - 1u)].end_line;
                    uint32_t s_line = 0u;
                    ByteSpan doc{nullptr, 0};
                    if (!attached_doc(t.start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                    name_buf.clear();
                    if (!str_append_span(name_buf, prefix)) return PRISM_ERR_NOMEM;
                    if (ns_parts.len > 0u) {
                        if (!str_append_span(name_buf, ns_parts.data[0])) return PRISM_ERR_NOMEM;
                    } else {
                        if (!str_append_cstr(name_buf, "namespace@L") || !str_append_u32_dec(name_buf, s_line)) return PRISM_ERR_NOMEM;
                    }
                    if (!cpp_sig_text(src, lines, t.start_line, end_l, doc, sig_buf)) return PRISM_ERR_NOMEM;
                    if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", s_line, end_l,
                               ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                    if (end_l > floor) floor = end_l;
                    idx = semi + 1u;
                    continue;
                }
                if (k < hi && cpp_tok_eq(norm, code_toks.data[k], "{")) {
                    size_t open_b = k;
                    size_t close_b = cpp_match_balanced(norm, code_toks, open_b, '{', '}', hi);
                    uint32_t open_line = code_toks.data[open_b].start_line;
                    uint32_t close_line = code_toks.data[close_b].end_line;
                    uint32_t s_line = 0u;
                    ByteSpan doc{nullptr, 0};
                    if (!attached_doc(t.start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;

                    Buf<uint8_t> ns_name;
                    tmp_buf.clear();
                    if (ns_parts.len > 0u) {
                        if (!str_append_cstr(tmp_buf, "namespace ")) return PRISM_ERR_NOMEM;
                        for (size_t pi = 0u; pi < ns_parts.len; ++pi) {
                            if (pi > 0u) {
                                if (!str_append_cstr(tmp_buf, "::") || !ns_name.push('.')) return PRISM_ERR_NOMEM;
                            }
                            if (!str_append_span(tmp_buf, ns_parts.data[pi]) || !str_append_span(ns_name, ns_parts.data[pi])) {
                                return PRISM_ERR_NOMEM;
                            }
                        }
                        if (!str_append_cstr(tmp_buf, " {")) return PRISM_ERR_NOMEM;
                    } else {
                        if (!str_append_cstr(ns_name, "anonymous_namespace") || !str_append_cstr(tmp_buf, "namespace {")) {
                            return PRISM_ERR_NOMEM;
                        }
                    }
                    if (doc.len > 0u && (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc))) return PRISM_ERR_NOMEM;
                    if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                    if (!pref_name(ByteSpan{ns_name.data, ns_name.len})) return PRISM_ERR_NOMEM;

                    if (open_line >= close_line) {
                        if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "block", s_line, close_line,
                                   ByteSpan{sig_buf.data, sig_buf.len}, -1, close_line) < 0) return PRISM_ERR_NOMEM;
                        if (close_line > floor) floor = close_line;
                        idx = close_b + 1u;
                        continue;
                    }
                    size_t before_len = b.evs.len;
                    size_t hdr_idx = b.evs.len;
                    if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "block", s_line, open_line,
                               ByteSpan{sig_buf.data, sig_buf.len}, -1, close_line) < 0) return PRISM_ERR_NOMEM;
                    bool hdr_added = (b.evs.len > before_len);
                    ByteSpan cpfx = prefix;
                    if (ns_parts.len > 0u) {
                        sub_pfx.clear();
                        if (!str_append_span(sub_pfx, prefix) || !str_append_bytes(sub_pfx, ns_name.data, ns_name.len) ||
                            !sub_pfx.push('.')) return PRISM_ERR_NOMEM;
                        cpfx = ByteSpan{sub_pfx.data, sub_pfx.len};
                    }
                    PrismStatus st = parse_scope(open_b + 1u, close_b, cpfx, false, open_line, depth + 1u);
                    if (st != PRISM_OK) return st;
                    if (hdr_added && b.evs.len == before_len + 1u) {
                        b.evs.data[hdr_idx].end_line = close_line;
                        b.evs.data[hdr_idx].container_end_line = close_line;
                    }
                    if (close_line > floor) floor = close_line;
                    idx = close_b + 1u;
                    continue;
                }
            }

            // static_assert / _Static_assert
            if (t.kind == CPP_TOK_IDENT && (span_eq_cstr(ttxt, "static_assert") || span_eq_cstr(ttxt, "_Static_assert"))) {
                size_t k = idx + 1u;
                if (k < hi && cpp_tok_eq(norm, code_toks.data[k], "(")) {
                    k = cpp_match_balanced(norm, code_toks, k, '(', ')', hi) + 1u;
                }
                while (k < hi && !cpp_tok_eq(norm, code_toks.data[k], ";")) ++k;
                uint32_t end_l = code_toks.data[k < hi ? k : (hi - 1u)].end_line;
                uint32_t s_line = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_doc(t.start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                name_buf.clear();
                if (!str_append_span(name_buf, prefix) || !str_append_cstr(name_buf, "static_assert@L") ||
                    !str_append_u32_dec(name_buf, s_line)) return PRISM_ERR_NOMEM;
                if (!cpp_sig_text(src, lines, t.start_line, end_l, doc, sig_buf)) return PRISM_ERR_NOMEM;
                if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", s_line, end_l,
                           ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                if (end_l > floor) floor = end_l;
                idx = k + 1u;
                continue;
            }

            // Optional C++20 `export` and `template <...> [requires ...]` prefix
            const size_t decl_start = idx;
            size_t cur = idx;
            if (!in_class && cur + 1u < hi && code_toks.data[cur].kind == CPP_TOK_IDENT &&
                cpp_tok_eq(norm, code_toks.data[cur], "export") &&
                !(code_toks.data[cur + 1u].kind == CPP_TOK_IDENT &&
                  (cpp_tok_eq(norm, code_toks.data[cur + 1u], "module") || cpp_tok_eq(norm, code_toks.data[cur + 1u], "import")))) {
                ++cur;
            }
            bool has_template = false;
            while (cur < hi && code_toks.data[cur].kind == CPP_TOK_IDENT && cpp_tok_eq(norm, code_toks.data[cur], "template")) {
                if (cur + 1u < hi && cpp_tok_eq(norm, code_toks.data[cur + 1u], "<")) {
                    has_template = true;
                    cur = cpp_skip_angles(norm, code_toks, cur + 1u, hi, true) + 1u;
                    if (cur < hi && code_toks.data[cur].kind == CPP_TOK_IDENT && cpp_tok_eq(norm, code_toks.data[cur], "requires")) {
                        cur = cpp_skip_requires_clause(norm, code_toks, cur, hi);
                    }
                } else {
                    break;
                }
            }
            cur = cpp_skip_attributes(norm, code_toks, cur, hi);
            while (has_template && cur + 1u < hi && code_toks.data[cur].kind == CPP_TOK_IDENT &&
                   cpp_is_caps_macro(cpp_tok_text(norm, code_toks.data[cur])) &&
                   cpp_tok_eq(norm, code_toks.data[cur + 1u], "(")) {
                size_t after_m = cpp_match_balanced(norm, code_toks, cur + 1u, '(', ')', hi) + 1u;
                if (after_m < hi && !cpp_tok_eq(norm, code_toks.data[after_m], ";") &&
                    !cpp_tok_eq(norm, code_toks.data[after_m], "{") && !cpp_tok_eq(norm, code_toks.data[after_m], "}")) {
                    cur = cpp_skip_attributes(norm, code_toks, after_m, hi);
                } else {
                    break;
                }
            }
            if (cur >= hi) break;

            const CppTok& ct = code_toks.data[cur];
            ByteSpan ctxt = cpp_tok_text(norm, ct);

            // `using` alias or using-declaration group
            if (ct.kind == CPP_TOK_IDENT && span_eq_cstr(ctxt, "using")) {
                size_t scan = cur + 1u;
                bool has_eq = false;
                while (scan < hi && !cpp_tok_eq(norm, code_toks.data[scan], ";")) {
                    if (cpp_tok_eq(norm, code_toks.data[scan], "=")) has_eq = true;
                    else if (cpp_tok_eq(norm, code_toks.data[scan], "<")) scan = cpp_skip_angles(norm, code_toks, scan, hi);
                    else if (cpp_tok_eq(norm, code_toks.data[scan], "(")) scan = cpp_match_balanced(norm, code_toks, scan, '(', ')', hi);
                    ++scan;
                }
                uint32_t end_l = code_toks.data[scan < hi ? scan : (hi - 1u)].end_line;
                uint32_t s_line = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_doc(code_toks.data[decl_start].start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                if (has_eq && cur + 1u < hi && code_toks.data[cur + 1u].kind == CPP_TOK_IDENT) {
                    if (!pref_name(cpp_tok_text(norm, code_toks.data[cur + 1u]))) return PRISM_ERR_NOMEM;
                    if (!cpp_sig_text(src, lines, code_toks.data[decl_start].start_line, end_l, doc, sig_buf)) return PRISM_ERR_NOMEM;
                    if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", s_line, end_l,
                               ByteSpan{sig_buf.data, sig_buf.len}, type_band) < 0) return PRISM_ERR_NOMEM;
                    if (end_l > floor) floor = end_l;
                    idx = scan + 1u;
                    continue;
                }
                if (!in_class && !has_template) {
                    size_t grp_end = scan;
                    size_t nxt = scan + 1u;
                    while (nxt < hi && code_toks.data[nxt].kind == CPP_TOK_IDENT && cpp_tok_eq(norm, code_toks.data[nxt], "using")) {
                        size_t s2 = nxt + 1u;
                        bool eq2 = false;
                        while (s2 < hi && !cpp_tok_eq(norm, code_toks.data[s2], ";")) {
                            if (cpp_tok_eq(norm, code_toks.data[s2], "=")) eq2 = true;
                            ++s2;
                        }
                        if (eq2) break;
                        grp_end = s2;
                        nxt = s2 + 1u;
                    }
                    end_l = code_toks.data[grp_end < hi ? grp_end : (hi - 1u)].end_line;
                    if (!pref_name(prism::ds::cspan("using"))) return PRISM_ERR_NOMEM;
                    if (!cpp_sig_text(src, lines, code_toks.data[decl_start].start_line, code_toks.data[decl_start].start_line, doc, sig_buf)) {
                        return PRISM_ERR_NOMEM;
                    }
                    if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", s_line, end_l,
                               ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                    if (end_l > floor) floor = end_l;
                    idx = grp_end + 1u;
                    continue;
                }
                idx = scan + 1u;
                continue;
            }

            // `typedef`
            if (ct.kind == CPP_TOK_IDENT && span_eq_cstr(ctxt, "typedef")) {
                size_t k = cpp_skip_attributes(norm, code_toks, cur + 1u, hi);
                if (k < hi && code_toks.data[k].kind == CPP_TOK_IDENT) {
                    ByteSpan kt = cpp_tok_text(norm, code_toks.data[k]);
                    if (span_eq_cstr(kt, "struct") || span_eq_cstr(kt, "class") ||
                        span_eq_cstr(kt, "union") || span_eq_cstr(kt, "enum")) {
                        CppTagInfo ti{};
                        int tr = cpp_try_tag_decl(norm, code_toks, k, hi, &ti, tag_name_buf);
                        if (tr < 0) return PRISM_ERR_NOMEM;
                        if (tr > 0) {
                            ByteSpan alias{nullptr, 0};
                            if (ti.close_b != -1) {
                                for (size_t j = ti.semi; j > static_cast<size_t>(ti.close_b) + 1u; --j) {
                                    if (code_toks.data[j - 1u].kind == CPP_TOK_IDENT) {
                                        alias = cpp_tok_text(norm, code_toks.data[j - 1u]);
                                        break;
                                    }
                                }
                            }
                            Buf<uint8_t> eff_name;
                            if (alias.len > 0u) {
                                if (!str_append_span(eff_name, alias)) return PRISM_ERR_NOMEM;
                            } else if (tag_name_buf.len > 0u) {
                                if (!str_append_bytes(eff_name, tag_name_buf.data, tag_name_buf.len)) return PRISM_ERR_NOMEM;
                            } else {
                                if (!str_append_cstr(eff_name, ti.kw_str) || !str_append_cstr(eff_name, "@L") ||
                                    !str_append_u32_dec(eff_name, code_toks.data[decl_start].start_line)) return PRISM_ERR_NOMEM;
                            }
                            uint32_t end_l = code_toks.data[ti.semi].end_line;
                            uint32_t s_line = 0u;
                            ByteSpan doc{nullptr, 0};
                            if (!attached_doc(code_toks.data[decl_start].start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                            uint32_t hdr_end_l = (ti.open_b != -1) ? code_toks.data[ti.open_b].start_line : end_l;
                            if (!cpp_sig_text(src, lines, code_toks.data[decl_start].start_line, hdr_end_l, doc, sig_buf)) {
                                return PRISM_ERR_NOMEM;
                            }
                            Buf<uint8_t> td_eid;
                            if (!str_append_span(td_eid, path) || !str_append_cstr(td_eid, "::") ||
                                !str_append_span(td_eid, prefix) || !str_append_bytes(td_eid, eff_name.data, eff_name.len)) {
                                return PRISM_ERR_NOMEM;
                            }
                            if (ti.open_b != -1 && !ti.is_enum && end_l >= s_line && (end_l - s_line + 1u) >= 60u &&
                                !b.seen.contains(ByteSpan{td_eid.data, td_eid.len})) {
                                size_t before_len = b.evs.len;
                                sub_pfx.clear();
                                if (!str_append_span(sub_pfx, prefix) || !str_append_bytes(sub_pfx, eff_name.data, eff_name.len) ||
                                    !sub_pfx.push('.')) return PRISM_ERR_NOMEM;
                                PrismStatus st = parse_scope(static_cast<size_t>(ti.open_b) + 1u, static_cast<size_t>(ti.close_b),
                                                             ByteSpan{sub_pfx.data, sub_pfx.len}, true, hdr_end_l, depth + 1u);
                                if (st != PRISM_OK) return st;
                                if (settle_fnptr_fields(before_len, true) && !b.seen.contains(ByteSpan{td_eid.data, td_eid.len})) {
                                    uint32_t head_end = b.evs.data[before_len].start_line - 1u;
                                    while (head_end > s_line && trim_py_space(line_at(src, lines, head_end - 1u)).len == 0u) --head_end;
                                    uint32_t cls_start = s_line;
                                    if (before_len > 0u && cls_start <= b.evs.data[before_len - 1u].end_line) {
                                        cls_start = b.evs.data[before_len - 1u].end_line + 1u;
                                    }
                                    uint32_t max_sh = s_line > head_end ? s_line : head_end;
                                    if (cls_start <= max_sh && cls_start < b.evs.data[before_len].start_line) {
                                        if (!b.seen.insert(ByteSpan{td_eid.data, td_eid.len})) return PRISM_ERR_NOMEM;
                                        PolyRawEvent cls_ev{};
                                        if (!b.make_raw(ByteSpan{td_eid.data, td_eid.len}, prism::ds::cspan("class"),
                                                        cls_start, cls_start > head_end ? cls_start : head_end,
                                                        ByteSpan{sig_buf.data, sig_buf.len}, type_band, end_l, &cls_ev)) {
                                            return PRISM_ERR_NOMEM;
                                        }
                                        if (!b.insert_at(before_len, cls_ev)) return PRISM_ERR_NOMEM;
                                    }
                                    uint32_t last_m_end = 0u;
                                    for (size_t mi = before_len; mi < b.evs.len; ++mi) {
                                        if (b.evs.data[mi].end_line > last_m_end) last_m_end = b.evs.data[mi].end_line;
                                    }
                                    uint32_t tail_start = 0u;
                                    for (size_t ti_i = static_cast<size_t>(ti.open_b) + 1u; ti_i < static_cast<size_t>(ti.close_b); ++ti_i) {
                                        if (code_toks.data[ti_i].start_line > last_m_end && code_toks.data[ti_i].kind != CPP_TOK_PREPROC) {
                                            tail_start = code_toks.data[ti_i].start_line;
                                            break;
                                        }
                                    }
                                    if (tail_start > 0u) {
                                        if (!cpp_sig_text(src, lines, tail_start, tail_start, ByteSpan{nullptr, 0}, sig_buf)) return PRISM_ERR_NOMEM;
                                        ByteSpan ts{sig_buf.data, sig_buf.len};
                                        if (end_l > tail_start && !ts.ends_with("...", 3u)) {
                                            tmp_buf.clear();
                                            if (!str_append_span(tmp_buf, ts) || !str_append_cstr(tmp_buf, " ...")) return PRISM_ERR_NOMEM;
                                            if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                                        }
                                        name_buf.clear();
                                        if (!str_append_span(name_buf, prefix) || !str_append_bytes(name_buf, eff_name.data, eff_name.len) ||
                                            !str_append_cstr(name_buf, "._fields")) return PRISM_ERR_NOMEM;
                                        if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", tail_start, end_l,
                                                   ByteSpan{sig_buf.data, sig_buf.len}, default_band) < 0) return PRISM_ERR_NOMEM;
                                    }
                                    if (end_l > floor) floor = end_l;
                                    idx = ti.semi + 1u;
                                    continue;
                                }
                                for (size_t mi = before_len; mi < b.evs.len; ++mi) {
                                    b.seen.erase(b.str_of(b.evs.data[mi].eid_off, b.evs.data[mi].eid_len));
                                }
                                b.evs.len = before_len;
                            }
                            if (!pref_name(ByteSpan{eff_name.data, eff_name.len})) return PRISM_ERR_NOMEM;
                            if (add_ev(ByteSpan{name_buf.data, name_buf.len}, (ti.open_b != -1) ? "class" : "const",
                                       s_line, end_l, ByteSpan{sig_buf.data, sig_buf.len}, type_band, end_l) < 0) {
                                return PRISM_ERR_NOMEM;
                            }
                            if (end_l > floor) floor = end_l;
                            idx = ti.semi + 1u;
                            continue;
                        }
                    }
                }
                // Plain typedef
                size_t semi = cur + 1u;
                while (semi < hi && !cpp_tok_eq(norm, code_toks.data[semi], ";")) {
                    if (cpp_tok_eq(norm, code_toks.data[semi], "(")) semi = cpp_match_balanced(norm, code_toks, semi, '(', ')', hi);
                    else if (cpp_tok_eq(norm, code_toks.data[semi], "{")) semi = cpp_match_balanced(norm, code_toks, semi, '{', '}', hi);
                    ++semi;
                }
                uint32_t end_l = code_toks.data[semi < hi ? semi : (hi - 1u)].end_line;
                ByteSpan td_name{nullptr, 0};
                size_t lim_s = semi < hi ? semi : hi;
                for (size_t j = lim_s; j > cur + 1u; --j) {
                    if (code_toks.data[j - 1u].kind == CPP_TOK_IDENT) {
                        td_name = cpp_tok_text(norm, code_toks.data[j - 1u]);
                        break;
                    }
                }
                uint32_t s_line = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_doc(code_toks.data[decl_start].start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                name_buf.clear();
                if (!str_append_span(name_buf, prefix)) return PRISM_ERR_NOMEM;
                if (td_name.len > 0u) {
                    if (!str_append_span(name_buf, td_name)) return PRISM_ERR_NOMEM;
                } else {
                    if (!str_append_cstr(name_buf, "typedef@L") || !str_append_u32_dec(name_buf, s_line)) return PRISM_ERR_NOMEM;
                }
                if (!cpp_sig_text(src, lines, code_toks.data[decl_start].start_line, end_l, doc, sig_buf)) return PRISM_ERR_NOMEM;
                if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", s_line, end_l,
                           ByteSpan{sig_buf.data, sig_buf.len}, type_band) < 0) return PRISM_ERR_NOMEM;
                if (end_l > floor) floor = end_l;
                idx = semi + 1u;
                continue;
            }

            // C++/CLI managed type prefixes
            size_t tag_cur = cur;
            if (ct.kind == CPP_TOK_IDENT &&
                (span_eq_cstr(ctxt, "public") || span_eq_cstr(ctxt, "private") || span_eq_cstr(ctxt, "internal") ||
                 span_eq_cstr(ctxt, "ref") || span_eq_cstr(ctxt, "value") || span_eq_cstr(ctxt, "interface"))) {
                size_t sc = cur;
                if (sc < hi && code_toks.data[sc].kind == CPP_TOK_IDENT) {
                    ByteSpan s1 = cpp_tok_text(norm, code_toks.data[sc]);
                    if (span_eq_cstr(s1, "public") || span_eq_cstr(s1, "private") || span_eq_cstr(s1, "internal")) ++sc;
                }
                if (sc < hi && code_toks.data[sc].kind == CPP_TOK_IDENT) {
                    ByteSpan s2 = cpp_tok_text(norm, code_toks.data[sc]);
                    if (span_eq_cstr(s2, "ref") || span_eq_cstr(s2, "value") || span_eq_cstr(s2, "interface")) ++sc;
                }
                if (sc > cur && sc < hi && code_toks.data[sc].kind == CPP_TOK_IDENT) {
                    ByteSpan s3 = cpp_tok_text(norm, code_toks.data[sc]);
                    if (span_eq_cstr(s3, "class") || span_eq_cstr(s3, "struct") || span_eq_cstr(s3, "enum")) tag_cur = sc;
                }
            }

            // struct / class / union / enum
            if (code_toks.data[tag_cur].kind == CPP_TOK_IDENT) {
                ByteSpan tct = cpp_tok_text(norm, code_toks.data[tag_cur]);
                if (span_eq_cstr(tct, "struct") || span_eq_cstr(tct, "class") ||
                    span_eq_cstr(tct, "union") || span_eq_cstr(tct, "enum")) {
                    CppTagInfo ti{};
                    int tr = cpp_try_tag_decl(norm, code_toks, tag_cur, hi, &ti, tag_name_buf);
                    if (tr < 0) return PRISM_ERR_NOMEM;
                    if (tr > 0) {
                        uint32_t s_line = 0u;
                        ByteSpan doc{nullptr, 0};
                        if (!attached_doc(code_toks.data[decl_start].start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                        uint32_t end_l = code_toks.data[ti.semi].end_line;
                        Buf<uint8_t> eff_name;
                        if (tag_name_buf.len > 0u) {
                            if (!str_append_bytes(eff_name, tag_name_buf.data, tag_name_buf.len)) return PRISM_ERR_NOMEM;
                        } else {
                            for (const char* p = ti.kw_str; *p; ++p) {
                                if (!eff_name.push(*p == ' ' ? static_cast<uint8_t>('_') : static_cast<uint8_t>(*p))) return PRISM_ERR_NOMEM;
                            }
                            if (!str_append_cstr(eff_name, "@L") || !str_append_u32_dec(eff_name, s_line)) return PRISM_ERR_NOMEM;
                        }

                        if (ti.open_b == -1) {
                            if (!in_class) {
                                if (!pref_name(ByteSpan{eff_name.data, eff_name.len})) return PRISM_ERR_NOMEM;
                                if (!cpp_sig_text(src, lines, code_toks.data[decl_start].start_line, end_l, doc, sig_buf)) return PRISM_ERR_NOMEM;
                                if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", s_line, end_l,
                                           ByteSpan{sig_buf.data, sig_buf.len}, type_band) < 0) return PRISM_ERR_NOMEM;
                                if (end_l > floor) floor = end_l;
                            }
                            idx = ti.semi + 1u;
                            continue;
                        }

                        uint32_t hdr_end_l = code_toks.data[ti.open_b].start_line;
                        if (!cpp_sig_text(src, lines, code_toks.data[decl_start].start_line, hdr_end_l, doc, sig_buf)) return PRISM_ERR_NOMEM;

                        if (ti.is_enum || code_toks.data[ti.open_b].start_line >= code_toks.data[ti.close_b].end_line) {
                            if (!pref_name(ByteSpan{eff_name.data, eff_name.len})) return PRISM_ERR_NOMEM;
                            if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "class", s_line, end_l,
                                       ByteSpan{sig_buf.data, sig_buf.len}, type_band, end_l) < 0) return PRISM_ERR_NOMEM;
                            if (end_l > floor) floor = end_l;
                            idx = ti.semi + 1u;
                            continue;
                        }

                        size_t before_len = b.evs.len;
                        sub_pfx.clear();
                        if (!str_append_span(sub_pfx, prefix) || !str_append_bytes(sub_pfx, eff_name.data, eff_name.len) ||
                            !sub_pfx.push('.')) return PRISM_ERR_NOMEM;
                        PrismStatus st = parse_scope(static_cast<size_t>(ti.open_b) + 1u, static_cast<size_t>(ti.close_b),
                                                     ByteSpan{sub_pfx.data, sub_pfx.len}, true, hdr_end_l, depth + 1u);
                        if (st != PRISM_OK) return st;
                        settle_fnptr_fields(before_len, end_l >= s_line && (end_l - s_line + 1u) >= 60u);

                        bool has_rich = false;
                        for (size_t mi = before_len; mi < b.evs.len; ++mi) {
                            ByteSpan mk = b.str_of(b.evs.data[mi].kind_off, b.evs.data[mi].kind_len);
                            if (span_eq_cstr(mk, "method") || span_eq_cstr(mk, "class")) { has_rich = true; break; }
                        }
                        if (!has_rich || b.evs.data[before_len].start_line <= s_line) {
                            for (size_t mi = before_len; mi < b.evs.len; ++mi) {
                                b.seen.erase(b.str_of(b.evs.data[mi].eid_off, b.evs.data[mi].eid_len));
                            }
                            b.evs.len = before_len;
                            if (!pref_name(ByteSpan{eff_name.data, eff_name.len})) return PRISM_ERR_NOMEM;
                            if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "class", s_line, end_l,
                                       ByteSpan{sig_buf.data, sig_buf.len}, type_band, end_l) < 0) return PRISM_ERR_NOMEM;
                            if (end_l > floor) floor = end_l;
                            idx = ti.semi + 1u;
                            continue;
                        }

                        uint32_t first_m_start = b.evs.data[before_len].start_line;
                        uint32_t head_end = first_m_start - 1u;
                        while (head_end > s_line && trim_py_space(line_at(src, lines, head_end - 1u)).len == 0u) --head_end;
                        if (head_end < s_line) head_end = s_line;
                        uint32_t cls_start = s_line;
                        if (before_len > 0u && cls_start <= b.evs.data[before_len - 1u].end_line) {
                            cls_start = b.evs.data[before_len - 1u].end_line + 1u;
                        }
                        Buf<uint8_t> cls_eid;
                        if (!str_append_span(cls_eid, path) || !str_append_cstr(cls_eid, "::") ||
                            !str_append_span(cls_eid, prefix) || !str_append_bytes(cls_eid, eff_name.data, eff_name.len)) {
                            return PRISM_ERR_NOMEM;
                        }
                        if (b.seen.contains(ByteSpan{cls_eid.data, cls_eid.len})) {
                            Buf<uint8_t> old_pfx;
                            if (!str_append_bytes(old_pfx, cls_eid.data, cls_eid.len) || !old_pfx.push('.')) return PRISM_ERR_NOMEM;
                            if (!str_append_cstr(cls_eid, "@L") || !str_append_u32_dec(cls_eid, s_line)) return PRISM_ERR_NOMEM;
                            Buf<uint8_t> new_pfx;
                            if (!str_append_bytes(new_pfx, cls_eid.data, cls_eid.len) || !new_pfx.push('.')) return PRISM_ERR_NOMEM;
                            ByteSpan op{old_pfx.data, old_pfx.len};
                            for (size_t mi = before_len; mi < b.evs.len; ++mi) {
                                ByteSpan me_id = b.str_of(b.evs.data[mi].eid_off, b.evs.data[mi].eid_len);
                                if (me_id.len >= op.len && prism::rt::mem_cmp(me_id.ptr, op.ptr, op.len) == 0) {
                                    b.seen.erase(me_id);
                                    if (b.evs.data[mi].orig_eid_len_for_toks == 0u) {
                                        b.evs.data[mi].orig_eid_len_for_toks = b.evs.data[mi].eid_len;
                                    }
                                    tmp_buf.clear();
                                    if (!str_append_bytes(tmp_buf, new_pfx.data, new_pfx.len) ||
                                        !str_append_bytes(tmp_buf, me_id.ptr + op.len, me_id.len - op.len)) return PRISM_ERR_NOMEM;
                                    if (!b.seen.insert(ByteSpan{tmp_buf.data, tmp_buf.len})) return PRISM_ERR_NOMEM;
                                    uint32_t noff = 0u, nlen = 0u;
                                    if (!b.alloc_str(ByteSpan{tmp_buf.data, tmp_buf.len}, &noff, &nlen)) return PRISM_ERR_NOMEM;
                                    b.evs.data[mi].eid_off = noff;
                                    b.evs.data[mi].eid_len = nlen;
                                }
                            }
                        }
                        if (cls_start <= head_end && cls_start < first_m_start) {
                            if (!b.seen.insert(ByteSpan{cls_eid.data, cls_eid.len})) return PRISM_ERR_NOMEM;
                            PolyRawEvent cls_ev{};
                            if (!b.make_raw(ByteSpan{cls_eid.data, cls_eid.len}, prism::ds::cspan("class"),
                                            cls_start, head_end, ByteSpan{sig_buf.data, sig_buf.len},
                                            default_band, end_l, &cls_ev)) return PRISM_ERR_NOMEM;
                            if (!b.insert_at(before_len, cls_ev)) return PRISM_ERR_NOMEM;
                        }

                        uint32_t last_m_end = 0u;
                        for (size_t mi = before_len; mi < b.evs.len; ++mi) {
                            if (b.evs.data[mi].end_line > last_m_end) last_m_end = b.evs.data[mi].end_line;
                        }
                        uint32_t tail_start = 0u;
                        for (size_t ti_i = static_cast<size_t>(ti.open_b) + 1u; ti_i < static_cast<size_t>(ti.close_b); ++ti_i) {
                            if (code_toks.data[ti_i].start_line > last_m_end && code_toks.data[ti_i].kind != CPP_TOK_PREPROC) {
                                tail_start = code_toks.data[ti_i].start_line;
                                break;
                            }
                        }
                        if (tail_start > 0u) {
                            if (!cpp_sig_text(src, lines, tail_start, tail_start, ByteSpan{nullptr, 0}, sig_buf)) return PRISM_ERR_NOMEM;
                            ByteSpan ts{sig_buf.data, sig_buf.len};
                            if (end_l > tail_start && !ts.ends_with("...", 3u)) {
                                tmp_buf.clear();
                                if (!str_append_span(tmp_buf, ts) || !str_append_cstr(tmp_buf, " ...")) return PRISM_ERR_NOMEM;
                                if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                            }
                            // tail_sym = cls_eid.split("::", 1)[1] + "._fields"
                            ByteSpan ce{cls_eid.data, cls_eid.len};
                            size_t sep = find_bytes(ce, "::", 2u, 0u);
                            name_buf.clear();
                            if (sep != static_cast<size_t>(-1)) {
                                if (!str_append_bytes(name_buf, ce.ptr + sep + 2u, ce.len - (sep + 2u))) return PRISM_ERR_NOMEM;
                            }
                            if (!str_append_cstr(name_buf, "._fields")) return PRISM_ERR_NOMEM;
                            if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", tail_start, end_l,
                                       ByteSpan{sig_buf.data, sig_buf.len}, default_band) < 0) return PRISM_ERR_NOMEM;
                        }

                        if (end_l > floor) floor = end_l;
                        idx = ti.semi + 1u;
                        continue;
                    }
                }
            }

            // Skip `friend ...;` inside class
            if (in_class && ct.kind == CPP_TOK_IDENT && span_eq_cstr(ctxt, "friend")) {
                size_t k = cur + 1u;
                while (k < hi && !cpp_tok_eq(norm, code_toks.data[k], ";") && !cpp_tok_eq(norm, code_toks.data[k], "{")) {
                    if (cpp_tok_eq(norm, code_toks.data[k], "(")) k = cpp_match_balanced(norm, code_toks, k, '(', ')', hi);
                    ++k;
                }
                if (k < hi && cpp_tok_eq(norm, code_toks.data[k], "{")) {
                    k = cpp_match_balanced(norm, code_toks, k, '{', '}', hi);
                }
                idx = k + 1u;
                continue;
            }

            // Scan forward to distinguish function vs variable/constant
            size_t k = cur;
            int64_t paren_idx = -1;
            int64_t paren_close = -1;
            bool eq_before_paren = false;
            bool has_op_name = false;
            op_buf.clear();
            ByteSpan wrapped_name{nullptr, 0};

            while (k < hi) {
                const CppTok& tk = code_toks.data[k];
                if (tk.kind == CPP_TOK_PREPROC) { ++k; continue; }
                ByteSpan tk_s = cpp_tok_text(norm, tk);
                if (tk.len == 1u && tk_s.ptr[0] == '[' && k + 1u < hi && cpp_tok_eq(norm, code_toks.data[k + 1u], "[")) {
                    k = cpp_match_balanced(norm, code_toks, k, '[', ']', hi) + 1u;
                    continue;
                }
                if (tk.kind == CPP_TOK_IDENT && cpp_is_attr_kw(tk_s) && k + 1u < hi && cpp_tok_eq(norm, code_toks.data[k + 1u], "(")) {
                    k = cpp_match_balanced(norm, code_toks, k + 1u, '(', ')', hi) + 1u;
                    continue;
                }
                if (tk.kind == CPP_TOK_IDENT && tk_s.len > 0u && tk_s.ptr[0] == '_') {
                    int64_t aend = cpp_leading_dunder_attr_end(norm, code_toks, k, hi);
                    if (aend != -1) { k = static_cast<size_t>(aend); continue; }
                }
                if (tk.kind == CPP_TOK_IDENT && k + 1u < hi && cpp_tok_eq(norm, code_toks.data[k + 1u], "(")) {
                    bool caps = cpp_is_caps_macro(tk_s);
                    bool maybe_upper = caps || (tk_s.len > 0u && (tk_s.ptr[0] >= 0x80u || prism::ds::is_ascii_upper(tk_s.ptr[0])));
                    if (maybe_upper) {
                        ByteSpan prev_t = (k > cur) ? cpp_tok_text(norm, code_toks.data[k - 1u]) : ByteSpan{nullptr, 0};
                        size_t end_p = cpp_match_balanced(norm, code_toks, k + 1u, '(', ')', hi);
                        if (!span_eq_cstr(prev_t, "::") && !span_eq_cstr(prev_t, "~") &&
                            end_p + 1u < hi && code_toks.data[end_p + 1u].start_line == code_toks.data[end_p].end_line) {
                            ByteSpan nxt_s = cpp_tok_text(norm, code_toks.data[end_p + 1u]);
                            if (!span_eq_cstr(nxt_s, "{") && !span_eq_cstr(nxt_s, ";") && !span_eq_cstr(nxt_s, ":") &&
                                !span_eq_cstr(nxt_s, "->") && !span_eq_cstr(nxt_s, "(") && !span_eq_cstr(nxt_s, "=")) {
                                if (caps) { k = end_p + 1u; continue; }
                                size_t j = end_p + 1u;
                                while (j < hi && code_toks.data[j].start_line == code_toks.data[end_p].end_line) {
                                    ByteSpan js = cpp_tok_text(norm, code_toks.data[j]);
                                    if (span_eq_cstr(js, "*") || span_eq_cstr(js, "&") || span_eq_cstr(js, "const") || span_eq_cstr(js, "volatile")) {
                                        ++j;
                                    } else break;
                                }
                                if (j + 1u < hi && code_toks.data[j].start_line == code_toks.data[end_p].end_line &&
                                    code_toks.data[j].kind == CPP_TOK_IDENT) {
                                    ByteSpan js = cpp_tok_text(norm, code_toks.data[j]);
                                    if (!cpp_is_qual_kw(js) && !span_eq_cstr(js, "requires") &&
                                        !cpp_is_non_func_name(js) && !cpp_is_caps_macro(js) &&
                                        cpp_tok_eq(norm, code_toks.data[j + 1u], "(")) {
                                        if (tk_s.ptr[0] >= 0x80u) { unsupported = true; return PRISM_ERR_UNSUPPORTED; }
                                        k = end_p + 1u;
                                        continue;
                                    }
                                }
                            }
                        }
                    }
                }
                if (tk.kind == CPP_TOK_IDENT && k > cur && k + 1u < hi && cpp_tok_eq(norm, code_toks.data[k + 1u], "(")) {
                    ByteSpan prev_t = cpp_tok_text(norm, code_toks.data[k - 1u]);
                    if (!span_eq_cstr(prev_t, "::") && !span_eq_cstr(prev_t, "~") && !cpp_is_caps_macro(tk_s)) {
                        size_t end_p = cpp_match_balanced(norm, code_toks, k + 1u, '(', ')', hi);
                        size_t j = end_p + 1u;
                        while (j < hi) {
                            if (code_toks.data[j].kind == CPP_TOK_PREPROC) { ++j; continue; }
                            ByteSpan js = cpp_tok_text(norm, code_toks.data[j]);
                            if (span_eq_cstr(js, "*") || span_eq_cstr(js, "&") || span_eq_cstr(js, "const") || span_eq_cstr(js, "volatile")) {
                                ++j;
                            } else break;
                        }
                        if (j + 1u < hi && code_toks.data[j].kind == CPP_TOK_IDENT) {
                            ByteSpan js = cpp_tok_text(norm, code_toks.data[j]);
                            if (!cpp_is_qual_kw(js) && !cpp_is_attr_kw(js) && !span_eq_cstr(js, "requires") &&
                                !cpp_is_non_func_name(js) && !cpp_is_attr_macro(js) && !cpp_is_caps_macro(js) &&
                                cpp_tok_eq(norm, code_toks.data[j + 1u], "(")) {
                                k = end_p + 1u;
                                continue;
                            }
                        }
                    }
                }
                if (tk.kind == CPP_TOK_IDENT && span_eq_cstr(tk_s, "operator")) {
                    size_t next_k = k;
                    if (!cpp_skip_operator_name(norm, code_toks, k, hi, op_buf, &next_k)) return PRISM_ERR_NOMEM;
                    has_op_name = true;
                    k = next_k;
                    continue;
                }
                if (tk.kind == CPP_TOK_IDENT &&
                    (span_eq_cstr(tk_s, "enum") || span_eq_cstr(tk_s, "struct") || span_eq_cstr(tk_s, "union")) &&
                    k + 1u < hi && cpp_tok_eq(norm, code_toks.data[k + 1u], "{")) {
                    size_t end_tag = cpp_match_balanced(norm, code_toks, k + 1u, '{', '}', hi);
                    if (end_tag + 1u < hi && !cpp_tok_eq(norm, code_toks.data[end_tag + 1u], ";")) {
                        k = end_tag + 1u;
                        continue;
                    }
                }
                if (tk.len == 1u) {
                    uint8_t c = tk_s.ptr[0];
                    if (c == '<') { k = cpp_skip_angles(norm, code_toks, k, hi) + 1u; continue; }
                    if (c == '[') { k = cpp_match_balanced(norm, code_toks, k, '[', ']', hi) + 1u; continue; }
                    if (c == '=') { eq_before_paren = true; break; }
                    if (c == ';' || c == '{') break;
                    if (c == '(') {
                        paren_idx = static_cast<int64_t>(k);
                        paren_close = static_cast<int64_t>(cpp_match_balanced(norm, code_toks, k, '(', ')', hi));
                        size_t nxt = static_cast<size_t>(paren_close) + 1u;
                        while (nxt < hi && code_toks.data[nxt].kind == CPP_TOK_PREPROC) ++nxt;
                        size_t id_cnt = 0u;
                        ByteSpan last_id{nullptr, 0};
                        bool all_id_comma = true;
                        for (size_t m = static_cast<size_t>(paren_idx) + 1u; m < static_cast<size_t>(paren_close); ++m) {
                            if (code_toks.data[m].kind == CPP_TOK_IDENT) {
                                ++id_cnt;
                                last_id = cpp_tok_text(norm, code_toks.data[m]);
                            } else if (!cpp_tok_eq(norm, code_toks.data[m], ",")) {
                                all_id_comma = false;
                                break;
                            }
                        }
                        if (id_cnt >= 1u && id_cnt <= 4u && all_id_comma &&
                            paren_idx > static_cast<int64_t>(cur) &&
                            code_toks.data[paren_idx - 1].kind == CPP_TOK_IDENT &&
                            nxt < hi && cpp_tok_eq(norm, code_toks.data[nxt], "(")) {
                            wrapped_name = last_id;
                            paren_idx = static_cast<int64_t>(nxt);
                            paren_close = static_cast<int64_t>(cpp_match_balanced(norm, code_toks, nxt, '(', ')', hi));
                        }
                        break;
                    }
                }
                ++k;
            }

            // Function-pointer declarator
            ByteSpan fnptr_name{nullptr, 0};
            if (paren_idx != -1 && !eq_before_paren && wrapped_name.len == 0u &&
                static_cast<size_t>(paren_close) + 1u < hi &&
                cpp_tok_eq(norm, code_toks.data[paren_close + 1], "(")) {
                size_t j = static_cast<size_t>(paren_idx) + 1u;
                while (j < static_cast<size_t>(paren_close) &&
                       (code_toks.data[j].kind == CPP_TOK_IDENT || cpp_tok_eq(norm, code_toks.data[j], "::"))) {
                    ++j;
                }
                if (j < static_cast<size_t>(paren_close) &&
                    (cpp_tok_eq(norm, code_toks.data[j], "*") || cpp_tok_eq(norm, code_toks.data[j], "^"))) {
                    while (j < static_cast<size_t>(paren_close) &&
                           (cpp_tok_eq(norm, code_toks.data[j], "*") || cpp_tok_eq(norm, code_toks.data[j], "^") ||
                            cpp_tok_eq(norm, code_toks.data[j], "const") || cpp_tok_eq(norm, code_toks.data[j], "volatile"))) {
                        ++j;
                    }
                    if (j < static_cast<size_t>(paren_close) && code_toks.data[j].kind == CPP_TOK_IDENT) {
                        fnptr_name = cpp_tok_text(norm, code_toks.data[j]);
                    }
                }
            }

            bool is_func = false;
            size_t func_end_idx = k;
            uint32_t func_sig_end_line = code_toks.data[k < hi ? k : (hi - 1u)].end_line;

            if (paren_idx != -1 && !eq_before_paren) {
                size_t after = static_cast<size_t>(paren_close) + 1u;
                bool saw_func_qual = false;
                bool saw_func_try = false;
                while (after < hi) {
                    const CppTok& at = code_toks.data[after];
                    if (at.kind == CPP_TOK_PREPROC) {
                        ByteSpan apk = cpp_preproc_kind(norm, at);
                        if (span_eq_cstr(apk, "else") || span_eq_cstr(apk, "elif")) {
                            int32_t pdepth = 1;
                            ++after;
                            while (after < hi && pdepth > 0) {
                                if (code_toks.data[after].kind == CPP_TOK_PREPROC) {
                                    ByteSpan pk = cpp_preproc_kind(norm, code_toks.data[after]);
                                    if (span_eq_cstr(pk, "if") || span_eq_cstr(pk, "ifdef") || span_eq_cstr(pk, "ifndef")) ++pdepth;
                                    else if (span_eq_cstr(pk, "endif")) --pdepth;
                                }
                                ++after;
                            }
                            continue;
                        }
                        ++after;
                        continue;
                    }
                    ByteSpan ats = cpp_tok_text(norm, at);
                    if (at.len == 1u && ats.ptr[0] == '[' && after + 1u < hi && cpp_tok_eq(norm, code_toks.data[after + 1u], "[")) {
                        after = cpp_match_balanced(norm, code_toks, after, '[', ']', hi) + 1u;
                        continue;
                    }
                    if (at.kind == CPP_TOK_IDENT && cpp_is_qual_kw(ats)) {
                        saw_func_qual = true;
                        ++after;
                        if ((span_eq_cstr(ats, "noexcept") || span_eq_cstr(ats, "throw")) &&
                            after < hi && cpp_tok_eq(norm, code_toks.data[after], "(")) {
                            after = cpp_match_balanced(norm, code_toks, after, '(', ')', hi) + 1u;
                        }
                        continue;
                    }
                    if (at.kind == CPP_TOK_IDENT && cpp_is_attr_kw(ats) &&
                        after + 1u < hi && cpp_tok_eq(norm, code_toks.data[after + 1u], "(")) {
                        after = cpp_match_balanced(norm, code_toks, after + 1u, '(', ')', hi) + 1u;
                        continue;
                    }
                    if (at.kind == CPP_TOK_IDENT &&
                        ((ats.starts_with("__", 2u) && ats.len > 2u) || cpp_is_under_attr(ats))) {
                        ++after;
                        if (after < hi && cpp_tok_eq(norm, code_toks.data[after], "(")) {
                            after = cpp_match_balanced(norm, code_toks, after, '(', ')', hi) + 1u;
                        }
                        continue;
                    }
                    if (at.kind == CPP_TOK_IDENT && cpp_is_caps_macro(ats) &&
                        after + 1u < hi && cpp_tok_eq(norm, code_toks.data[after + 1u], "(") &&
                        !(!in_class && paren_idx - 1 == static_cast<int64_t>(cur) &&
                          cpp_is_caps_macro(cpp_tok_text(norm, code_toks.data[cur])))) {
                        after = cpp_match_balanced(norm, code_toks, after + 1u, '(', ')', hi) + 1u;
                        continue;
                    }
                    if (at.kind == CPP_TOK_IDENT &&
                        (cpp_is_caps_macro(ats) ||
                         (find_byte(ats, '_', 0u) != static_cast<size_t>(-1) &&
                          !span_eq_cstr(ats, "if") && !span_eq_cstr(ats, "for") && !span_eq_cstr(ats, "while") &&
                          !span_eq_cstr(ats, "switch") && !span_eq_cstr(ats, "return"))) &&
                        after + 1u < hi) {
                        ByteSpan n1 = cpp_tok_text(norm, code_toks.data[after + 1u]);
                        bool ok_suf = span_eq_cstr(n1, "{") || span_eq_cstr(n1, ";") || span_eq_cstr(n1, ":") ||
                                      span_eq_cstr(n1, "try") || cpp_is_qual_kw(n1);
                        if (!ok_suf && (cpp_is_caps_macro(n1) || find_byte(n1, '_', 0u) != static_cast<size_t>(-1)) &&
                            after + 2u < hi) {
                            ByteSpan n2 = cpp_tok_text(norm, code_toks.data[after + 2u]);
                            ok_suf = span_eq_cstr(n2, "{") || span_eq_cstr(n2, ";") || span_eq_cstr(n2, ":") ||
                                     span_eq_cstr(n2, "try") || span_eq_cstr(n2, "(");
                        }
                        if (ok_suf) { ++after; continue; }
                    }
                    if (span_eq_cstr(ats, "&") || span_eq_cstr(ats, "&&")) {
                        saw_func_qual = true;
                        ++after;
                        continue;
                    }
                    if (at.kind == CPP_TOK_IDENT && span_eq_cstr(ats, "requires")) {
                        saw_func_qual = true;
                        after = cpp_skip_requires_clause(norm, code_toks, after, hi);
                        continue;
                    }
                    if (span_eq_cstr(ats, "->")) {
                        saw_func_qual = true;
                        ++after;
                        while (after < hi && !cpp_tok_eq(norm, code_toks.data[after], "{") &&
                               !cpp_tok_eq(norm, code_toks.data[after], ";") && !cpp_tok_eq(norm, code_toks.data[after], "=")) {
                            if (cpp_tok_eq(norm, code_toks.data[after], "<")) {
                                after = cpp_skip_angles(norm, code_toks, after, hi);
                            } else if (cpp_tok_eq(norm, code_toks.data[after], "(")) {
                                after = cpp_match_balanced(norm, code_toks, after, '(', ')', hi);
                            } else if (code_toks.data[after].kind == CPP_TOK_IDENT) {
                                ByteSpan rt = cpp_tok_text(norm, code_toks.data[after]);
                                if (span_eq_cstr(rt, "override") || span_eq_cstr(rt, "final") || span_eq_cstr(rt, "requires")) break;
                            }
                            ++after;
                        }
                        continue;
                    }
                    if (at.kind == CPP_TOK_IDENT && span_eq_cstr(ats, "try")) {
                        saw_func_qual = true;
                        saw_func_try = true;
                        ++after;
                        continue;
                    }
                    if (span_eq_cstr(ats, ":")) {
                        saw_func_qual = true;
                        ++after;
                        while (after < hi) {
                            if (code_toks.data[after].kind == CPP_TOK_PREPROC) { ++after; continue; }
                            size_t init_start = after;
                            while (after < hi &&
                                   (code_toks.data[after].kind == CPP_TOK_IDENT ||
                                    cpp_tok_eq(norm, code_toks.data[after], "::") ||
                                    cpp_tok_eq(norm, code_toks.data[after], "<"))) {
                                if (cpp_tok_eq(norm, code_toks.data[after], "<")) {
                                    after = cpp_skip_angles(norm, code_toks, after, hi) + 1u;
                                } else {
                                    ++after;
                                }
                            }
                            if (after == init_start) break;
                            if (after < hi && cpp_tok_eq(norm, code_toks.data[after], "(")) {
                                after = cpp_match_balanced(norm, code_toks, after, '(', ')', hi) + 1u;
                            } else if (after < hi && cpp_tok_eq(norm, code_toks.data[after], "{")) {
                                after = cpp_match_balanced(norm, code_toks, after, '{', '}', hi) + 1u;
                            }
                            if (after < hi && cpp_tok_eq(norm, code_toks.data[after], "...")) ++after;
                            while (after < hi && code_toks.data[after].kind == CPP_TOK_PREPROC) {
                                ByteSpan pk0 = cpp_preproc_kind(norm, code_toks.data[after]);
                                if (span_eq_cstr(pk0, "else") || span_eq_cstr(pk0, "elif")) {
                                    int32_t pdepth = 1;
                                    ++after;
                                    while (after < hi && pdepth > 0) {
                                        if (code_toks.data[after].kind == CPP_TOK_PREPROC) {
                                            ByteSpan pk = cpp_preproc_kind(norm, code_toks.data[after]);
                                            if (span_eq_cstr(pk, "if") || span_eq_cstr(pk, "ifdef") || span_eq_cstr(pk, "ifndef")) ++pdepth;
                                            else if (span_eq_cstr(pk, "endif")) --pdepth;
                                        }
                                        ++after;
                                    }
                                    continue;
                                }
                                ++after;
                            }
                            if (after < hi && cpp_tok_eq(norm, code_toks.data[after], ",")) {
                                ++after;
                                continue;
                            }
                            break;
                        }
                        continue;
                    }
                    break;
                }

                // Classic K&R C function definition
                if (!in_class && after < hi && code_toks.data[after].kind == CPP_TOK_IDENT &&
                    paren_close > paren_idx + 1) {
                    bool all_kr_params = true;
                    for (size_t m = static_cast<size_t>(paren_idx) + 1u; m < static_cast<size_t>(paren_close); ++m) {
                        if (code_toks.data[m].kind != CPP_TOK_IDENT && !cpp_tok_eq(norm, code_toks.data[m], ",")) {
                            all_kr_params = false;
                            break;
                        }
                    }
                    if (all_kr_params) {
                        size_t kr = after;
                        bool saw_semi = false;
                        while (kr < hi && !cpp_tok_eq(norm, code_toks.data[kr], "{") &&
                               !cpp_tok_eq(norm, code_toks.data[kr], "=") && !cpp_tok_eq(norm, code_toks.data[kr], "(")) {
                            if (cpp_tok_eq(norm, code_toks.data[kr], ";")) saw_semi = true;
                            ++kr;
                        }
                        if (saw_semi && kr < hi && cpp_tok_eq(norm, code_toks.data[kr], "{")) after = kr;
                    }
                }

                if (after < hi && cpp_tok_eq(norm, code_toks.data[after], "{")) {
                    is_func = true;
                    func_sig_end_line = code_toks.data[after].start_line;
                    func_end_idx = cpp_match_balanced(norm, code_toks, after, '{', '}', hi);
                    if (saw_func_try) {
                        size_t cj = func_end_idx + 1u;
                        while (cj < hi) {
                            while (cj < hi && code_toks.data[cj].kind == CPP_TOK_PREPROC) ++cj;
                            if (cj < hi && code_toks.data[cj].kind == CPP_TOK_IDENT && cpp_tok_eq(norm, code_toks.data[cj], "catch")) {
                                size_t ck = cj + 1u;
                                while (ck < hi && code_toks.data[ck].kind == CPP_TOK_PREPROC) ++ck;
                                if (ck < hi && cpp_tok_eq(norm, code_toks.data[ck], "(")) {
                                    ck = cpp_match_balanced(norm, code_toks, ck, '(', ')', hi) + 1u;
                                }
                                while (ck < hi && code_toks.data[ck].kind == CPP_TOK_PREPROC) ++ck;
                                if (ck < hi && cpp_tok_eq(norm, code_toks.data[ck], "{")) {
                                    func_end_idx = cpp_match_balanced(norm, code_toks, ck, '{', '}', hi);
                                    cj = func_end_idx + 1u;
                                    continue;
                                }
                            }
                            break;
                        }
                    }
                } else if (after < hi && cpp_tok_eq(norm, code_toks.data[after], "=")) {
                    if (after + 1u < hi) {
                        ByteSpan rhs = cpp_tok_text(norm, code_toks.data[after + 1u]);
                        if (span_eq_cstr(rhs, "default") || span_eq_cstr(rhs, "delete") || span_eq_cstr(rhs, "0")) {
                            is_func = true;
                            size_t semi = after + 2u;
                            while (semi < hi && !cpp_tok_eq(norm, code_toks.data[semi], ";")) ++semi;
                            func_end_idx = semi < hi ? semi : (hi - 1u);
                            func_sig_end_line = code_toks.data[func_end_idx].end_line;
                        }
                    }
                } else if (after < hi && cpp_tok_eq(norm, code_toks.data[after], ";")) {
                    bool looks_like_var_init = false;
                    if (!saw_func_qual && paren_idx + 1 < paren_close) {
                        uint8_t fk = code_toks.data[paren_idx + 1].kind;
                        if (fk == CPP_TOK_STRING || fk == CPP_TOK_NUMBER) looks_like_var_init = true;
                    }
                    if (!looks_like_var_init) {
                        is_func = true;
                        func_end_idx = after;
                        func_sig_end_line = code_toks.data[after].end_line;
                    }
                }
            }

            // Semicolon-free declaration macro
            if (!is_func && paren_idx != -1 && !eq_before_paren && paren_idx - 1 >= static_cast<int64_t>(cur)) {
                const CppTok& macro_tok = code_toks.data[paren_idx - 1];
                ByteSpan ms = cpp_tok_text(norm, macro_tok);
                size_t nxt = static_cast<size_t>(paren_close) + 1u;
                while (nxt < hi && code_toks.data[nxt].kind == CPP_TOK_PREPROC) ++nxt;
                ByteSpan nxt_text = (nxt < hi) ? cpp_tok_text(norm, code_toks.data[nxt]) : ByteSpan{nullptr, 0};
                bool is_bare_macro_call = (!in_class && paren_idx - 1 == static_cast<int64_t>(cur) &&
                                           (nxt >= hi || code_toks.data[nxt].start_line > code_toks.data[paren_close].end_line));
                bool has_alpha = false;
                for (size_t c = 0u; c < ms.len;) {
                    uint32_t cp = (ms.ptr[c] < 0x80u) ? static_cast<uint32_t>(ms.ptr[c++]) : prism::ds::utf8_next(ms.ptr, ms.len, c);
                    if (uc.is_alpha(cp)) { has_alpha = true; break; }
                    if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
                }
                bool bad_nxt = span_eq_cstr(nxt_text, ";") || span_eq_cstr(nxt_text, "{") || span_eq_cstr(nxt_text, "=") ||
                               span_eq_cstr(nxt_text, "->") || span_eq_cstr(nxt_text, ":") || span_eq_cstr(nxt_text, "&") ||
                               span_eq_cstr(nxt_text, "&&") || span_eq_cstr(nxt_text, ",") || span_eq_cstr(nxt_text, "[") ||
                               span_eq_cstr(nxt_text, "(") || span_eq_cstr(nxt_text, ".");
                if (macro_tok.kind == CPP_TOK_IDENT && wrapped_name.len == 0u &&
                    (cpp_is_caps_macro(ms) || is_bare_macro_call) && has_alpha &&
                    static_cast<size_t>(paren_close) < hi && cpp_tok_eq(norm, code_toks.data[paren_close], ")") &&
                    !bad_nxt && (!cpp_is_qual_kw(nxt_text) || is_bare_macro_call) && !span_eq_cstr(nxt_text, "requires")) {
                    uint32_t end_l = code_toks.data[paren_close].end_line;
                    if (!in_class) {
                        uint32_t s_line = 0u;
                        ByteSpan doc{nullptr, 0};
                        if (!attached_doc(code_toks.data[decl_start].start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                        if (!cpp_sig_text(src, lines, code_toks.data[decl_start].start_line, end_l, doc, sig_buf)) return PRISM_ERR_NOMEM;
                        if (!pref_name(ms)) return PRISM_ERR_NOMEM;
                        if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", s_line, end_l,
                                   ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                    }
                    if (end_l > floor) floor = end_l;
                    idx = static_cast<size_t>(paren_close) + 1u;
                    continue;
                }
            }

            if (is_func) {
                Buf<ByteSpan> qparts;
                auto collect_back_qual = [&](int64_t start_q) noexcept -> bool {
                    qparts.clear();
                    int64_t qq = start_q;
                    while (qq >= static_cast<int64_t>(cur) && cpp_tok_eq(norm, code_toks.data[qq], "::")) {
                        --qq;
                        if (qq >= static_cast<int64_t>(cur) && cpp_tok_eq(norm, code_toks.data[qq], ">")) {
                            int32_t d = 1;
                            --qq;
                            while (qq >= static_cast<int64_t>(cur) && d > 0) {
                                if (cpp_tok_eq(norm, code_toks.data[qq], ">")) ++d;
                                else if (cpp_tok_eq(norm, code_toks.data[qq], "<")) --d;
                                --qq;
                            }
                        }
                        if (qq >= static_cast<int64_t>(cur) && code_toks.data[qq].kind == CPP_TOK_IDENT) {
                            if (!qparts.push(cpp_tok_text(norm, code_toks.data[qq]))) return false;
                            --qq;
                        } else {
                            break;
                        }
                    }
                    for (size_t a = 0u; a < qparts.len / 2u; ++a) {
                        ByteSpan sw = qparts.data[a];
                        qparts.data[a] = qparts.data[qparts.len - 1u - a];
                        qparts.data[qparts.len - 1u - a] = sw;
                    }
                    return true;
                };

                Buf<uint8_t> fn_name;
                if (has_op_name) {
                    int64_t op_pos = paren_idx - 1;
                    while (op_pos >= static_cast<int64_t>(cur) && !cpp_tok_eq(norm, code_toks.data[op_pos], "operator")) --op_pos;
                    if (!collect_back_qual(op_pos - 1)) return PRISM_ERR_NOMEM;
                    for (size_t pi = 0u; pi < qparts.len; ++pi) {
                        if (!str_append_span(fn_name, qparts.data[pi]) || !fn_name.push('.')) return PRISM_ERR_NOMEM;
                    }
                    if (!str_append_bytes(fn_name, op_buf.data, op_buf.len)) return PRISM_ERR_NOMEM;
                } else {
                    int64_t q = paren_idx - 1;
                    if (q >= static_cast<int64_t>(cur) && cpp_tok_eq(norm, code_toks.data[q], ">")) {
                        int32_t d = 1;
                        --q;
                        while (q >= static_cast<int64_t>(cur) && d > 0) {
                            if (cpp_tok_eq(norm, code_toks.data[q], ">")) ++d;
                            else if (cpp_tok_eq(norm, code_toks.data[q], "<")) --d;
                            --q;
                        }
                    }
                    if (wrapped_name.len > 0u && q >= static_cast<int64_t>(cur) && cpp_tok_eq(norm, code_toks.data[q], ")")) {
                        if (!str_append_span(fn_name, wrapped_name)) return PRISM_ERR_NOMEM;
                    } else if (q >= static_cast<int64_t>(cur) && code_toks.data[q].kind == CPP_TOK_IDENT) {
                        ByteSpan base = cpp_tok_text(norm, code_toks.data[q]);
                        --q;
                        bool is_dtor = false;
                        if (q >= static_cast<int64_t>(cur) && cpp_tok_eq(norm, code_toks.data[q], "~")) {
                            is_dtor = true;
                            --q;
                        }
                        if (!collect_back_qual(q)) return PRISM_ERR_NOMEM;
                        for (size_t pi = 0u; pi < qparts.len; ++pi) {
                            if (!str_append_span(fn_name, qparts.data[pi]) || !fn_name.push('.')) return PRISM_ERR_NOMEM;
                        }
                        if (is_dtor && !fn_name.push('~')) return PRISM_ERR_NOMEM;
                        if (!str_append_span(fn_name, base)) return PRISM_ERR_NOMEM;
                    }
                }

                // short_fn = fn_name.rsplit(".", 1)[-1].lstrip("~")
                ByteSpan fn_sp{fn_name.data, fn_name.len};
                size_t last_dot = static_cast<size_t>(-1);
                for (size_t c = fn_sp.len; c > 0u; --c) {
                    if (fn_sp.ptr[c - 1u] == '.') { last_dot = c - 1u; break; }
                }
                ByteSpan short_fn = (last_dot == static_cast<size_t>(-1)) ? fn_sp
                    : ByteSpan{fn_sp.ptr + last_dot + 1u, fn_sp.len - (last_dot + 1u)};
                while (short_fn.len > 0u && short_fn.ptr[0] == '~') { ++short_fn.ptr; --short_fn.len; }

                if (fn_sp.len > 0u && !cpp_is_non_func_name(short_fn)) {
                    uint32_t s_line = 0u;
                    ByteSpan doc{nullptr, 0};
                    if (!attached_doc(code_toks.data[decl_start].start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                    uint32_t end_l = code_toks.data[func_end_idx].end_line;
                    if (!cpp_sig_text(src, lines, code_toks.data[decl_start].start_line, func_sig_end_line, doc, sig_buf)) {
                        return PRISM_ERR_NOMEM;
                    }
                    if (!pref_name(fn_sp)) return PRISM_ERR_NOMEM;
                    if (add_ev(ByteSpan{name_buf.data, name_buf.len}, in_class ? "method" : "func",
                               s_line, end_l, ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                    if (end_l > floor) floor = end_l;
                } else if (!in_class && prefix.len == 0u &&
                           (span_eq_cstr(short_fn, "switch") || span_eq_cstr(short_fn, "if") ||
                            span_eq_cstr(short_fn, "for") || span_eq_cstr(short_fn, "while"))) {
                    uint32_t s_line = 0u;
                    ByteSpan doc{nullptr, 0};
                    if (!attached_doc(code_toks.data[decl_start].start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                    uint32_t end_l = code_toks.data[func_end_idx].end_line;
                    if (end_l >= s_line + 15u) {
                        if (!cpp_sig_text(src, lines, code_toks.data[decl_start].start_line, func_sig_end_line, doc, sig_buf)) {
                            return PRISM_ERR_NOMEM;
                        }
                        name_buf.clear();
                        if (!str_append_span(name_buf, short_fn) || !str_append_cstr(name_buf, "_L") ||
                            !str_append_u32_dec(name_buf, s_line)) return PRISM_ERR_NOMEM;
                        if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "block", s_line, end_l,
                                   ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                        if (end_l > floor) floor = end_l;
                    }
                }
                idx = func_end_idx + 1u;
                continue;
            }

            // Variable / constant / class field: scan to `;`
            size_t scan = k;
            while (scan < hi && !cpp_tok_eq(norm, code_toks.data[scan], ";")) {
                if (cpp_tok_eq(norm, code_toks.data[scan], "{")) scan = cpp_match_balanced(norm, code_toks, scan, '{', '}', hi);
                else if (cpp_tok_eq(norm, code_toks.data[scan], "(")) scan = cpp_match_balanced(norm, code_toks, scan, '(', ')', hi);
                else if (cpp_tok_eq(norm, code_toks.data[scan], "[")) scan = cpp_match_balanced(norm, code_toks, scan, '[', ']', hi);
                ++scan;
            }
            size_t end_idx = scan < hi ? scan : (hi - 1u);
            uint32_t end_l = code_toks.data[end_idx].end_line;

            if (fnptr_name.len > 0u && in_class) {
                uint32_t decl_l = code_toks.data[decl_start].start_line;
                uint32_t s_line = 0u;
                ByteSpan doc{nullptr, 0};
                if (!attached_doc(decl_l, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                if (!cpp_sig_text(src, lines, decl_l, end_l, doc, sig_buf)) return PRISM_ERR_NOMEM;
                if (!pref_name(fnptr_name)) return PRISM_ERR_NOMEM;
                int64_t ev_idx = add_ev(ByteSpan{name_buf.data, name_buf.len}, "method", s_line, end_l,
                                        ByteSpan{sig_buf.data, sig_buf.len}, -1);
                if (ev_idx < 0) return PRISM_ERR_NOMEM;
                b.evs.data[ev_idx].is_fnptr = 1u;
                if (end_l > floor) floor = end_l;
                idx = scan + 1u;
                continue;
            }

            bool has_ce = false, has_static = false;
            size_t d_hi = (k + 1u < hi) ? (k + 1u) : hi;
            for (size_t di = cur; di < d_hi; ++di) {
                ByteSpan ds = cpp_tok_text(norm, code_toks.data[di]);
                if (span_eq_cstr(ds, "constexpr") || span_eq_cstr(ds, "consteval") || span_eq_cstr(ds, "constinit")) has_ce = true;
                if (span_eq_cstr(ds, "static")) has_static = true;
            }
            if (!in_class || (has_ce && has_static)) {
                ByteSpan var_name = fnptr_name;
                int64_t j = static_cast<int64_t>(k) - 1;
                while (j >= static_cast<int64_t>(cur) && var_name.len == 0u) {
                    const CppTok& tj = code_toks.data[j];
                    if (cpp_tok_eq(norm, tj, "]")) {
                        int32_t d = 1;
                        --j;
                        while (j >= static_cast<int64_t>(cur) && d > 0) {
                            if (cpp_tok_eq(norm, code_toks.data[j], "]")) ++d;
                            else if (cpp_tok_eq(norm, code_toks.data[j], "[")) --d;
                            --j;
                        }
                        continue;
                    }
                    if (tj.kind == CPP_TOK_IDENT) {
                        ByteSpan js = cpp_tok_text(norm, tj);
                        if (!span_eq_cstr(js, "const") && !span_eq_cstr(js, "volatile") && !span_eq_cstr(js, "noexcept")) {
                            var_name = js;
                            break;
                        }
                    }
                    --j;
                }
                if (var_name.len > 0u) {
                    uint32_t s_line = 0u;
                    ByteSpan doc{nullptr, 0};
                    if (!attached_doc(code_toks.data[decl_start].start_line, floor, &s_line, &doc)) return PRISM_ERR_NOMEM;
                    uint32_t sig_end = code_toks.data[decl_start].start_line;
                    ByteSpan sl_tr = trim_py_space(line_at(src, lines, sig_end - 1u));
                    tmp_buf.clear();
                    if (!str_append_span(tmp_buf, sl_tr)) return PRISM_ERR_NOMEM;
                    if (end_l > sig_end && !str_append_cstr(tmp_buf, " ...")) return PRISM_ERR_NOMEM;
                    if (doc.len > 0u && prism::ds::utf8_codepoint_len(sl_tr.ptr, sl_tr.len) < 70u) {
                        if (!str_append_cstr(tmp_buf, "  // ") || !str_append_span(tmp_buf, doc)) return PRISM_ERR_NOMEM;
                    }
                    if (!clip_sig(ByteSpan{tmp_buf.data, tmp_buf.len}, sig_buf)) return PRISM_ERR_NOMEM;
                    if (!pref_name(var_name)) return PRISM_ERR_NOMEM;
                    if (add_ev(ByteSpan{name_buf.data, name_buf.len}, "const", s_line, end_l,
                               ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                    if (end_l > floor) floor = end_l;
                }
            }
            idx = scan + 1u;
        }
        return PRISM_OK;
    }
};

inline PrismStatus extract_cpp_poly(
    ByteSpan path,
    ByteSpan src,
    const Buf<LineSpan>& lines,
    bool src_all_lf,
    int8_t explicit_band,
    UniCheck& uc,
    PolyBuilder& b
) noexcept {
    if (lines.len == 0u) return PRISM_OK;
    Buf<uint8_t> norm_owned;
    ByteSpan norm{nullptr, 0};
    if (!build_norm_lf_source(src, lines, src_all_lf, norm_owned, &norm)) return PRISM_ERR_NOMEM;

    Buf<CppTok> code_toks, comments;
    if (!cpp_tokenize(norm, code_toks, comments, uc)) return PRISM_ERR_NOMEM;
    if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;

    Buf<uint8_t> has_code_line;
    if (!has_code_line.resize_zero(lines.len + 1u)) return PRISM_ERR_NOMEM;
    for (size_t i = 0u; i < code_toks.len; ++i) {
        uint32_t s1 = code_toks.data[i].start_line;
        uint32_t e1 = code_toks.data[i].end_line;
        if (e1 > lines.len) e1 = static_cast<uint32_t>(lines.len);
        for (uint32_t ln = s1; ln <= e1; ++ln) has_code_line.data[ln] = 1u;
    }

    Buf<uint32_t> comment_by_end;
    if (!comment_by_end.reserve(lines.len + 1u)) return PRISM_ERR_NOMEM;
    comment_by_end.len = lines.len + 1u;
    for (size_t i = 0u; i <= lines.len; ++i) comment_by_end.data[i] = PRISM_NONE_U32;
    Buf<uint32_t> standalone_idxs;
    for (size_t i = 0u; i < comments.len; ++i) {
        const CppTok& c = comments.data[i];
        bool standalone = true;
        uint32_t e1 = c.end_line <= lines.len ? c.end_line : static_cast<uint32_t>(lines.len);
        for (uint32_t ln = c.start_line; ln <= e1; ++ln) {
            if (has_code_line.data[ln]) { standalone = false; break; }
        }
        if (standalone) {
            if (!standalone_idxs.push(static_cast<uint32_t>(i))) return PRISM_ERR_NOMEM;
            if (c.end_line <= lines.len) comment_by_end.data[c.end_line] = static_cast<uint32_t>(i);
        }
    }

    int8_t default_band = explicit_band;
    if (default_band < 0) {
        prism::skel::PathBandInfo pinfo{};
        if (!prism::skel::init_path_band_info(path, &pinfo)) return PRISM_ERR_NOMEM;
        default_band = static_cast<int8_t>(pinfo.base_band);
    }
    int8_t type_band = (explicit_band >= 0) ? explicit_band
        : ((default_band == static_cast<int8_t>(PRISM_BAND_MODEL)) ? static_cast<int8_t>(PRISM_BAND_TYPES) : default_band);

    // Top-of-file header doc/comment preamble
    size_t start_idx = 0u;
    uint32_t top_floor = 0u;
    ByteSpan guard_name{nullptr, 0};
    size_t first_non_pre = 0u;
    while (first_non_pre < code_toks.len) {
        const CppTok& t = code_toks.data[first_non_pre];
        if (t.kind != CPP_TOK_PREPROC) break;
        ByteSpan d = cpp_preproc_kind(norm, t);
        if (span_eq_cstr(d, "pragma")) { ++first_non_pre; continue; }
        if (span_eq_cstr(d, "ifndef") && guard_name.len == 0u && first_non_pre + 1u < code_toks.len) {
            ByteSpan ifn{nullptr, 0};
            const CppTok& nxt = code_toks.data[first_non_pre + 1u];
            bool ifn_ok = cpp_match_ifndef(cpp_tok_text(norm, t), uc, &ifn);
            if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;
            if (ifn_ok &&
                nxt.kind == CPP_TOK_PREPROC && span_eq_cstr(cpp_preproc_kind(norm, nxt), "define")) {
                ByteSpan nt = cpp_tok_text(norm, nxt);
                size_t nl_p = find_byte(nt, '\n', 0u);
                ByteSpan nfl = (nl_p == static_cast<size_t>(-1)) ? nt : ByteSpan{nt.ptr, nl_p};
                ByteSpan dn{nullptr, 0}, db{nullptr, 0};
                if (cpp_match_define_first(nfl, &dn, &db) && dn == ifn && trim_py_space(db).len == 0u) {
                    guard_name = ifn;
                    first_non_pre += 2u;
                    continue;
                }
            }
        }
        break;
    }

    CppCtx ctx{path, src, lines, norm, code_toks, comments, comment_by_end, default_band, type_band, guard_name, uc, b, false};

    uint32_t boundary_line = (first_non_pre < code_toks.len)
        ? code_toks.data[first_non_pre].start_line
        : static_cast<uint32_t>(lines.len + 1u);
    Buf<uint32_t> pre_comments;
    for (size_t i = 0u; i < standalone_idxs.len; ++i) {
        uint32_t ci = standalone_idxs.data[i];
        if (comments.data[ci].end_line < boundary_line) {
            if (!pre_comments.push(ci)) return PRISM_ERR_NOMEM;
        }
    }
    Buf<uint8_t> sig_buf;
    if (pre_comments.len > 0u) {
        uint32_t last_pre = 0u;
        uint32_t first_pre = 0xFFFFFFFFu;
        for (size_t i = 0u; i < pre_comments.len; ++i) {
            const CppTok& c = comments.data[pre_comments.data[i]];
            if (c.end_line > last_pre) last_pre = c.end_line;
            if (c.start_line < first_pre) first_pre = c.start_line;
        }
        for (size_t k = 0u; k < first_non_pre; ++k) {
            if (code_toks.data[k].end_line > last_pre) last_pre = code_toks.data[k].end_line;
            if (code_toks.data[k].start_line < first_pre) first_pre = code_toks.data[k].start_line;
        }
        bool next_is_preproc = (first_non_pre < code_toks.len && code_toks.data[first_non_pre].kind == CPP_TOK_PREPROC);
        bool has_gap = (boundary_line > last_pre + 1u);
        bool has_top_preproc = (first_non_pre > 0u);
        if (has_top_preproc || next_is_preproc || has_gap || first_non_pre >= code_toks.len) {
            ByteSpan doc_sum{nullptr, 0};
            for (size_t i = 0u; i < pre_comments.len; ++i) {
                ByteSpan cl = cpp_clean_comment_line(cpp_tok_text(norm, comments.data[pre_comments.data[i]]));
                if (cl.len > 0u) { doc_sum = cl; break; }
            }
            ByteSpan eff_doc = (doc_sum.len > 0u) ? doc_sum : trim_py_space(line_at(src, lines, first_pre - 1u));
            if (!clip_sig(eff_doc, sig_buf)) return PRISM_ERR_NOMEM;
            if (ctx.add_ev(prism::ds::cspan("__doc__"), "doc", first_pre, last_pre,
                           ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
            top_floor = last_pre;
            start_idx = first_non_pre;
        }
    } else if (first_non_pre > 0u) {
        start_idx = first_non_pre;
        top_floor = code_toks.data[first_non_pre - 1u].end_line;
    }

    PrismStatus st = ctx.parse_scope(start_idx, code_toks.len, ByteSpan{nullptr, 0}, false, top_floor, 0u);
    if (st != PRISM_OK) return st;

    if (b.evs.len == 0u) {
        for (size_t k = 0u; k < lines.len; ++k) {
            ByteSpan tr = trim_py_space(line_at(src, lines, k));
            if (tr.len > 0u) {
                if (!clip_sig(tr, sig_buf)) return PRISM_ERR_NOMEM;
                if (ctx.add_ev(prism::ds::cspan("__file__"), "file", 1u, static_cast<uint32_t>(lines.len),
                               ByteSpan{sig_buf.data, sig_buf.len}, -1) < 0) return PRISM_ERR_NOMEM;
                break;
            }
        }
    }
    return PRISM_OK;
}

// ================================================================
// 8. Language Auto-Detection & Public Polyglot Entrypoints
// ================================================================

inline uint32_t detect_poly_lang_from_path(ByteSpan path) noexcept {
    // Mirrors Path(path).suffix.lower()
    size_t end = path.len;
    while (end > 0u && (path.ptr[end - 1u] == '/' || path.ptr[end - 1u] == '\\')) --end;
    if (end == 0u) return PRISM_POLY_LANG_AUTO;
    size_t slash = end;
    while (slash > 0u && path.ptr[slash - 1u] != '/' && path.ptr[slash - 1u] != '\\') --slash;
    ByteSpan name{path.ptr + slash, end - slash};
    if (name.len <= 1u) return PRISM_POLY_LANG_AUTO;
    // Last '.' at index > 0 (and not at last char, and not all leading dots)
    size_t dot = name.len;
    for (size_t i = name.len; i > 0u; --i) {
        if (name.ptr[i - 1u] == '.') { dot = i - 1u; break; }
    }
    if (dot == 0u || dot >= name.len - 1u) return PRISM_POLY_LANG_AUTO;
    bool all_dots_before = true;
    for (size_t i = 0u; i < dot; ++i) {
        if (name.ptr[i] != '.') { all_dots_before = false; break; }
    }
    if (all_dots_before) return PRISM_POLY_LANG_AUTO;

    size_t slen = name.len - dot;
    if (slen > 16u) return PRISM_POLY_LANG_AUTO;
    uint8_t low[16];
    for (size_t i = 0u; i < slen; ++i) low[i] = prism::ds::ascii_lower(name.ptr[dot + i]);
    ByteSpan suf{low, slen};

    if (span_eq_cstr(suf, ".h") || span_eq_cstr(suf, ".hh") || span_eq_cstr(suf, ".hpp") ||
        span_eq_cstr(suf, ".hxx") || span_eq_cstr(suf, ".c") || span_eq_cstr(suf, ".cc") ||
        span_eq_cstr(suf, ".cpp") || span_eq_cstr(suf, ".cxx") || span_eq_cstr(suf, ".c++") ||
        span_eq_cstr(suf, ".inl") || span_eq_cstr(suf, ".cu") || span_eq_cstr(suf, ".cuh")) {
        return PRISM_POLY_LANG_CPP;
    }
    if (span_eq_cstr(suf, ".rs")) return PRISM_POLY_LANG_RUST;
    if (span_eq_cstr(suf, ".ts") || span_eq_cstr(suf, ".tsx") || span_eq_cstr(suf, ".js") ||
        span_eq_cstr(suf, ".jsx") || span_eq_cstr(suf, ".mjs") || span_eq_cstr(suf, ".cjs")) {
        return PRISM_POLY_LANG_TS;
    }
    if (span_eq_cstr(suf, ".go")) return PRISM_POLY_LANG_GO;
    if (span_eq_cstr(suf, ".zig")) return PRISM_POLY_LANG_ZIG;
    if (span_eq_cstr(suf, ".md") || span_eq_cstr(suf, ".markdown")) return PRISM_POLY_LANG_MD;
    return PRISM_POLY_LANG_AUTO;
}

inline PrismStatus extract_poly_skeleton_reused(
    const PrismPolyFileIn* file,
    uint32_t options,
    SkelEventScratch& sc,
    PolyBuilder& b,
    Buf<LineSpan>& lines,
    PrismSkelBatchOut* out
) noexcept {
    if (!out || out->struct_size < sizeof(PrismSkelBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr;
    out->count = 0u;
    out->str_buf = nullptr;
    out->str_len = 0u;
    if (!file) return PRISM_ERR_INVALID_ARG;
    if (file->struct_size < sizeof(PrismPolyFileIn)) return PRISM_ERR_ABI_MISMATCH;
    if (file->path.len > 0u && !file->path.ptr) return PRISM_ERR_INVALID_ARG;
    if (file->src.len > 0u && !file->src.ptr) return PRISM_ERR_INVALID_ARG;
    if (file->path.len > 0x7FFFFFFFu || file->src.len > 0x7FFFFFFFu) return PRISM_ERR_OVERFLOW;

    ByteSpan path{file->path.ptr, file->path.len};
    ByteSpan src{file->src.ptr, file->src.len};

    // Strict UTF-8 validation BEFORE any speculative allocation (guards 2MB invalid UTF-8!).
    if (!is_valid_utf8(path) || !is_valid_utf8(src)) return PRISM_ERR_UNSUPPORTED;
    if (has_utf8_bom(src)) return PRISM_ERR_UNSUPPORTED;
    if (src.len == 0u) return PRISM_OK;

    uint32_t lang = file->lang_id;
    if (lang == PRISM_POLY_LANG_AUTO) {
        lang = detect_poly_lang_from_path(path);
    }
    if (lang == PRISM_POLY_LANG_AUTO || lang >= PRISM_POLY_LANG_COUNT) {
        return PRISM_ERR_UNSUPPORTED;
    }

    int8_t explicit_band = -1;
    if (file->flags & PRISM_PARSE_FLAG_HAS_EXPLICIT_BAND) {
        if (file->explicit_band_id >= 12u) return PRISM_ERR_INVALID_ARG;
        explicit_band = static_cast<int8_t>(file->explicit_band_id);
    }

    bool all_lf = true;
    bool has_extra = false;
    if (!split_lines_strict(src, lines, &all_lf, &has_extra)) return PRISM_ERR_NOMEM;
    if (lines.len == 0u) return PRISM_OK;

    uint8_t uni_mode = 0u;
    if (file->flags & PRISM_PARSE_FLAG_FUTURE_UNICODE) {
        uni_mode = 2u;
    } else if (file->flags & PRISM_PARSE_FLAG_LEGACY_UNICODE) {
        uni_mode = 1u;
    }
    UniCheck uc{uni_mode, false};

    b.clear();
    PrismStatus st = PRISM_ERR_UNSUPPORTED;
    switch (lang) {
        case PRISM_POLY_LANG_CPP:
            st = extract_cpp_poly(path, src, lines, all_lf, explicit_band, uc, b);
            break;
        case PRISM_POLY_LANG_RUST:
            st = extract_rust_poly(path, src, lines, explicit_band, uc, b);
            break;
        case PRISM_POLY_LANG_TS:
            st = extract_ts_poly(path, src, lines, explicit_band, uc, b);
            break;
        case PRISM_POLY_LANG_GO:
            st = extract_go_poly(path, src, lines, all_lf, explicit_band, uc, b);
            break;
        case PRISM_POLY_LANG_ZIG:
            st = extract_zig_poly(path, src, lines, all_lf, explicit_band, uc, b);
            break;
        case PRISM_POLY_LANG_MD:
            st = extract_markdown_poly(path, src, lines, explicit_band, b);
            break;
        default:
            return PRISM_ERR_UNSUPPORTED;
    }
    if (st != PRISM_OK) return st;
    if (uc.unsupported) return PRISM_ERR_UNSUPPORTED;

    return b.finalize(path, src, lines, all_lf, has_extra, options, sc, out);
}

inline PrismStatus extract_poly_skeleton_raw(
    const PrismPolyFileIn* file,
    uint32_t options,
    PrismSkelBatchOut* out
) noexcept {
    SkelEventScratch sc;
    PolyBuilder b;
    Buf<LineSpan> lines;
    return extract_poly_skeleton_reused(file, options, sc, b, lines, out);
}

inline PrismStatus extract_poly_skeleton_raw_batch(
    const PrismPolyFileIn* files,
    size_t file_count,
    uint32_t options,
    PrismSkelBatchOut* out_batches,
    uint8_t* out_file_status
) noexcept {
    if (file_count == 0u) return PRISM_OK;
    if (!files || !out_batches || !out_file_status) return PRISM_ERR_INVALID_ARG;
    bool abi_bad = false;
    for (size_t i = 0u; i < file_count; ++i) {
        out_file_status[i] = 0u;
        if (out_batches[i].struct_size < sizeof(PrismSkelBatchOut)) {
            abi_bad = true;
            continue;
        }
        out_batches[i].items = nullptr;
        out_batches[i].count = 0u;
        out_batches[i].str_buf = nullptr;
        out_batches[i].str_len = 0u;
    }
    if (abi_bad) return PRISM_ERR_ABI_MISMATCH;
    SkelEventScratch sc;
    PolyBuilder b;
    Buf<LineSpan> lines;
    for (size_t i = 0u; i < file_count; ++i) {
        PrismStatus st = extract_poly_skeleton_reused(&files[i], options, sc, b, lines, &out_batches[i]);
        if (st == PRISM_ERR_NOMEM || st == PRISM_ERR_OVERFLOW ||
            st == PRISM_ERR_INVALID_ARG || st == PRISM_ERR_ABI_MISMATCH) {
            for (size_t k = 0u; k < file_count; ++k) {
                if (out_batches[k].items) prism::rt::free_bytes(out_batches[k].items);
                if (out_batches[k].str_buf) prism::rt::free_bytes(out_batches[k].str_buf);
                out_batches[k].items = nullptr;
                out_batches[k].count = 0u;
                out_batches[k].str_buf = nullptr;
                out_batches[k].str_len = 0u;
            }
            return st;
        }
        if (st != PRISM_OK) {
            out_file_status[i] = 1u;
        }
    }
    return PRISM_OK;
}

} // namespace prism::poly_skel

#endif // PRISM_NATIVE_KERNELS_POLY_SKELETON_HPP
