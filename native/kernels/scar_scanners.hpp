// Stage 6: Libc-only C++20 semantic scar scanners (`na`, `pol`, `ds`, `eval`).
// Zero-STL, zero-exception, -fno-rtti, -ffp-contract=off, 0-import WASM compatible.
// Matches Python stdlib semantics (splitlines() vs LF-count, Unicode \w/\s, re.IGNORECASE
// {İ, ı, ſ, K} folding, PEP 3131 ASCII-ident soundness proof, and per-file fail-closed fallback).
#ifndef PRISM_NATIVE_KERNELS_SCAR_SCANNERS_HPP
#define PRISM_NATIVE_KERNELS_SCAR_SCANNERS_HPP

#include "ast_tape.h"
#include "ast_tape_helpers.hpp"
#include "common_ds.hpp"
#include "py_parser.hpp"
#include "skeleton_leaf.hpp"
#include "unicode_extra.hpp"

namespace prism::scar {

using prism::ast_ir::LineSpan;
using prism::ast_ir::str_append_bytes;
using prism::ast_ir::str_append_char;
using prism::ast_ir::str_append_span;
using prism::ds::Buf;
using prism::ds::ByteSpan;

// ---------------- Shared Unicode, line-split, and matching helpers ----------------

inline bool append_pool_bytes(
    Buf<uint8_t>& pool,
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

// Exhaustively verified on Python 3.10.9 & 3.15.1 over 0x80..0x10FFFF:
// the ONLY non-ASCII code points matching ASCII a-z under re.IGNORECASE are İ, ı, ſ, K.
inline uint32_t icase_cp(uint32_t cp) noexcept {
    if (cp >= 'A' && cp <= 'Z') return cp + 32u;
    if (cp == 0x0130u || cp == 0x0131u) return 'i';
    if (cp == 0x017Fu) return 's';
    if (cp == 0x212Au) return 'k';
    return cp;
}

inline bool is_icase_az(uint32_t cp) noexcept {
    uint32_t c = icase_cp(cp);
    return c >= 'a' && c <= 'z';
}

inline bool is_icase_alnum(uint32_t cp) noexcept {
    uint32_t c = icase_cp(cp);
    return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9');
}

inline bool is_icase_az09_(uint32_t cp) noexcept {
    uint32_t c = icase_cp(cp);
    return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_';
}

inline bool is_cs_alnum(uint32_t cp) noexcept {
    return (cp >= 'A' && cp <= 'Z') || (cp >= 'a' && cp <= 'z') || (cp >= '0' && cp <= '9');
}

inline bool is_cs_upper_num_(uint32_t cp) noexcept {
    return (cp >= 'A' && cp <= 'Z') || (cp >= '0' && cp <= '9') || cp == '_';
}

inline bool is_py_re_digit(uint32_t cp) noexcept {
    if (cp < 0x80u) return cp >= '0' && cp <= '9';
    constexpr size_t kN = sizeof(prism::unicode_data::kPyRegexDigitRanges) /
                          sizeof(prism::unicode_data::kPyRegexDigitRanges[0]);
    return prism::unicode_data::cp_in_ranges(prism::unicode_data::kPyRegexDigitRanges, kN, cp);
}

inline uint32_t cp_before(const uint8_t* p, size_t pos) noexcept {
    if (pos == 0) return 0u;
    if (p[pos - 1u] < 0x80u) return p[pos - 1u];
    size_t st = pos - 1u;
    while (st > 0u && (p[st] & 0xC0u) == 0x80u) --st;
    size_t tmp = st;
    return prism::ds::utf8_next(p, pos, tmp);
}

inline uint32_t cp_at(const uint8_t* p, size_t len, size_t pos) noexcept {
    if (pos >= len) return 0u;
    if (p[pos] < 0x80u) return p[pos];
    size_t tmp = pos;
    return prism::ds::utf8_next(p, len, tmp);
}

inline bool is_word_at(const uint8_t* p, size_t len, size_t pos) noexcept {
    return pos < len && prism::ds::is_py_word_cp(cp_at(p, len, pos));
}

inline bool is_word_before(const uint8_t* p, size_t pos) noexcept {
    return pos > 0 && prism::ds::is_py_word_cp(cp_before(p, pos));
}

inline bool at_word_boundary(const uint8_t* p, size_t len, size_t pos) noexcept {
    return is_word_before(p, pos) != is_word_at(p, len, pos);
}

inline bool id_left_ok_ci(const uint8_t* p, size_t pos) noexcept {
    return pos == 0 || !is_icase_alnum(cp_before(p, pos));
}

inline bool id_right_ok_ci(const uint8_t* p, size_t len, size_t pos) noexcept {
    return pos >= len || !is_icase_alnum(cp_at(p, len, pos));
}

inline size_t next_cp_pos(const uint8_t* p, size_t len, size_t pos) noexcept {
    if (pos >= len) return len;
    if (p[pos] < 0x80u) return pos + 1u;
    size_t nx = pos;
    (void)prism::ds::utf8_next(p, len, nx);
    return nx;
}

// Match ASCII literal `lit` (length `llen`) case-insensitively (with İ/ı/ſ/K) at `pos`.
inline bool match_lit_ci(const uint8_t* p, size_t len, size_t pos, const char* lit, size_t llen, size_t* out_end) noexcept {
    size_t cur = pos;
    for (size_t i = 0; i < llen; ++i) {
        if (cur >= len) return false;
        uint8_t want = static_cast<uint8_t>(prism::ds::ascii_lower(static_cast<uint8_t>(lit[i])));
        uint8_t b = p[cur];
        if (b < 0x80u) {
            if (prism::ds::ascii_lower(b) != want) return false;
            ++cur;
        } else {
            size_t nx = cur;
            uint32_t cp = prism::ds::utf8_next(p, len, nx);
            if (icase_cp(cp) != want) return false;
            cur = nx;
        }
    }
    *out_end = cur;
    return true;
}

inline bool match_lit_ci(const uint8_t* p, size_t len, size_t pos, const char* lit, size_t* out_end) noexcept {
    return match_lit_ci(p, len, pos, lit, prism::rt::c_strlen(lit), out_end);
}

inline bool match_lit_ascii_ci(const uint8_t* p, size_t len, size_t pos, const char* lit, size_t llen) noexcept {
    if (pos + llen > len) return false;
    for (size_t i = 0; i < llen; ++i) {
        if (prism::ds::ascii_lower(p[pos + i]) != prism::ds::ascii_lower(static_cast<uint8_t>(lit[i]))) {
            return false;
        }
    }
    return true;
}

// Match ASCII literal `lit` case-insensitively (with İ/ı/ſ/K) ending immediately at byte offset `end`.
inline bool match_lit_ci_before(const uint8_t* p, size_t end, const char* lit, size_t llen) noexcept {
    size_t cur = end;
    for (size_t k = llen; k > 0u; --k) {
        if (cur == 0u) return false;
        size_t st = cur - 1u;
        if (p[st] >= 0x80u) {
            while (st > 0u && (p[st] & 0xC0u) == 0x80u) --st;
        }
        size_t tmp = st;
        uint32_t cp = (p[st] < 0x80u) ? (tmp = st + 1u, p[st]) : prism::ds::utf8_next(p, cur, tmp);
        if (tmp != cur) return false;
        uint8_t want = prism::ds::ascii_lower(static_cast<uint8_t>(lit[k - 1u]));
        if (icase_cp(cp) != want) return false;
        cur = st;
    }
    return true;
}

inline bool match_lit_cs(const uint8_t* p, size_t len, size_t pos, const char* lit, size_t llen, size_t* out_end) noexcept {
    if (pos + llen > len) return false;
    if (llen > 0 && prism::rt::mem_cmp(p + pos, lit, llen) != 0) return false;
    *out_end = pos + llen;
    return true;
}

inline size_t skip_py_ws(const uint8_t* p, size_t len, size_t pos) noexcept {
    while (pos < len) {
        if (p[pos] < 0x80u) {
            if (prism::ds::is_py_space(p[pos])) ++pos;
            else break;
        } else {
            size_t nx = pos;
            if (prism::ds::is_py_space(prism::ds::utf8_next(p, len, nx))) pos = nx;
            else break;
        }
    }
    return pos;
}

// Exact Python str.splitlines() (keeps NO line terminators; splits on CRLF, LF, CR, VT, FF, FS, GS, RS, NEL, LS, PS).
inline bool py_splitlines(ByteSpan src, Buf<LineSpan>& out) noexcept {
    out.clear();
    if (src.len == 0) return true;
    const uint8_t* p = src.ptr;
    const size_t n = src.len;
    size_t i = 0;
    size_t start = 0;
    while (i < n) {
        uint8_t b = p[i];
        if (b >= 0x20u && b < 0x80u) {
            ++i;
            continue;
        }
        if (b == '\n' || b == '\r' || b == '\v' || b == '\f' || b == 0x1Cu || b == 0x1Du || b == 0x1Eu) {
            if (!out.push(LineSpan{start, i})) return false;
            if (b == '\r' && i + 1u < n && p[i + 1u] == '\n') i += 2u;
            else ++i;
            start = i;
        } else if (b < 0x80u) {
            ++i;
        } else {
            size_t st = i;
            uint32_t cp = prism::ds::utf8_next(p, n, i);
            if (cp == 0x0085u || cp == 0x2028u || cp == 0x2029u) {
                if (!out.push(LineSpan{start, st})) return false;
                start = i;
            }
        }
    }
    if (start < n) {
        if (!out.push(LineSpan{start, n})) return false;
    }
    return true;
}

// Exact Python `src[:byte_pos].count("\n") + 1` (LF-only).
inline uint32_t lf_line_of(ByteSpan src, size_t byte_pos) noexcept {
    uint32_t ln = 1u;
    size_t hi = byte_pos < src.len ? byte_pos : src.len;
    for (size_t i = 0; i < hi; ++i) {
        if (src.ptr[i] == '\n') ++ln;
    }
    return ln;
}

// Fold UTF-8 strictly for ASCII-needle checks matching `src.translate({İ:i, ı:i, ſ:s}).lower()`.
inline bool fold_needles_utf8(ByteSpan src, Buf<uint8_t>& out) noexcept {
    out.clear();
    if (!out.reserve(src.len)) return false;
    uint8_t* dst = out.data;
    const uint8_t* p = src.ptr;
    size_t n = src.len;
    size_t pos = 0;
    while (pos < n) {
        uint8_t b = p[pos];
        if (b < 0x80u) {
            dst[out.len++] = (b >= 'A' && b <= 'Z') ? static_cast<uint8_t>(b + 32u) : b;
            ++pos;
        } else {
            uint32_t cp = prism::ds::utf8_next(p, n, pos);
            uint32_t fc = icase_cp(cp);
            if (!prism::ds::utf8_append(out, fc)) return false;
            const size_t rem = n - pos;
            if (rem > static_cast<size_t>(-1) - out.len || !out.reserve(out.len + rem)) return false;
            dst = out.data;
        }
    }
    return true;
}

inline ByteSpan prefix_codepoints(ByteSpan src, size_t max_cp) noexcept {
    size_t pos = 0, seen = 0;
    while (pos < src.len && seen < max_cp) {
        if (src.ptr[pos] < 0x80u) ++pos;
        else (void)prism::ds::utf8_next(src.ptr, src.len, pos);
        ++seen;
    }
    return ByteSpan{src.ptr, pos};
}

// Exact Python `_snip(text, limit=80)`.
inline bool snip_utf8(ByteSpan in, size_t limit, Buf<uint8_t>& out) noexcept {
    out.clear();
    size_t pos = 0;
    bool in_word = false;
    bool emitted = false;
    while (pos < in.len) {
        size_t s = pos;
        uint32_t cp = prism::ds::utf8_next(in.ptr, in.len, pos);
        if (prism::ds::is_py_space(cp)) {
            in_word = false;
        } else {
            if (!in_word && emitted && !out.push(' ')) return false;
            if (!str_append_bytes(out, in.ptr + s, pos - s)) return false;
            in_word = true;
            emitted = true;
        }
    }
    size_t cp_len = prism::ds::utf8_codepoint_len(out.data, out.len);
    if (cp_len <= limit) return true;
    size_t keep = limit > 3u ? limit - 3u : 0u;
    ByteSpan tr = prefix_codepoints(ByteSpan{out.data, out.len}, keep);
    out.len = tr.len;
    return str_append_bytes(out, reinterpret_cast<const uint8_t*>("..."), 3u);
}

inline ByteSpan path_suffix_lower_impl(
    ByteSpan p,
    Buf<uint8_t>& buf,
    bool win_semantics,
    bool* out_ok,
    bool* out_ambiguous = nullptr
) noexcept {
    *out_ok = true;
    if (out_ambiguous) *out_ambiguous = false;
    // Match host pathlib.Path(p).suffix.lower(): strip trailing separators and '/.' (or '\.' on Windows).
    // Callers that normalize '\\' -> '/' first (ds, eval) pass pnorm directly.
    size_t start = 0u;
    if (win_semantics) {
        // UNC / device paths (\\srv\share, //srv/share, \\?\...) and non-drive ':' (NTFS ADS)
        // delegate cleanly to host WindowsPath.
        if (p.len >= 2u &&
            (p.ptr[0] == '/' || p.ptr[0] == '\\') &&
            (p.ptr[1] == '/' || p.ptr[1] == '\\')) {
            if (out_ambiguous) *out_ambiguous = true;
            return ByteSpan{nullptr, 0};
        }
        if (p.len >= 2u && prism::ds::is_ascii_alpha(p.ptr[0]) && p.ptr[1] == ':') {
            start = 2u;
        }
        for (size_t i = start; i < p.len; ++i) {
            if (p.ptr[i] == ':') {
                if (out_ambiguous) *out_ambiguous = true;
                return ByteSpan{nullptr, 0};
            }
        }
    }
    auto is_sep = [&](uint8_t c) noexcept -> bool {
        return c == '/' || (win_semantics && c == '\\');
    };
    size_t end = p.len;
    for (;;) {
        while (end > start && is_sep(p.ptr[end - 1u])) --end;
        if (end - start >= 2u && p.ptr[end - 1u] == '.' && is_sep(p.ptr[end - 2u])) {
            end -= 2u;
            continue;
        }
        break;
    }
    if (end == start) return ByteSpan{nullptr, 0};
    size_t slash = end;
    for (size_t i = end; i > start; --i) {
        if (is_sep(p.ptr[i - 1u])) { slash = i - 1u; break; }
    }
    size_t name_start = (slash == end) ? start : slash + 1u;
    ByteSpan name{p.ptr + name_start, end - name_start};
    if (name.len <= 1u || name.ptr[name.len - 1u] == '.') return ByteSpan{nullptr, 0};
    // Python < 3.14 treats leading-double-dot names like "..pyw" as having suffix ".pyw",
    // whereas Python >= 3.14 treats them as suffix "". Fail closed to host Python for those rare names.
    size_t lead = 0;
    while (lead < name.len && name.ptr[lead] == '.') ++lead;
    if (lead >= name.len) return ByteSpan{nullptr, 0};
    if (lead >= 2u) {
        if (out_ambiguous) *out_ambiguous = true;
        return ByteSpan{nullptr, 0};
    }
    size_t dot = name.len;
    for (size_t i = name.len; i > lead; --i) {
        if (name.ptr[i - 1u] == '.') { dot = i - 1u; break; }
    }
    if (dot == name.len || dot == lead) return ByteSpan{nullptr, 0};
    buf.clear();
    if (!buf.reserve(name.len - dot)) { *out_ok = false; return ByteSpan{nullptr, 0}; }
    for (size_t i = dot; i < name.len; ++i) buf.push(prism::ds::ascii_lower(name.ptr[i]));
    return ByteSpan{buf.data, buf.len};
}

inline ByteSpan path_suffix_lower(ByteSpan p, Buf<uint8_t>& buf, bool* out_ok, bool* out_ambiguous = nullptr) noexcept {
#if defined(_WIN32)
    constexpr bool kWin = true;
#else
    constexpr bool kWin = false;
#endif
    return path_suffix_lower_impl(p, buf, kWin, out_ok, out_ambiguous);
}

inline bool is_test_or_int_band(ByteSpan path, bool* ok) noexcept {
    prism::skel::PathBandInfo pi;
    if (!prism::skel::init_path_band_info(path, &pi)) { *ok = false; return false; }
    *ok = true;
    return pi.base_band == PRISM_BAND_UNIT || pi.base_band == PRISM_BAND_INTEGRATION;
}

inline bool span_eq_cstr(ByteSpan s, const char* lit) noexcept {
    size_t l = prism::rt::c_strlen(lit);
    return s.len == l && (l == 0 || prism::rt::mem_cmp(s.ptr, lit, l) == 0);
}

inline bool contains_ci_ascii(ByteSpan s, const char* lit) noexcept {
    size_t llen = prism::rt::c_strlen(lit);
    if (llen == 0) return true;
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        size_t e = 0;
        if (match_lit_ci(s.ptr, s.len, i, lit, llen, &e)) return true;
    }
    return false;
}

inline bool any_needle(ByteSpan low, const char* const* needles, size_t n) noexcept {
    for (size_t i = 0; i < n; ++i) {
        size_t l = prism::rt::c_strlen(needles[i]);
        if (low.contains(needles[i], l)) return true;
    }
    return false;
}

// ============================================================================
// 1. Non-atomic multi-write scanner (`prism/autocomplete.py:scan_non_atomic_writes`)
// ============================================================================

inline bool is_excluded_db_write_suffix(const uint8_t* p, size_t len, size_t pos, size_t* out_end) noexcept {
    static constexpr const char* kExcl[] = {
        "display", "title", "tasks", "task_count", "samples", "scan", "footer", "metrics",
        "progress", "widths", "status", "state", "weights", "weight_version", "weights_from_disk",
        "token_table", "class", "ui", "view", "screen", "widget", "layout", "bar", "label",
        "chart", "theme", "cached", "cache", "progress_widths", "config", "config_from_dict",
        "pipeline_config", "autoscaler", "running_batch", "teacher_ema", "max_iops", "selection",
        "task_selection", "button", "frame", "canvas", "slider", "text", "textbox", "htmlbox",
        "image", "link", "page", "pages", "pdf", "font", "rect", "shape", "stream", "line",
        "polygon", "tooltip", "cursor", "panel", "window", "dialog", "menu"
    };
    for (size_t i = 0; i < sizeof(kExcl) / sizeof(kExcl[0]); ++i) {
        size_t e = 0;
        if (match_lit_ci(p, len, pos, kExcl[i], &e) && at_word_boundary(p, len, e)) {
            *out_end = e;
            return true;
        }
    }
    return false;
}

inline uint32_t first_cp_ci_byte(const uint8_t* p, size_t len, size_t pos) noexcept {
    if (pos >= len) return 0u;
    uint8_t b = p[pos];
    if (b < 0x80u) return prism::ds::ascii_lower(b);
    size_t tmp = pos;
    return icase_cp(prism::ds::utf8_next(p, len, tmp));
}

inline size_t match_db_write_at(const uint8_t* p, size_t len, size_t pos) noexcept {
    uint32_t c0 = first_cp_ci_byte(p, len, pos);
    if (c0 != 'i' && c0 != 'u' && c0 != 'd') return 0;
    if (!at_word_boundary(p, len, pos)) return 0;
    size_t e = 0;
    // Alt 1: \b(?!insert_or_assign\b)(?:insert|update|delete|upsert)_(?!<excl>\b)[a-z0-9_]+\s*\(
    bool is_ioa = match_lit_ci(p, len, pos, "insert_or_assign", 16u, &e) && at_word_boundary(p, len, e);
    if (!is_ioa) {
        size_t ve = 0;
        bool is_verb = match_lit_ci(p, len, pos, "insert_", 7u, &ve) ||
                       match_lit_ci(p, len, pos, "update_", 7u, &ve) ||
                       match_lit_ci(p, len, pos, "delete_", 7u, &ve) ||
                       match_lit_ci(p, len, pos, "upsert_", 7u, &ve);
        if (is_verb) {
            size_t xe = 0;
            if (!is_excluded_db_write_suffix(p, len, ve, &xe)) {
                size_t q = ve;
                while (q < len) {
                    size_t nx = q;
                    uint32_t cp = (p[q] < 0x80u) ? (++nx, p[q]) : prism::ds::utf8_next(p, len, nx);
                    if (is_icase_az09_(cp)) q = nx;
                    else break;
                }
                if (q > ve) {
                    size_t ws = skip_py_ws(p, len, q);
                    if (ws < len && p[ws] == '(') return ws + 1u;
                }
            }
        }
    }
    // Alt 2: \bINSERT\s+INTO\b
    if (match_lit_ci(p, len, pos, "insert", 6u, &e)) {
        size_t q = skip_py_ws(p, len, e);
        size_t e2 = 0;
        if (q > e && match_lit_ci(p, len, q, "into", 4u, &e2) && at_word_boundary(p, len, e2)) return e2;
    }
    // Alt 3: \bUPDATE\s+[a-z_][a-z0-9_]*\s+SET\b
    if (match_lit_ci(p, len, pos, "update", 6u, &e)) {
        size_t q = skip_py_ws(p, len, e);
        if (q > e && q < len) {
            size_t nx = q;
            uint32_t cp0 = (p[q] < 0x80u) ? (++nx, p[q]) : prism::ds::utf8_next(p, len, nx);
            if (is_icase_az(cp0) || cp0 == '_') {
                size_t t = nx;
                while (t < len) {
                    size_t n2 = t;
                    uint32_t cp = (p[t] < 0x80u) ? (++n2, p[t]) : prism::ds::utf8_next(p, len, n2);
                    if (is_icase_az09_(cp)) t = n2;
                    else break;
                }
                size_t q2 = skip_py_ws(p, len, t);
                size_t e2 = 0;
                if (q2 > t && match_lit_ci(p, len, q2, "set", 3u, &e2) && at_word_boundary(p, len, e2)) return e2;
            }
        }
    }
    // Alt 4: \bDELETE\s+FROM\b
    if (match_lit_ci(p, len, pos, "delete", 6u, &e)) {
        size_t q = skip_py_ws(p, len, e);
        size_t e2 = 0;
        if (q > e && match_lit_ci(p, len, q, "from", 4u, &e2) && at_word_boundary(p, len, e2)) return e2;
    }
    return 0;
}

inline uint32_t count_db_writes(ByteSpan body) noexcept {
    uint32_t count = 0;
    size_t i = 0;
    while (i < body.len) {
        uint8_t b = body.ptr[i];
        if (b < 0x80u) {
            if (b != 'i' && b != 'I' && b != 'u' && b != 'U' && b != 'd' && b != 'D') { ++i; continue; }
        } else {
            uint32_t c0 = first_cp_ci_byte(body.ptr, body.len, i);
            if (c0 != 'i') { i = next_cp_pos(body.ptr, body.len, i); continue; }
        }
        size_t end = match_db_write_at(body.ptr, body.len, i);
        if (end > i) {
            ++count;
            i = end;
        } else {
            i = next_cp_pos(body.ptr, body.len, i);
        }
    }
    return count;
}

inline bool is_fs_unlink_recv_cp(uint32_t cp) noexcept {
    uint32_t c = icase_cp(cp);
    return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
           c == '_' || c == '.' || c == ')' || c == ']';
}

inline size_t match_fs_unlink_at(const uint8_t* p, size_t len, size_t pos) noexcept {
    // Alt 1: \b(?:os\.(?:unlink|remove)|shutil\.rmtree)\s*\([^)\n]*\)
    if (at_word_boundary(p, len, pos)) {
        size_t e = 0;
        bool hit = match_lit_ci(p, len, pos, "os.unlink", 9u, &e) ||
                   match_lit_ci(p, len, pos, "os.remove", 9u, &e) ||
                   match_lit_ci(p, len, pos, "shutil.rmtree", 13u, &e);
        if (hit) {
            size_t ws = skip_py_ws(p, len, e);
            if (ws < len && p[ws] == '(') {
                size_t q = ws + 1u;
                while (q < len && p[q] != ')' && p[q] != '\n') ++q;
                if (q < len && p[q] == ')') return q + 1u;
            }
        }
    }
    // Alt 2: [A-Za-z0-9_.)\]]+\.\s*unlink\s*\([^)\n]*\)
    size_t q = pos;
    while (q < len) {
        size_t nx = q;
        uint32_t cp = (p[q] < 0x80u) ? (++nx, p[q]) : prism::ds::utf8_next(p, len, nx);
        if (is_fs_unlink_recv_cp(cp)) q = nx;
        else break;
    }
    if (q > pos) {
        // Backtrack over '.' endings to find last '.' before \s*unlink\s*\(
        for (size_t d = q; d > pos; --d) {
            if (p[d - 1u] != '.') continue;
            size_t ws = skip_py_ws(p, len, d);
            size_t ue = 0;
            if (match_lit_ci(p, len, ws, "unlink", 6u, &ue)) {
                size_t ws2 = skip_py_ws(p, len, ue);
                if (ws2 < len && p[ws2] == '(') {
                    size_t r = ws2 + 1u;
                    while (r < len && p[r] != ')' && p[r] != '\n') ++r;
                    if (r < len && p[r] == ')') return r + 1u;
                }
            }
            // Also if p[d-1] wasn't followed by unlink, keep backtracking only if preceded by '.'
            // (matches greedy [A-Za-z0-9_.)\]]+\.)
        }
    }
    return 0;
}

inline bool is_temp_unlink_match(ByteSpan m) noexcept {
    static constexpr const char* kRecv[] = {"tmp", "temp", "staged", "staging", "tar_path", "out_p", "lock", "pid"};
    static constexpr const char* kArg[] = {"tmp", "temp", "staged", "staging"};
    for (size_t i = 0; i < m.len; i = next_cp_pos(m.ptr, m.len, i)) {
        if (!at_word_boundary(m.ptr, m.len, i)) continue;
        size_t e = 0;
        for (size_t k = 0; k < sizeof(kRecv) / sizeof(kRecv[0]); ++k) {
            if (match_lit_ci(m.ptr, m.len, i, kRecv[k], &e)) {
                while (e < m.len && is_word_at(m.ptr, m.len, e)) e = next_cp_pos(m.ptr, m.len, e);
                size_t ws = skip_py_ws(m.ptr, m.len, e);
                if (ws < m.len && m.ptr[ws] == '.') {
                    size_t ws2 = skip_py_ws(m.ptr, m.len, ws + 1u);
                    size_t ue = 0;
                    if (match_lit_ci(m.ptr, m.len, ws2, "unlink", 6u, &ue)) {
                        size_t ws3 = skip_py_ws(m.ptr, m.len, ue);
                        if (ws3 < m.len && m.ptr[ws3] == '(') return true;
                    }
                }
            }
        }
        bool os_hit = match_lit_ci(m.ptr, m.len, i, "os.unlink", 9u, &e) ||
                      match_lit_ci(m.ptr, m.len, i, "os.remove", 9u, &e) ||
                      match_lit_ci(m.ptr, m.len, i, "shutil.rmtree", 13u, &e);
        if (os_hit) {
            size_t ws = skip_py_ws(m.ptr, m.len, e);
            if (ws < m.len && m.ptr[ws] == '(') {
                size_t ws2 = skip_py_ws(m.ptr, m.len, ws + 1u);
                for (size_t k = 0; k < sizeof(kArg) / sizeof(kArg[0]); ++k) {
                    size_t ae = 0;
                    if (match_lit_ci(m.ptr, m.len, ws2, kArg[k], &ae)) return true;
                }
            }
        }
    }
    return false;
}

inline uint32_t count_non_temp_unlinks(ByteSpan body) noexcept {
    uint32_t cnt = 0;
    size_t i = 0;
    while (i < body.len) {
        uint8_t b = body.ptr[i];
        if (b < 0x80u) {
            if (!prism::ds::is_ascii_alnum(b) && b != '_' && b != '.' && b != ')' && b != ']') {
                ++i;
                continue;
            }
        }
        size_t end = match_fs_unlink_at(body.ptr, body.len, i);
        if (end > i) {
            if (!is_temp_unlink_match(ByteSpan{body.ptr + i, end - i})) ++cnt;
            i = end;
        } else {
            i = next_cp_pos(body.ptr, body.len, i);
        }
    }
    return cnt;
}

inline bool has_db_commit(ByteSpan body) noexcept {
    static constexpr const char* kObjs[] = {"session", "db", "conn", "connection", "cur", "cursor", "tx"};
    for (size_t i = 0; i < body.len; i = next_cp_pos(body.ptr, body.len, i)) {
        if (!at_word_boundary(body.ptr, body.len, i)) continue;
        size_t e = 0;
        if (match_lit_ci(body.ptr, body.len, i, "commit_tx", 9u, &e)) {
            size_t ws = skip_py_ws(body.ptr, body.len, e);
            if (ws < body.len && body.ptr[ws] == '(') return true;
        }
        for (size_t k = 0; k < sizeof(kObjs) / sizeof(kObjs[0]); ++k) {
            if (match_lit_ci(body.ptr, body.len, i, kObjs[k], &e)) {
                size_t ws = skip_py_ws(body.ptr, body.len, e);
                if (ws < body.len && body.ptr[ws] == '.') {
                    size_t ws2 = skip_py_ws(body.ptr, body.len, ws + 1u);
                    size_t ce = 0;
                    if (match_lit_ci(body.ptr, body.len, ws2, "commit", 6u, &ce)) {
                        size_t ws3 = skip_py_ws(body.ptr, body.len, ce);
                        if (ws3 < body.len && body.ptr[ws3] == '(') return true;
                    }
                }
            }
        }
    }
    return false;
}

inline bool has_tx_guard(ByteSpan body) noexcept {
    static constexpr const char* kWithObjs[] = {"_connection", "connection", "_conn", "conn", "_connect", "connect", "_cursor", "cursor", "session", "tx"};
    for (size_t i = 0; i < body.len; i = next_cp_pos(body.ptr, body.len, i)) {
        uint8_t b = body.ptr[i];
        size_t e = 0;
        // .(commit|rollback)\s*\(
        if (b == '.') {
            if (match_lit_ci(body.ptr, body.len, i + 1u, "commit", 6u, &e) ||
                match_lit_ci(body.ptr, body.len, i + 1u, "rollback", 8u, &e)) {
                size_t ws = skip_py_ws(body.ptr, body.len, e);
                if (ws < body.len && body.ptr[ws] == '(') return true;
            }
            continue;
        }
        if (b < 0x80u && !prism::ds::is_ascii_word(b)) continue;
        if (!at_word_boundary(body.ptr, body.len, i)) continue;
        uint32_t c0 = first_cp_ci_byte(body.ptr, body.len, i);
        // [a-z0-9_]*transaction\s*\(
        if (is_icase_az09_(c0)) {
            size_t q = i;
            bool saw_t = (c0 == 't');
            while (q < body.len) {
                size_t nx = q;
                uint32_t cp = (body.ptr[q] < 0x80u) ? (++nx, body.ptr[q]) : prism::ds::utf8_next(body.ptr, body.len, nx);
                if (is_icase_az09_(cp)) {
                    if (icase_cp(cp) == 't') saw_t = true;
                    q = nx;
                } else break;
            }
            if (saw_t && q >= i + 11u) {
                for (size_t t = i; t + 11u <= q; t = next_cp_pos(body.ptr, body.len, t)) {
                    if (first_cp_ci_byte(body.ptr, body.len, t) != 't') continue;
                    size_t te = 0;
                    if (match_lit_ci(body.ptr, body.len, t, "transaction", 11u, &te)) {
                        size_t ws = skip_py_ws(body.ptr, body.len, te);
                        if (ws < body.len && body.ptr[ws] == '(') return true;
                    }
                }
            }
        }
        if (c0 != 'b' && c0 != 'a' && c0 != 't' && c0 != 'c' && c0 != 's' && c0 != 'f' && c0 != 'o' && c0 != 'p' && c0 != 'w') {
            continue;
        }
        // (begin|atomic)\s*\(
        if (match_lit_ci(body.ptr, body.len, i, "begin", 5u, &e) ||
            match_lit_ci(body.ptr, body.len, i, "atomic", 6u, &e)) {
            size_t ws = skip_py_ws(body.ptr, body.len, e);
            if (ws < body.len && body.ptr[ws] == '(') return true;
        }
        // BEGIN\s+(IMMEDIATE|EXCLUSIVE|DEFERRED|TRANSACTION)\b
        if (match_lit_ci(body.ptr, body.len, i, "begin", 5u, &e)) {
            size_t q = skip_py_ws(body.ptr, body.len, e);
            if (q > e) {
                size_t e2 = 0;
                if ((match_lit_ci(body.ptr, body.len, q, "immediate", 9u, &e2) ||
                     match_lit_ci(body.ptr, body.len, q, "exclusive", 9u, &e2) ||
                     match_lit_ci(body.ptr, body.len, q, "deferred", 8u, &e2) ||
                     match_lit_ci(body.ptr, body.len, q, "transaction", 11u, &e2)) &&
                    at_word_boundary(body.ptr, body.len, e2)) {
                    return true;
                }
            }
        }
        // tx.commit\b, commit_tx\b, savepoint\b
        if ((match_lit_ci(body.ptr, body.len, i, "tx.commit", 9u, &e) ||
             match_lit_ci(body.ptr, body.len, i, "commit_tx", 9u, &e) ||
             match_lit_ci(body.ptr, body.len, i, "savepoint", 9u, &e)) &&
            at_word_boundary(body.ptr, body.len, e)) {
            return true;
        }
        // FOR\s+UPDATE\b
        if (match_lit_ci(body.ptr, body.len, i, "for", 3u, &e)) {
            size_t q = skip_py_ws(body.ptr, body.len, e);
            size_t e2 = 0;
            if (q > e && match_lit_ci(body.ptr, body.len, q, "update", 6u, &e2) && at_word_boundary(body.ptr, body.len, e2)) {
                return true;
            }
        }
        // ON\s+COMMIT\s+(DROP|DELETE\s+ROWS)\b
        if (match_lit_ci(body.ptr, body.len, i, "on", 2u, &e)) {
            size_t q = skip_py_ws(body.ptr, body.len, e);
            size_t e2 = 0;
            if (q > e && match_lit_ci(body.ptr, body.len, q, "commit", 6u, &e2)) {
                size_t q2 = skip_py_ws(body.ptr, body.len, e2);
                size_t e3 = 0;
                if (q2 > e2) {
                    if (match_lit_ci(body.ptr, body.len, q2, "drop", 4u, &e3) && at_word_boundary(body.ptr, body.len, e3)) {
                        return true;
                    }
                    if (match_lit_ci(body.ptr, body.len, q2, "delete", 6u, &e3)) {
                        size_t q3 = skip_py_ws(body.ptr, body.len, e3);
                        size_t e4 = 0;
                        if (q3 > e3 && match_lit_ci(body.ptr, body.len, q3, "rows", 4u, &e4) && at_word_boundary(body.ptr, body.len, e4)) {
                            return true;
                        }
                    }
                }
            }
        }
        // pipeline\s*=\s*True\b
        if (match_lit_ci(body.ptr, body.len, i, "pipeline", 8u, &e)) {
            size_t q = skip_py_ws(body.ptr, body.len, e);
            if (q < body.len && body.ptr[q] == '=') {
                size_t q2 = skip_py_ws(body.ptr, body.len, q + 1u);
                size_t e2 = 0;
                if (match_lit_ci(body.ptr, body.len, q2, "true", 4u, &e2) && at_word_boundary(body.ptr, body.len, e2)) {
                    return true;
                }
            }
        }
        // with\s+[^\n:]*\b(?:_?conn(?:ection)?|_?connect|_?cursor|session|tx)\b
        if (match_lit_ci(body.ptr, body.len, i, "with", 4u, &e)) {
            size_t q = skip_py_ws(body.ptr, body.len, e);
            if (q > e) {
                for (size_t r = q; r < body.len && body.ptr[r] != '\n' && body.ptr[r] != ':'; r = next_cp_pos(body.ptr, body.len, r)) {
                    if (!at_word_boundary(body.ptr, body.len, r)) continue;
                    for (size_t k = 0; k < sizeof(kWithObjs) / sizeof(kWithObjs[0]); ++k) {
                        size_t ke = 0;
                        if (match_lit_ci(body.ptr, body.len, r, kWithObjs[k], &ke) && at_word_boundary(body.ptr, body.len, ke)) {
                            return true;
                        }
                    }
                }
            }
        }
    }
    return false;
}

inline PrismStatus scan_non_atomic_writes_batch(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const PrismNonAtomicEventIn* events,
    size_t event_count,
    PrismNonAtomicBatchOut* out,
    uint8_t* out_file_status
) noexcept {
    if (!out || out->struct_size < sizeof(PrismNonAtomicBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr;
    out->count = 0;
    if (file_count == 0 || event_count == 0) return PRISM_OK;
    if (!files || !events || !out_file_status) return PRISM_ERR_INVALID_ARG;
    if (file_count > 0xFFFFFFFFu || event_count > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
    for (size_t i = 0; i < file_count; ++i) {
        if (files[i].struct_size < sizeof(PrismRawPyFileIn)) return PRISM_ERR_ABI_MISMATCH;
    }
    prism::rt::mem_set(out_file_status, 0, file_count);

    // Group events by file_index (caller usually passes sorted by file_index; build CSR offsets for generality).
    Buf<uint32_t> counts;
    if (!counts.resize_zero(file_count)) return PRISM_ERR_NOMEM;
    for (size_t ei = 0; ei < event_count; ++ei) {
        if (events[ei].file_index >= file_count) return PRISM_ERR_INVALID_ARG;
        ++counts.data[events[ei].file_index];
    }
    Buf<uint32_t> offsets;
    if (!offsets.resize_zero(file_count + 1u)) return PRISM_ERR_NOMEM;
    for (size_t i = 0; i < file_count; ++i) {
        offsets.data[i + 1u] = offsets.data[i] + counts.data[i];
    }
    Buf<uint32_t> cursor;
    if (!cursor.reserve(file_count)) return PRISM_ERR_NOMEM;
    prism::rt::mem_copy(cursor.data, offsets.data, file_count * sizeof(uint32_t));
    cursor.len = file_count;
    Buf<uint32_t> grouped;
    if (!grouped.resize_zero(event_count)) return PRISM_ERR_NOMEM;
    for (size_t ei = 0; ei < event_count; ++ei) {
        uint32_t fi = events[ei].file_index;
        grouped.data[cursor.data[fi]++] = static_cast<uint32_t>(ei);
    }

    static constexpr const char* kWriteNeedles[] = {"insert", "update", "delete", "upsert"};
    static constexpr const char* kUnlinkNeedles[] = {"unlink", "remove", "rmtree"};

    Buf<PrismNonAtomicItem> items;
    Buf<uint8_t> low, suf_buf, body;
    Buf<LineSpan> lines;

    for (size_t fi = 0; fi < file_count; ++fi) {
        uint32_t lo = offsets.data[fi], hi = offsets.data[fi + 1u];
        if (lo == hi) continue;
        const PrismRawPyFileIn& f = files[fi];
        if (f.path.len > 0 && !f.path.ptr) return PRISM_ERR_INVALID_ARG;
        if (f.src.len > 0 && !f.src.ptr) return PRISM_ERR_INVALID_ARG;
        if (f.src.len == 0) continue;
        ByteSpan path{f.path.ptr, f.path.len};
        ByteSpan src{f.src.ptr, f.src.len};

        bool ok_band = true;
        if (is_test_or_int_band(path, &ok_band)) continue;
        if (!ok_band) return PRISM_ERR_NOMEM;
        bool ok_suf = true;
        bool ambig_suf = false;
        ByteSpan suf = path_suffix_lower(path, suf_buf, &ok_suf, &ambig_suf);
        if (!ok_suf) return PRISM_ERR_NOMEM;
        if (ambig_suf) {
            out_file_status[fi] = 1u;
            continue;
        }
        if (span_eq_cstr(suf, ".lean") || span_eq_cstr(suf, ".agda") ||
            span_eq_cstr(suf, ".thy") || span_eq_cstr(suf, ".idr")) {
            continue;
        }
        if (!fold_needles_utf8(src, low)) return PRISM_ERR_NOMEM;
        ByteSpan low_sp{low.data, low.len};
        bool has_write_kw = any_needle(low_sp, kWriteNeedles, 4u);
        bool has_unlink_kw = any_needle(low_sp, kUnlinkNeedles, 3u);
        if (!has_write_kw && !has_unlink_kw) continue;
        bool has_commit_kw = low_sp.contains("commit", 6u);

        if (!py_splitlines(src, lines)) return PRISM_ERR_NOMEM;
        for (uint32_t gi = lo; gi < hi; ++gi) {
            const PrismNonAtomicEventIn& ev = events[grouped.data[gi]];
            body.clear();
            if (ev.start_line < lines.len) {
                size_t el = ev.end_line < lines.len ? static_cast<size_t>(ev.end_line) : lines.len;
                for (size_t li = static_cast<size_t>(ev.start_line); li < el; ++li) {
                    if (li > static_cast<size_t>(ev.start_line) && !body.push('\n')) return PRISM_ERR_NOMEM;
                    LineSpan ls = lines.data[li];
                    if (!str_append_bytes(body, src.ptr + ls.start, ls.end - ls.start)) return PRISM_ERR_NOMEM;
                }
            }
            ByteSpan bsp{body.data, body.len};
            uint32_t writes = has_write_kw ? count_db_writes(bsp) : 0u;
            uint32_t unlinks = has_unlink_kw ? count_non_temp_unlinks(bsp) : 0u;
            if (unlinks > 0u) {
                bool db_commit = has_commit_kw ? has_db_commit(bsp) : false;
                if (writes > 0u || db_commit) {
                    uint32_t wc = unlinks + (writes > 0u ? writes : (db_commit ? 1u : 0u));
                    if (!items.push(PrismNonAtomicItem{static_cast<uint32_t>(fi), ev.event_index, wc, 1u})) {
                        return PRISM_ERR_NOMEM;
                    }
                    continue;
                }
            }
            if (writes >= 2u && !has_tx_guard(bsp)) {
                if (!items.push(PrismNonAtomicItem{static_cast<uint32_t>(fi), ev.event_index, writes, 0u})) {
                    return PRISM_ERR_NOMEM;
                }
            }
        }
    }

    if (items.len > 0) {
        out->items = items.data;
        out->count = items.len;
        items.data = nullptr; items.len = 0; items.cap = 0;
    }
    return PRISM_OK;
}

// ============================================================================
// 2. Policy scar scanner (`prism/autocomplete.py:scan_policy_scars`)
// ============================================================================

inline bool match_allow_list_enforce(ByteSpan src) noexcept {
    static constexpr const char* kSimple[] = {"allowedset", "allowlist", "allow_list"};
    for (size_t i = 0; i < src.len; i = next_cp_pos(src.ptr, src.len, i)) {
        uint8_t b = src.ptr[i];
        if (b < 0x80u) {
            if (b != 'a' && b != 'A' && b != 'n' && b != 'N' && b != '!') continue;
        } else {
            continue; // None of allowed/not/! start with İ/ı/ſ/K
        }
        if (!at_word_boundary(src.ptr, src.len, i)) continue;
        size_t e = 0;
        for (size_t k = 0; k < 3u; ++k) {
            if (match_lit_ci(src.ptr, src.len, i, kSimple[k], &e) && at_word_boundary(src.ptr, src.len, e)) {
                return true;
            }
        }
        if (match_lit_ci(src.ptr, src.len, i, "allowed_", 8u, &e)) {
            size_t q = e;
            while (q < src.len) {
                size_t nx = q;
                uint32_t cp = (src.ptr[q] < 0x80u) ? (++nx, src.ptr[q]) : prism::ds::utf8_next(src.ptr, src.len, nx);
                if (is_icase_az09_(cp)) q = nx;
                else break;
            }
            if (q > e && at_word_boundary(src.ptr, src.len, q)) return true;
        }
        if (match_lit_ci(src.ptr, src.len, i, "not", 3u, &e)) {
            size_t q = skip_py_ws(src.ptr, src.len, e);
            size_t e2 = 0;
            if (q > e && match_lit_ci(src.ptr, src.len, q, "in", 2u, &e2)) {
                size_t q2 = skip_py_ws(src.ptr, src.len, e2);
                size_t e3 = 0;
                if (q2 > e2 && match_lit_ci(src.ptr, src.len, q2, "allowed", 7u, &e3) && at_word_boundary(src.ptr, src.len, e3)) {
                    return true;
                }
            }
        }
        // Preserve exact `\b!allowed\b` from Python regex (matches only when preceded by \w)
        if (src.ptr[i] == '!' && match_lit_ci(src.ptr, src.len, i + 1u, "allowed", 7u, &e) && at_word_boundary(src.ptr, src.len, e)) {
            return true;
        }
    }
    return false;
}

inline bool match_deny_list_def_at(const uint8_t* p, size_t len, size_t pos, size_t* out_end) noexcept {
    if (pos >= len) return false;
    uint8_t c0 = p[pos];
    if (c0 != 'F' && c0 != 'D' && c0 != 'B') return false;
    if (!at_word_boundary(p, len, pos)) return false;
    static constexpr const char* kPre[] = {"FORBIDDEN_", "DENY_", "BLOCKED_", "BLACKLIST_"};
    for (size_t k = 0; k < 4u; ++k) {
        size_t e = 0;
        if (match_lit_cs(p, len, pos, kPre[k], prism::rt::c_strlen(kPre[k]), &e)) {
            size_t q = e;
            while (q < len && p[q] < 0x80u && is_cs_upper_num_(p[q])) ++q;
            if (q > e && at_word_boundary(p, len, q)) {
                *out_end = q;
                return true;
            }
        }
    }
    return false;
}

inline bool find_deny_list_def(ByteSpan s, size_t* out_start, size_t* out_end) noexcept {
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        size_t e = 0;
        if (match_deny_list_def_at(s.ptr, s.len, i, &e)) {
            *out_start = i;
            *out_end = e;
            return true;
        }
    }
    return false;
}

inline bool is_deny_list_fullmatch(ByteSpan s) noexcept {
    size_t e = 0;
    return match_deny_list_def_at(s.ptr, s.len, 0u, &e) && e == s.len;
}

inline bool match_deny_collection_rhs(ByteSpan tail) noexcept {
    for (size_t i = 0; i < tail.len; ++i) {
        size_t after_eq = 0;
        if (tail.ptr[i] == '=') {
            after_eq = i + 1u;
        } else if (tail.ptr[i] == ':') {
            size_t q = i + 1u;
            while (q < tail.len && tail.ptr[q] != '=' && tail.ptr[q] != '\n') ++q;
            if (q > i + 1u && q < tail.len && tail.ptr[q] == '=') after_eq = q + 1u;
        }
        if (after_eq == 0) continue;
        size_t ws = skip_py_ws(tail.ptr, tail.len, after_eq);
        if (ws >= tail.len) continue;
        uint8_t c = tail.ptr[ws];
        if (c == '[' || c == '{' || c == '(' || c == '/') return true;
        size_t e = 0;
        if (match_lit_ci(tail.ptr, tail.len, ws, "frozenset", 9u, &e) ||
            match_lit_ci(tail.ptr, tail.len, ws, "set", 3u, &e) ||
            match_lit_ci(tail.ptr, tail.len, ws, "tuple", 5u, &e) ||
            match_lit_ci(tail.ptr, tail.len, ws, "regexp", 6u, &e)) {
            if (skip_py_ws(tail.ptr, tail.len, e) < tail.len && tail.ptr[skip_py_ws(tail.ptr, tail.len, e)] == '(') return true;
        }
        if (match_lit_ci(tail.ptr, tail.len, ws, "re.compile", 10u, &e)) {
            size_t w2 = skip_py_ws(tail.ptr, tail.len, e);
            if (w2 < tail.len && tail.ptr[w2] == '(') return true;
        }
        if (match_lit_ci(tail.ptr, tail.len, ws, "new", 3u, &e)) {
            size_t w2 = skip_py_ws(tail.ptr, tail.len, e);
            size_t e2 = 0;
            if (w2 > e && match_lit_ci(tail.ptr, tail.len, w2, "set", 3u, &e2)) {
                size_t w3 = skip_py_ws(tail.ptr, tail.len, e2);
                if (w3 < tail.len && tail.ptr[w3] == '(') return true;
            }
        }
    }
    return false;
}

inline bool match_deny_membership(ByteSpan ln) noexcept {
    static constexpr const char* kMeths[] = {"has", "includes", "match", "search", "test", "contains"};
    for (size_t i = 0; i < ln.len; i = next_cp_pos(ln.ptr, ln.len, i)) {
        if (!at_word_boundary(ln.ptr, ln.len, i)) continue;
        size_t e = 0;
        if (match_lit_cs(ln.ptr, ln.len, i, "in", 2u, &e)) {
            size_t q = skip_py_ws(ln.ptr, ln.len, e);
            size_t de = 0;
            if (q > e && match_deny_list_def_at(ln.ptr, ln.len, q, &de)) return true;
        }
        if (match_deny_list_def_at(ln.ptr, ln.len, i, &e)) {
            size_t ws = skip_py_ws(ln.ptr, ln.len, e);
            if (ws < ln.len && ln.ptr[ws] == '.') {
                size_t w2 = skip_py_ws(ln.ptr, ln.len, ws + 1u);
                for (size_t k = 0; k < 6u; ++k) {
                    size_t me = 0;
                    if (match_lit_cs(ln.ptr, ln.len, w2, kMeths[k], prism::rt::c_strlen(kMeths[k]), &me)) {
                        size_t w3 = skip_py_ws(ln.ptr, ln.len, me);
                        if (w3 < ln.len && ln.ptr[w3] == '(') return true;
                    }
                }
            }
        }
    }
    return false;
}

inline bool match_anchored_remote(ByteSpan ln) noexcept {
    // /(?:\\/|[^/\n])*?(?:github|gitlab|bitbucket)(?:\\/|[^/\n])*?\(\\\.git\)\?\$/
    static constexpr const char* kHosts[] = {"github", "gitlab", "bitbucket"};
    constexpr size_t kNumHosts = sizeof(kHosts) / sizeof(kHosts[0]);
    static const char kTail[] = "(\\.git)?$/";
    constexpr size_t kTailLen = sizeof(kTail) - 1u;
    for (size_t i = 0; i < ln.len; ++i) {
        if (ln.ptr[i] != '/') continue;
        size_t j = i + 1u;
        bool found_host = false;
        while (j < ln.len && ln.ptr[j] != '\n') {
            if (!found_host) {
                for (size_t k = 0; k < kNumHosts; ++k) {
                    size_t hl = prism::rt::c_strlen(kHosts[k]);
                    if (j + hl <= ln.len && prism::rt::mem_cmp(ln.ptr + j, kHosts[k], hl) == 0) {
                        found_host = true;
                        break;
                    }
                }
            }
            if (found_host && j + kTailLen <= ln.len && prism::rt::mem_cmp(ln.ptr + j, kTail, kTailLen) == 0) {
                return true;
            }
            if (ln.ptr[j] == '\\' && j + 1u < ln.len && ln.ptr[j + 1u] == '/') j += 2u;
            else if (ln.ptr[j] == '/') break;
            else ++j;
        }
    }
    return false;
}

inline bool find_on_data(ByteSpan src, size_t* out_pos) noexcept {
    for (size_t i = 0; i + 8u <= src.len; ++i) {
        if (src.ptr[i] == '.' && src.ptr[i + 1u] == 'o' && src.ptr[i + 2u] == 'n' && src.ptr[i + 3u] == '(') {
            size_t ws = skip_py_ws(src.ptr, src.len, i + 4u);
            if (ws + 6u <= src.len && (src.ptr[ws] == '\'' || src.ptr[ws] == '"') &&
                prism::rt::mem_cmp(src.ptr + ws + 1u, "data", 4u) == 0 &&
                (src.ptr[ws + 5u] == '\'' || src.ptr[ws + 5u] == '"')) {
                *out_pos = i;
                return true;
            }
        }
    }
    return false;
}

inline bool has_stream_halt(ByteSpan src) noexcept {
    for (size_t i = 0; i < src.len; ++i) {
        if (src.ptr[i] != '.') continue;
        size_t e = 0;
        if (match_lit_cs(src.ptr, src.len, i + 1u, "pause", 5u, &e) ||
            match_lit_cs(src.ptr, src.len, i + 1u, "destroy", 7u, &e)) {
            size_t ws = skip_py_ws(src.ptr, src.len, e);
            if (ws < src.len && src.ptr[ws] == '(') return true;
        }
    }
    return false;
}

inline bool is_js_ts_suffix(ByteSpan suf) noexcept {
    return span_eq_cstr(suf, ".js") || span_eq_cstr(suf, ".ts") || span_eq_cstr(suf, ".mjs") ||
           span_eq_cstr(suf, ".cjs") || span_eq_cstr(suf, ".tsx") || span_eq_cstr(suf, ".jsx");
}

// Exact BFS `ast.walk()` check over PyAstArena for deny-list assignment/membership.
inline bool scan_py_deny_list_arena(
    const prism::py::PyAstArena& A,
    uint32_t root,
    uint32_t* out_line,
    ByteSpan* out_sym,
    bool* out_oom
) noexcept {
    *out_oom = false;
    if (root >= A.nodes.len) return false;
    Buf<uint32_t> q;
    if (!q.push(root)) { *out_oom = true; return false; }
    size_t head = 0;
    while (head < q.len) {
        uint32_t nid = q.data[head++];
        const prism::py::PyNode& nd = A.nodes.data[nid];
        if (nd.kind == PRISM_AST_ASSIGN || nd.kind == PRISM_AST_ANN_ASSIGN) {
            uint32_t val = PRISM_NONE_U32;
            for (uint32_t k = 0; k < nd.edge_count; ++k) {
                const prism::py::PyEdge& e = A.edges.data[nd.first_edge + k];
                if (e.role == PRISM_ROLE_VALUE) { val = e.child; break; }
            }
            if (val != PRISM_NONE_U32 && val < A.nodes.len) {
                const prism::py::PyNode& vn = A.nodes.data[val];
                bool is_col = (vn.kind == PRISM_AST_SET || vn.kind == PRISM_AST_LIST ||
                               vn.kind == PRISM_AST_TUPLE || vn.kind == PRISM_AST_DICT);
                if (!is_col && vn.kind == PRISM_AST_CALL) {
                    for (uint32_t k = 0; k < vn.edge_count; ++k) {
                        const prism::py::PyEdge& ce = A.edges.data[vn.first_edge + k];
                        if (ce.role != PRISM_ROLE_FUNC) continue;
                        const prism::py::PyNode& fn = A.nodes.data[ce.child];
                        if (fn.kind == PRISM_AST_NAME) {
                            ByteSpan id = A.str(fn.s1_off, fn.s1_len);
                            if (span_eq_cstr(id, "set") || span_eq_cstr(id, "frozenset") ||
                                span_eq_cstr(id, "tuple") || span_eq_cstr(id, "list")) {
                                is_col = true;
                            }
                        } else if (fn.kind == PRISM_AST_ATTRIBUTE) {
                            if (span_eq_cstr(A.str(fn.s1_off, fn.s1_len), "compile")) is_col = true;
                        }
                        break;
                    }
                }
                if (is_col) {
                    uint8_t want = (nd.kind == PRISM_AST_ASSIGN) ? PRISM_ROLE_TARGETS : PRISM_ROLE_TARGET;
                    for (uint32_t k = 0; k < nd.edge_count; ++k) {
                        const prism::py::PyEdge& e = A.edges.data[nd.first_edge + k];
                        if (e.role != want) continue;
                        const prism::py::PyNode& tn = A.nodes.data[e.child];
                        if (tn.kind == PRISM_AST_NAME) {
                            ByteSpan id = A.str(tn.s1_off, tn.s1_len);
                            if (is_deny_list_fullmatch(id)) {
                                *out_line = nd.line;
                                *out_sym = id;
                                return true;
                            }
                        }
                    }
                }
            }
        } else if (nd.kind == PRISM_AST_COMPARE) {
            Buf<uint32_t> ops, comps;
            for (uint32_t k = 0; k < nd.edge_count; ++k) {
                const prism::py::PyEdge& e = A.edges.data[nd.first_edge + k];
                if (e.role == PRISM_ROLE_OPS) {
                    if (!ops.push(e.child)) { *out_oom = true; return false; }
                } else if (e.role == PRISM_ROLE_COMPARATORS) {
                    if (!comps.push(e.child)) { *out_oom = true; return false; }
                }
            }
            size_t m = ops.len < comps.len ? ops.len : comps.len;
            for (size_t k = 0; k < m; ++k) {
                uint32_t op = A.nodes.data[ops.data[k]].extra;
                if (op != PRISM_CMPOP_IN && op != PRISM_CMPOP_NOTIN) continue;
                const prism::py::PyNode& cn = A.nodes.data[comps.data[k]];
                if (cn.kind == PRISM_AST_NAME) {
                    ByteSpan id = A.str(cn.s1_off, cn.s1_len);
                    if (is_deny_list_fullmatch(id)) {
                        *out_line = nd.line;
                        *out_sym = id;
                        return true;
                    }
                }
            }
        }
        for (uint32_t k = 0; k < nd.edge_count; ++k) {
            if (!q.push(A.edges.data[nd.first_edge + k].child)) { *out_oom = true; return false; }
        }
    }
    return false;
}

// Lookup hook for optional fused PyAstArena batch (returns false if absent/failed to parse).
using ArenaLookupFn = bool (*)(const void* ctx, size_t file_index, const prism::py::PyAstArena** out_arena, uint32_t* out_root) noexcept;

inline PrismStatus scan_policy_scars_impl(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const void* arena_ctx,
    ArenaLookupFn arena_lookup,
    PrismPolicyBatchOut* out,
    uint8_t* out_file_status
) noexcept {
    if (!out || out->struct_size < sizeof(PrismPolicyBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr; out->count = 0; out->str_buf = nullptr; out->str_len = 0;
    if (file_count == 0) return PRISM_OK;
    if (!files || !out_file_status) return PRISM_ERR_INVALID_ARG;
    if (file_count > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
    if (file_count > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
    for (size_t i = 0; i < file_count; ++i) {
        if (files[i].struct_size < sizeof(PrismRawPyFileIn)) return PRISM_ERR_ABI_MISMATCH;
    }
    prism::rt::mem_set(out_file_status, 0, file_count);

    Buf<PrismPolicyItem> items;
    Buf<uint8_t> pool, suf_buf;
    Buf<LineSpan> lines;

    for (size_t fi = 0; fi < file_count; ++fi) {
        const PrismRawPyFileIn& f = files[fi];
        if (f.path.len > 0 && !f.path.ptr) return PRISM_ERR_INVALID_ARG;
        if (f.src.len > 0 && !f.src.ptr) return PRISM_ERR_INVALID_ARG;
        ByteSpan path{f.path.ptr, f.path.len};
        ByteSpan src{f.src.ptr, f.src.len};

        bool ok_band = true;
        if (is_test_or_int_band(path, &ok_band)) continue;
        if (!ok_band) return PRISM_ERR_NOMEM;

        bool ok_suf = true;
        bool ambig_suf = false;
        ByteSpan suf = path_suffix_lower(path, suf_buf, &ok_suf, &ambig_suf);
        if (!ok_suf) return PRISM_ERR_NOMEM;
        if (ambig_suf) {
            out_file_status[fi] = 1u;
            continue;
        }
        bool is_py = span_eq_cstr(suf, ".py") || span_eq_cstr(suf, ".pyw");
        bool need_lines = false;
        bool has_git = src.contains(".git", 4u);
        bool check_deny = !match_allow_list_enforce(src);
        if (has_git || (check_deny && !is_py)) need_lines = true;
        if (need_lines && !py_splitlines(src, lines)) return PRISM_ERR_NOMEM;

        if (check_deny) {
            if (is_py) {
                size_t ds = 0, de = 0;
                bool has_ascii_hint = find_deny_list_def(src, &ds, &de);
                // Soundness proof: py_lexer rejects non-ASCII identifiers, so if a .py file parses
                // cleanly in C++20 AND has no ASCII deny-list hint, no AST Name can match fullmatch.
                if (!has_ascii_hint) {
                    const prism::py::PyAstArena* ar = nullptr;
                    uint32_t rt = PRISM_NONE_U32;
                    bool have_ar = (arena_lookup && arena_lookup(arena_ctx, fi, &ar, &rt));
                    if (!have_ar && !prism::ds::is_all_ascii(src.ptr, src.len)) {
                        int max_minor = 15;
                        if (f.flags & PRISM_PARSE_FLAG_MAX_PY310) max_minor = 10;
                        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY311) max_minor = 11;
                        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY312) max_minor = 12;
                        prism::py::LexResult lr;
                        prism::py::PyAstArena local_a;
                        uint32_t lrt = PRISM_NONE_U32;
                        PrismStatus pst = prism::py::parse_py_source(src, false, false, false, lr, local_a, &lrt, max_minor);
                        if (pst == PRISM_ERR_NOMEM || pst == PRISM_ERR_OVERFLOW) return pst;
                        if (pst != PRISM_OK) {
                            out_file_status[fi] = 1u;
                            continue;
                        }
                    }
                } else {
                    const prism::py::PyAstArena* ar = nullptr;
                    uint32_t rt = PRISM_NONE_U32;
                    prism::py::LexResult lr;
                    prism::py::PyAstArena local_a;
                    bool have_ar = (arena_lookup && arena_lookup(arena_ctx, fi, &ar, &rt));
                    if (!have_ar) {
                        int max_minor = 15;
                        if (f.flags & PRISM_PARSE_FLAG_MAX_PY310) max_minor = 10;
                        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY311) max_minor = 11;
                        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY312) max_minor = 12;
                        PrismStatus pst = prism::py::parse_py_source(src, false, false, false, lr, local_a, &rt, max_minor);
                        if (pst == PRISM_ERR_NOMEM || pst == PRISM_ERR_OVERFLOW) return pst;
                        if (pst != PRISM_OK) {
                            out_file_status[fi] = 1u;
                            continue;
                        }
                        ar = &local_a;
                    }
                    uint32_t hline = 0;
                    ByteSpan hsym{nullptr, 0};
                    bool oom = false;
                    if (scan_py_deny_list_arena(*ar, rt, &hline, &hsym, &oom)) {
                        uint32_t so = 0, sl = 0;
                        if (!append_pool_bytes(pool, hsym.ptr, hsym.len, &so, &sl)) return PRISM_ERR_NOMEM;
                        if (!items.push(PrismPolicyItem{static_cast<uint32_t>(fi), hline, 0u, {0, 0, 0}, so, sl})) {
                            return PRISM_ERR_NOMEM;
                        }
                    } else if (oom) {
                        return PRISM_ERR_NOMEM;
                    }
                }
            } else {
                for (size_t li = 0; li < lines.len; ++li) {
                    ByteSpan ln{src.ptr + lines.data[li].start, lines.data[li].end - lines.data[li].start};
                    size_t ms = 0, me = 0;
                    if (!find_deny_list_def(ln, &ms, &me)) continue;
                    ByteSpan tail{ln.ptr + me, ln.len - me};
                    if (match_deny_collection_rhs(tail) || match_deny_membership(ln)) {
                        uint32_t so = 0, sl = 0;
                        if (!append_pool_bytes(pool, ln.ptr + ms, me - ms, &so, &sl)) return PRISM_ERR_NOMEM;
                        if (!items.push(PrismPolicyItem{static_cast<uint32_t>(fi), static_cast<uint32_t>(li + 1u), 0u, {0, 0, 0}, so, sl})) {
                            return PRISM_ERR_NOMEM;
                        }
                        break;
                    }
                }
            }
        }

        if (has_git) {
            for (size_t li = 0; li < lines.len; ++li) {
                ByteSpan ln{src.ptr + lines.data[li].start, lines.data[li].end - lines.data[li].start};
                if (match_anchored_remote(ln)) {
                    if (!items.push(PrismPolicyItem{static_cast<uint32_t>(fi), static_cast<uint32_t>(li + 1u), 1u, {0, 0, 0}, 0u, 0u})) {
                        return PRISM_ERR_NOMEM;
                    }
                }
            }
        }

        if (is_js_ts_suffix(suf)) {
            size_t od_pos = 0;
            if (find_on_data(src, &od_pos) && contains_ci_ascii(src, "too large") && !has_stream_halt(src)) {
                uint32_t ln = lf_line_of(src, od_pos);
                if (!items.push(PrismPolicyItem{static_cast<uint32_t>(fi), ln, 2u, {0, 0, 0}, 0u, 0u})) {
                    return PRISM_ERR_NOMEM;
                }
            }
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

// ============================================================================
// 3. Dataset pipeline scar scanner (`prism/llm_anatomy.py:scan_dataset_pipeline_scars`)
// ============================================================================

inline bool is_pipe_path_delim(uint32_t cp) noexcept {
    return cp == '/' || cp == '_' || cp == '.' || cp == '-';
}

inline bool match_data_pipeline_path(ByteSpan p) noexcept {
    static constexpr const char* kExact[] = {
        "dolma", "datatrove", "redpajama", "fineweb", "starcoder",
        "corpus", "curator", "tagger", "taggers"
    };
    static constexpr const char* kOptU[] = {"data", "dataset", "pretrain"};
    static constexpr const char* kOptU2[] = {"pipeline", "pipeline", "data"};
    static constexpr const char* kOptH[] = {"the"};
    static constexpr const char* kPreW[] = {"dedup", "decontam"};
    for (size_t i = 0; i < p.len; ++i) {
        if (i > 0 && p.ptr[i - 1u] != '/') continue;
        size_t e = 0;
        for (size_t k = 0; k < sizeof(kExact) / sizeof(kExact[0]); ++k) {
            if (match_lit_ci(p.ptr, p.len, i, kExact[k], &e) &&
                (e == p.len || is_pipe_path_delim(cp_at(p.ptr, p.len, e)))) return true;
        }
        for (size_t k = 0; k < 3u; ++k) {
            if (match_lit_ci(p.ptr, p.len, i, kOptU[k], &e)) {
                size_t q = (e < p.len && p.ptr[e] == '_') ? (e + 1u) : e;
                size_t e2 = 0;
                if (match_lit_ci(p.ptr, p.len, q, kOptU2[k], &e2) &&
                    (e2 == p.len || is_pipe_path_delim(cp_at(p.ptr, p.len, e2)))) return true;
            }
        }
        if (match_lit_ci(p.ptr, p.len, i, kOptH[0], &e)) {
            size_t q = (e < p.len && (p.ptr[e] == '-' || p.ptr[e] == '_')) ? (e + 1u) : e;
            size_t e2 = 0;
            if (match_lit_ci(p.ptr, p.len, q, "pile", 4u, &e2) &&
                (e2 == p.len || is_pipe_path_delim(cp_at(p.ptr, p.len, e2)))) return true;
        }
        for (size_t k = 0; k < 2u; ++k) {
            if (match_lit_ci(p.ptr, p.len, i, kPreW[k], &e)) {
                while (e < p.len && is_word_at(p.ptr, p.len, e)) e = next_cp_pos(p.ptr, p.len, e);
                if (e == p.len || is_pipe_path_delim(cp_at(p.ptr, p.len, e))) return true;
            }
        }
    }
    return false;
}

inline bool match_generic_pipeline_path(ByteSpan p) noexcept {
    for (size_t i = 0; i < p.len; ++i) {
        if (i > 0 && p.ptr[i - 1u] != '/') continue;
        size_t e = 0;
        if (match_lit_ci(p.ptr, p.len, i, "pipeline", 8u, &e) &&
            (e == p.len || is_pipe_path_delim(cp_at(p.ptr, p.len, e)))) return true;
    }
    return false;
}

inline bool match_wb_list_ci(ByteSpan s, const char* const* words, size_t n) noexcept {
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        if (!at_word_boundary(s.ptr, s.len, i)) continue;
        for (size_t k = 0; k < n; ++k) {
            size_t e = 0;
            if (match_lit_ci(s.ptr, s.len, i, words[k], &e) && at_word_boundary(s.ptr, s.len, e)) return true;
        }
    }
    return false;
}

inline bool match_data_pipeline_hint(ByteSpan s) noexcept {
    static constexpr const char* kExact[] = {
        "dolma", "datatrove", "redpajama", "fineweb", "minhash", "read_jsonl", "write_jsonl"
    };
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        uint32_t c0 = first_cp_ci_byte(s.ptr, s.len, i);
        if (c0 != 'd' && c0 != 'r' && c0 != 'f' && c0 != 'm' && c0 != 'w' && c0 != 'p' && c0 != 'c') continue;
        if (!at_word_boundary(s.ptr, s.len, i)) continue;
        size_t e = 0;
        for (size_t k = 0; k < sizeof(kExact) / sizeof(kExact[0]); ++k) {
            if (match_lit_ci(s.ptr, s.len, i, kExact[k], &e) && at_word_boundary(s.ptr, s.len, e)) return true;
        }
        if (match_lit_ci(s.ptr, s.len, i, "deduplicat", 10u, &e) ||
            match_lit_ci(s.ptr, s.len, i, "decontaminat", 12u, &e)) {
            return true;
        }
        if (match_lit_ci(s.ptr, s.len, i, "pretrain", 8u, &e)) {
            size_t q = e;
            size_t e2 = 0;
            if (match_lit_ci(s.ptr, s.len, q, "ing", 3u, &e2)) q = e2;
            if (q < s.len && s.ptr[q] == '_') ++q;
            if ((match_lit_ci(s.ptr, s.len, q, "corpus", 6u, &e2) ||
                 match_lit_ci(s.ptr, s.len, q, "data", 4u, &e2) ||
                 match_lit_ci(s.ptr, s.len, q, "pipeline", 8u, &e2)) &&
                at_word_boundary(s.ptr, s.len, e2)) return true;
        }
        auto match_opt_u = [&](const char* a, const char* b) noexcept -> bool {
            size_t x = 0, y = 0;
            if (!match_lit_ci(s.ptr, s.len, i, a, &x)) return false;
            if (x < s.len && s.ptr[x] == '_') ++x;
            return match_lit_ci(s.ptr, s.len, x, b, &y) && at_word_boundary(s.ptr, s.len, y);
        };
        if (match_opt_u("common", "crawl") || match_opt_u("c4", "dataset") ||
            match_opt_u("wet", "file") || match_opt_u("warc", "file")) {
            return true;
        }
    }
    return false;
}

inline bool match_dedup_signal(ByteSpan s) noexcept {
    static constexpr const char* kExact[] = {
        "minhash", "lsh", "simhash", "suffix_array", "exact_dedup", "fuzzy_dedup",
        "url_dedup", "line_dedup", "paragraph_dedup", "xxhash", "murmurhash", "sha1_dedup"
    };
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        uint32_t c0 = first_cp_ci_byte(s.ptr, s.len, i);
        if (c0 != 'm' && c0 != 'l' && c0 != 's' && c0 != 'e' && c0 != 'f' && c0 != 'u' && c0 != 'p' && c0 != 'x' && c0 != 'b' && c0 != 'd') continue;
        if (!id_left_ok_ci(s.ptr, i)) continue;
        size_t e = 0;
        for (size_t k = 0; k < sizeof(kExact) / sizeof(kExact[0]); ++k) {
            if (match_lit_ci(s.ptr, s.len, i, kExact[k], &e) && id_right_ok_ci(s.ptr, s.len, e)) return true;
        }
        if (match_lit_ci(s.ptr, s.len, i, "bloom", 5u, &e)) {
            if (e < s.len && s.ptr[e] == '_') ++e;
            size_t e2 = 0;
            if (match_lit_ci(s.ptr, s.len, e, "filter", 6u, &e2) && id_right_ok_ci(s.ptr, s.len, e2)) return true;
        }
        if (match_lit_ci(s.ptr, s.len, i, "dedup", 5u, &e)) {
            if (id_right_ok_ci(s.ptr, s.len, e)) return true;
            size_t e2 = 0;
            if (match_lit_ci(s.ptr, s.len, e, "licat", 5u, &e2)) {
                while (e2 < s.len && is_word_at(s.ptr, s.len, e2)) e2 = next_cp_pos(s.ptr, s.len, e2);
                if (id_right_ok_ci(s.ptr, s.len, e2)) return true;
            }
        }
    }
    return false;
}

inline bool match_decontam_signal(ByteSpan s) noexcept {
    static constexpr const char* kExact[] = {
        "contamination", "ngram_overlap", "n_gram_overlap", "benchmark_filter",
        "eval_overlap", "canary", "test_set_overlap"
    };
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        uint32_t c0 = first_cp_ci_byte(s.ptr, s.len, i);
        if (c0 != 'c' && c0 != 'n' && c0 != 'b' && c0 != 'e' && c0 != 't' && c0 != 'd' && c0 != '1' && c0 != '8') continue;
        if (!id_left_ok_ci(s.ptr, i)) continue;
        size_t e = 0;
        for (size_t k = 0; k < sizeof(kExact) / sizeof(kExact[0]); ++k) {
            if (match_lit_ci(s.ptr, s.len, i, kExact[k], &e) && id_right_ok_ci(s.ptr, s.len, e)) return true;
        }
        if (match_lit_ci(s.ptr, s.len, i, "decontaminat", 12u, &e)) {
            while (e < s.len && is_word_at(s.ptr, s.len, e)) e = next_cp_pos(s.ptr, s.len, e);
            if (id_right_ok_ci(s.ptr, s.len, e)) return true;
        }
        if (match_lit_ci(s.ptr, s.len, i, "13", 2u, &e) || match_lit_ci(s.ptr, s.len, i, "8", 1u, &e)) {
            if (e < s.len && (s.ptr[e] == '-' || s.ptr[e] == '_' || s.ptr[e] == ' ')) ++e;
            size_t e2 = 0;
            if (match_lit_ci(s.ptr, s.len, e, "gram", 4u, &e2) && id_right_ok_ci(s.ptr, s.len, e2)) return true;
        }
    }
    return false;
}

inline bool match_bench_bit(ByteSpan s, uint32_t bit) noexcept {
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        if (!id_left_ok_ci(s.ptr, i)) continue;
        size_t e = 0;
        auto sep_opt = [&](size_t p) noexcept -> size_t {
            return (p < s.len && (s.ptr[p] == '-' || s.ptr[p] == '_' || s.ptr[p] == ' ')) ? p + 1u : p;
        };
        switch (bit) {
            case 0: if (match_lit_ci(s.ptr, s.len, i, "humaneval", 9u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true; break;
            case 1: if (match_lit_ci(s.ptr, s.len, i, "mbpp", 4u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true; break;
            case 2: if (match_lit_ci(s.ptr, s.len, i, "gsm8k", 5u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true; break;
            case 3: if (match_lit_ci(s.ptr, s.len, i, "mmlu", 4u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true; break;
            case 4:
                if (match_lit_ci(s.ptr, s.len, i, "swe", 3u, &e)) {
                    size_t q = sep_opt(e);
                    if (match_lit_ci(s.ptr, s.len, q, "bench", 5u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true;
                }
                break;
            case 5: if (match_lit_ci(s.ptr, s.len, i, "livecodebench", 13u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true; break;
            case 6: if (match_lit_ci(s.ptr, s.len, i, "hellaswag", 9u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true; break;
            case 7:
                if (match_lit_ci(s.ptr, s.len, i, "arc", 3u, &e)) {
                    size_t q = sep_opt(e);
                    if ((match_lit_ci(s.ptr, s.len, q, "easy", 4u, &e) ||
                         match_lit_ci(s.ptr, s.len, q, "challenge", 9u, &e)) &&
                        id_right_ok_ci(s.ptr, s.len, e)) return true;
                }
                break;
            case 8: if (match_lit_ci(s.ptr, s.len, i, "winogrande", 10u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true; break;
            case 9:
                if (match_lit_ci(s.ptr, s.len, i, "hendrycks", 9u, &e)) {
                    size_t q = sep_opt(e);
                    if (match_lit_ci(s.ptr, s.len, q, "math", 4u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true;
                } else if (match_lit_ci(s.ptr, s.len, i, "math", 4u, &e)) {
                    size_t q = sep_opt(e);
                    if (match_lit_ci(s.ptr, s.len, q, "500", 3u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true;
                } else if (match_lit_ci(s.ptr, s.len, i, "competition", 11u, &e)) {
                    size_t q = sep_opt(e);
                    if (match_lit_ci(s.ptr, s.len, q, "math", 4u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true;
                }
                break;
            case 10: if (match_lit_ci(s.ptr, s.len, i, "gpqa", 4u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true; break;
            case 11:
                if (match_lit_ci(s.ptr, s.len, i, "bbh", 3u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true;
                if (match_lit_ci(s.ptr, s.len, i, "big", 3u, &e)) {
                    size_t q = sep_opt(e);
                    if (match_lit_ci(s.ptr, s.len, q, "bench", 5u, &e) && id_right_ok_ci(s.ptr, s.len, e)) return true;
                }
                break;
        }
    }
    return false;
}

inline bool find_pii_file_rx(ByteSpan s, size_t* out_pos) noexcept {
    static constexpr const char* kExact[] = {"pii", "privacy", "scrub", "secret", "credential"};
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        uint32_t c0 = first_cp_ci_byte(s.ptr, s.len, i);
        if (c0 != 'p' && c0 != 's' && c0 != 'c' && c0 != 'r' && c0 != 'a') continue;
        if (!id_left_ok_ci(s.ptr, i)) continue;
        size_t e = 0;
        for (size_t k = 0; k < 5u; ++k) {
            if (match_lit_ci(s.ptr, s.len, i, kExact[k], &e) && id_right_ok_ci(s.ptr, s.len, e)) {
                if (out_pos) *out_pos = i;
                return true;
            }
        }
        if (match_lit_ci(s.ptr, s.len, i, "redact", 6u, &e) || match_lit_ci(s.ptr, s.len, i, "anonymiz", 8u, &e)) {
            while (e < s.len && is_word_at(s.ptr, s.len, e)) e = next_cp_pos(s.ptr, s.len, e);
            if (id_right_ok_ci(s.ptr, s.len, e)) {
                if (out_pos) *out_pos = i;
                return true;
            }
        }
    }
    return false;
}

inline bool match_pii_class(ByteSpan s, uint32_t cls) noexcept {
    auto is_email_left_cp = [](uint32_t cp) noexcept {
        return prism::ds::is_py_word_cp(cp) || cp == '.' || cp == '\\' || cp == ']';
    };
    auto is_email_right_cp = [](uint32_t cp) noexcept {
        return prism::ds::is_py_word_cp(cp) || cp == '.' || cp == '\\' || cp == '[';
    };
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        size_t e = 0;
        if (cls == 0u) {
            // email: (?<![A-Za-z0-9])(?:email|e_mail|mail_addr)(?![A-Za-z0-9])|[\w.\]+]@[\w.\[]+
            if (id_left_ok_ci(s.ptr, i)) {
                if ((match_lit_ci(s.ptr, s.len, i, "email", 5u, &e) ||
                     match_lit_ci(s.ptr, s.len, i, "e_mail", 6u, &e) ||
                     match_lit_ci(s.ptr, s.len, i, "mail_addr", 9u, &e)) &&
                    id_right_ok_ci(s.ptr, s.len, e)) return true;
            }
            if (s.ptr[i] == '@' && i > 0 && i + 1u < s.len) {
                if (is_email_left_cp(cp_before(s.ptr, i)) && is_email_right_cp(cp_at(s.ptr, s.len, i + 1u))) return true;
            }
            continue;
        }
        if (!id_left_ok_ci(s.ptr, i)) continue;
        auto opt_u = [&](const char* a, const char* b) noexcept -> bool {
            size_t x = 0, y = 0;
            if (!match_lit_ci(s.ptr, s.len, i, a, &x)) return false;
            if (x < s.len && s.ptr[x] == '_') ++x;
            return match_lit_ci(s.ptr, s.len, x, b, &y) && id_right_ok_ci(s.ptr, s.len, y);
        };
        if (cls == 1u) {
            if (opt_u("ip", "addr") || opt_u("ip", "address") ||
                ((match_lit_ci(s.ptr, s.len, i, "ipaddress", 9u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "ipv4", 4u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "ipv6", 4u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "remove_ips", 10u, &e)) && id_right_ok_ci(s.ptr, s.len, e))) return true;
        } else if (cls == 2u) {
            if ((match_lit_ci(s.ptr, s.len, i, "phone", 5u, &e) ||
                 match_lit_ci(s.ptr, s.len, i, "telephone", 9u, &e) ||
                 match_lit_ci(s.ptr, s.len, i, "tel_num", 7u, &e)) && id_right_ok_ci(s.ptr, s.len, e)) return true;
        } else if (cls == 3u) {
            if ((match_lit_ci(s.ptr, s.len, i, "ssn", 3u, &e) ||
                 match_lit_ci(s.ptr, s.len, i, "social_security", 15u, &e) ||
                 match_lit_ci(s.ptr, s.len, i, "national_id", 11u, &e) ||
                 match_lit_ci(s.ptr, s.len, i, "tax_id", 6u, &e) ||
                 match_lit_ci(s.ptr, s.len, i, "passport", 8u, &e)) && id_right_ok_ci(s.ptr, s.len, e)) return true;
        } else if (cls == 4u) {
            if (opt_u("api", "key") || opt_u("secret", "key") || opt_u("private", "key") ||
                ((match_lit_ci(s.ptr, s.len, i, "aws_access", 10u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "akia", 4u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "ghp_", 4u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "sk-", 3u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "bearer_token", 12u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "pem_key", 7u, &e)) && id_right_ok_ci(s.ptr, s.len, e))) return true;
        } else if (cls == 5u) {
            if (opt_u("credit", "card") ||
                ((match_lit_ci(s.ptr, s.len, i, "iban", 4u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "luhn", 4u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "card_number", 11u, &e) ||
                  match_lit_ci(s.ptr, s.len, i, "bank_account", 12u, &e)) && id_right_ok_ci(s.ptr, s.len, e))) return true;
        }
    }
    return false;
}

inline bool find_nonraw_regex_backspace(ByteSpan s, size_t* out_start, size_t* out_end) noexcept {
    // re\.compile\(\s*["'][^"']*\\b[^"']*["']
    for (size_t i = 0; i + 11u <= s.len; ++i) {
        if (s.ptr[i] != 'r') continue;
        if (prism::rt::mem_cmp(s.ptr + i, "re.compile(", 11u) != 0) continue;
        size_t q = skip_py_ws(s.ptr, s.len, i + 11u);
        if (q >= s.len || (s.ptr[q] != '"' && s.ptr[q] != '\'')) continue;
        size_t r = q + 1u;
        bool saw_bs_b = false;
        while (r < s.len && s.ptr[r] != '"' && s.ptr[r] != '\'') {
            if (s.ptr[r] == '\\' && r + 1u < s.len && s.ptr[r + 1u] == 'b') saw_bs_b = true;
            ++r;
        }
        if (saw_bs_b && r < s.len && (s.ptr[r] == '"' || s.ptr[r] == '\'')) {
            *out_start = i;
            *out_end = r + 1u;
            return true;
        }
    }
    return false;
}

inline bool find_synthetic_signal(ByteSpan s, size_t* out_start, size_t* out_end) noexcept {
    auto sep_opt = [&](size_t p) noexcept -> size_t {
        return (p < s.len && (s.ptr[p] == '-' || s.ptr[p] == '_' || s.ptr[p] == ' ')) ? p + 1u : p;
    };
    auto pair = [&](size_t pos, const char* a, const char* b, size_t* oe) noexcept -> bool {
        size_t e = 0, e2 = 0;
        if (!match_lit_ci(s.ptr, s.len, pos, a, &e)) return false;
        size_t q = sep_opt(e);
        if (match_lit_ci(s.ptr, s.len, q, b, &e2) && id_right_ok_ci(s.ptr, s.len, e2)) { *oe = e2; return true; }
        return false;
    };
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        uint32_t c0 = first_cp_ci_byte(s.ptr, s.len, i);
        if (c0 != 's' && c0 != 'e' && c0 != 't' && c0 != 'l' && c0 != 'm' && c0 != 'd' && c0 != 'r' && c0 != 'g' && c0 != 'c') continue;
        if (!id_left_ok_ci(s.ptr, i)) continue;
        size_t e = 0;
        if (pair(i, "synthetic", "data", &e) || pair(i, "synth", "data", &e) ||
            pair(i, "self", "instruct", &e) || pair(i, "evol", "instruct", &e) ||
            pair(i, "teacher", "model", &e) || pair(i, "llm", "generated", &e) ||
            pair(i, "model", "generated", &e) || pair(i, "distilled", "data", &e) ||
            pair(i, "distillation", "data", &e) || pair(i, "r1", "distill", &e) ||
            pair(i, "generated", "corpus", &e) || pair(i, "synthetic", "pipeline", &e)) {
            *out_start = i; *out_end = e; return true;
        }
        if ((match_lit_ci(s.ptr, s.len, i, "magpie", 6u, &e) ||
             match_lit_ci(s.ptr, s.len, i, "cosmopedia", 10u, &e)) && id_right_ok_ci(s.ptr, s.len, e)) {
            *out_start = i; *out_end = e; return true;
        }
        if (match_lit_ci(s.ptr, s.len, i, "textbooks", 9u, &e)) {
            size_t q = sep_opt(e);
            size_t e2 = 0;
            if (match_lit_ci(s.ptr, s.len, q, "are", 3u, &e2)) {
                size_t q2 = sep_opt(e2);
                size_t e3 = 0;
                if (match_lit_ci(s.ptr, s.len, q2, "all", 3u, &e3) && id_right_ok_ci(s.ptr, s.len, e3)) {
                    *out_start = i; *out_end = e3; return true;
                }
            }
        }
    }
    return false;
}

inline bool match_provenance_signal(ByteSpan s) noexcept {
    static constexpr const char* kWords[] = {
        "provenance", "data_lineage", "synthetic_lineage", "lineage_id",
        "generator_model", "source_model", "is_synthetic", "origin_tag", "parent_dataset",
        "generation_round", "synthetic_ratio", "model_collapse", "watermark",
        "data_manifest", "attribution_id", "model_version"
    };
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        uint32_t c0 = first_cp_ci_byte(s.ptr, s.len, i);
        if (c0 != 'p' && c0 != 'd' && c0 != 's' && c0 != 'l' && c0 != 'g' && c0 != 'i' && c0 != 'o' && c0 != 'm' && c0 != 'w' && c0 != 'a') continue;
        if (!at_word_boundary(s.ptr, s.len, i)) continue;
        // Negative lookbehind (?<!without\s)(?<!no\s) — walk back UTF-8 code points (İ/ı are 2 bytes!)
        bool lb_bad = false;
        if (i > 0 && prism::ds::is_py_space(cp_before(s.ptr, i))) {
            size_t sp_start = i - 1u;
            if (s.ptr[sp_start] >= 0x80u) {
                while (sp_start > 0 && (s.ptr[sp_start] & 0xC0u) == 0x80u) --sp_start;
            }
            if (match_lit_ci_before(s.ptr, sp_start, "without", 7u) ||
                match_lit_ci_before(s.ptr, sp_start, "no", 2u)) {
                lb_bad = true;
            }
        }
        if (lb_bad) continue;
        for (size_t k = 0; k < sizeof(kWords) / sizeof(kWords[0]); ++k) {
            size_t e = 0;
            if (match_lit_ci(s.ptr, s.len, i, kWords[k], &e) && at_word_boundary(s.ptr, s.len, e)) return true;
        }
    }
    return false;
}

inline bool is_marker_const_name(ByteSpan id, bool* out_oom) noexcept {
    static constexpr const char* kTags[] = {"HINT", "MARKER", "PATTERN", "_RX", "REGEX"};
    Buf<uint8_t> up;
    if (!up.reserve(id.len)) { *out_oom = true; return false; }
    for (size_t i = 0; i < id.len; ++i) {
        uint8_t c = id.ptr[i];
        up.push((c >= 'a' && c <= 'z') ? static_cast<uint8_t>(c - 32u) : c);
    }
    ByteSpan usp{up.data, up.len};
    for (size_t k = 0; k < 5u; ++k) {
        if (usp.contains(kTags[k], prism::rt::c_strlen(kTags[k]))) return true;
    }
    return false;
}

inline bool synth_match_in_marker_const(const prism::py::PyAstArena& A, uint32_t match_ln, bool* out_oom) noexcept {
    *out_oom = false;
    for (size_t i = 0; i < A.nodes.len; ++i) {
        const prism::py::PyNode& nd = A.nodes.data[i];
        if (nd.kind != PRISM_AST_ASSIGN && nd.kind != PRISM_AST_ANN_ASSIGN) continue;
        uint32_t el = nd.end_line ? nd.end_line : nd.line;
        if (match_ln < nd.line || match_ln > el) continue;
        uint8_t want = (nd.kind == PRISM_AST_ASSIGN) ? PRISM_ROLE_TARGETS : PRISM_ROLE_TARGET;
        for (uint32_t k = 0; k < nd.edge_count; ++k) {
            const prism::py::PyEdge& e = A.edges.data[nd.first_edge + k];
            if (e.role != want) continue;
            const prism::py::PyNode& tn = A.nodes.data[e.child];
            if (tn.kind == PRISM_AST_NAME) {
                if (is_marker_const_name(A.str(tn.s1_off, tn.s1_len), out_oom)) return true;
                if (*out_oom) return false;
            }
        }
    }
    return false;
}

inline bool is_ds_test_path(ByteSpan p_norm) noexcept {
    // Match Python `pt.lower()` (ASCII-only here: no non-ASCII code point lowercases into {t,e,s,_}).
    size_t last_slash = p_norm.len;
    for (size_t i = 0; i < p_norm.len; ++i) {
        if (p_norm.ptr[i] == '/') last_slash = i;
    }
    size_t ps = 0;
    for (size_t i = 0; i < p_norm.len; ++i) {
        if (p_norm.ptr[i] == '/') {
            ByteSpan part{p_norm.ptr + ps, i - ps};
            if ((part.len == 5u && match_lit_ascii_ci(part.ptr, 5u, 0, "tests", 5u)) ||
                (part.len == 4u && match_lit_ascii_ci(part.ptr, 4u, 0, "test", 4u))) {
                return true;
            }
            ps = i + 1u;
        }
    }
    size_t base_st = (last_slash == p_norm.len) ? 0u : last_slash + 1u;
    return match_lit_ascii_ci(p_norm.ptr, p_norm.len, base_st, "test_", 5u);
}

inline PrismStatus scan_dataset_scars_impl(
    const PrismRawPyFileIn* files,
    size_t file_count,
    const void* arena_ctx,
    ArenaLookupFn arena_lookup,
    PrismDatasetBatchOut* out,
    uint8_t* out_file_status
) noexcept {
    if (!out || out->struct_size < sizeof(PrismDatasetBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->has_any_dedup = 0u; out->has_any_decontam = 0u; out->has_any_pii = 0u; out->reserved = 0u;
    out->decontam_bench_mask = 0u; out->reserved2 = 0u;
    out->first_pipeline_file_idx = PRISM_NONE_U32; out->has_pipeline_file = 0u;
    out->items = nullptr; out->count = 0; out->str_buf = nullptr; out->str_len = 0;
    if (file_count == 0) return PRISM_OK;
    if (!files || !out_file_status) return PRISM_ERR_INVALID_ARG;
    if (file_count > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
    for (size_t i = 0; i < file_count; ++i) {
        if (files[i].struct_size < sizeof(PrismRawPyFileIn)) return PRISM_ERR_ABI_MISMATCH;
    }
    prism::rt::mem_set(out_file_status, 0, file_count);

    static constexpr const char* kCtxWords[] = {
        "dataset", "corpus", "jsonl", "parquet", "arrow", "pretrain", "tokenize",
        "tokenizer", "shard", "ingest", "documents", "dedup", "decontam",
        "filter_docs", "dataloader", "huggingface"
    };
    static constexpr const char* kDecontamNeedles[] = {
        "contaminat", "benchmark_filter", "eval_overlap", "canary", "test_set_overlap"
    };
    static constexpr const char* kDecontamGramNeedles[] = {
        "gram_overlap", "13-gram", "13_gram", "13 gram", "13gram",
        "8-gram", "8_gram", "8 gram", "8gram"
    };
    static constexpr const char* kSynthNeedles[] = {
        "synth", "instruct", "magpie", "teacher", "distill", "cosmopedia", "textbooks", "generated"
    };

    Buf<PrismDatasetItem> items;
    Buf<uint8_t> pool, pnorm_buf, suf_buf, low_buf, ev_buf;
    uint8_t has_dedup = 0u, has_decontam = 0u, has_pii = 0u, has_pipe = 0u;
    uint16_t decontam_mask = 0u;
    uint32_t first_pipe = PRISM_NONE_U32;

    for (size_t fi = 0; fi < file_count; ++fi) {
        const PrismRawPyFileIn& f = files[fi];
        if (f.path.len > 0 && !f.path.ptr) return PRISM_ERR_INVALID_ARG;
        if (f.src.len > 0 && !f.src.ptr) return PRISM_ERR_INVALID_ARG;
        pnorm_buf.clear();
        if (!pnorm_buf.reserve(f.path.len)) return PRISM_ERR_NOMEM;
        for (size_t i = 0; i < f.path.len; ++i) pnorm_buf.push(f.path.ptr[i] == '\\' ? '/' : f.path.ptr[i]);
        ByteSpan pnorm{pnorm_buf.data, pnorm_buf.len};
        if (is_ds_test_path(pnorm)) continue;
        bool ok_suf = true;
        bool ambig_suf = false;
        ByteSpan suf = path_suffix_lower(pnorm, suf_buf, &ok_suf, &ambig_suf);
        if (!ok_suf) return PRISM_ERR_NOMEM;
        if (ambig_suf) {
            out_file_status[fi] = 1u;
            continue;
        }
        if (span_eq_cstr(suf, ".md") || span_eq_cstr(suf, ".markdown") ||
            span_eq_cstr(suf, ".rst") || span_eq_cstr(suf, ".txt")) {
            continue;
        }
        const size_t saved_items = items.len;
        const size_t saved_pool = pool.len;
        const uint8_t saved_dedup = has_dedup;
        const uint8_t saved_decontam = has_decontam;
        const uint8_t saved_pii = has_pii;
        const uint8_t saved_pipe = has_pipe;
        const uint16_t saved_mask = decontam_mask;
        const uint32_t saved_first_pipe = first_pipe;

        ByteSpan src{f.src.ptr, f.src.len};
        if (!fold_needles_utf8(src, low_buf)) return PRISM_ERR_NOMEM;
        ByteSpan low{low_buf.data, low_buf.len};

        ByteSpan s1500 = prefix_codepoints(src, 1500u);
        ByteSpan s2500 = prefix_codepoints(src, 2500u);
        bool is_pipe = match_data_pipeline_path(pnorm) ||
                       match_data_pipeline_hint(s1500) ||
                       (match_generic_pipeline_path(pnorm) && match_wb_list_ci(s2500, kCtxWords, 16u));
        if (is_pipe && !has_pipe) {
            first_pipe = static_cast<uint32_t>(fi);
            has_pipe = 1u;
        }

        if (!has_dedup && match_dedup_signal(src)) {
            has_dedup = 1u;
        }

        bool decontam_hit = contains_ci_ascii(pnorm, "decontam");
        if (!decontam_hit) {
            if (any_needle(low, kDecontamNeedles, 5u) ||
                (low.contains("gram", 4u) && any_needle(low, kDecontamGramNeedles, 9u))) {
                decontam_hit = match_decontam_signal(src);
            }
        }
        if (decontam_hit) {
            has_decontam = 1u;
            for (uint32_t b = 0; b < 12u; ++b) {
                if ((decontam_mask & (1u << b)) == 0u && match_bench_bit(src, b)) {
                    decontam_mask = static_cast<uint16_t>(decontam_mask | (1u << b));
                }
            }
        }

        ByteSpan low1500 = prefix_codepoints(low, 1500u);
        if (find_pii_file_rx(pnorm, nullptr) || (low1500.contains("pii", 3u) && src.contains("re.compile", 10u))) {
            has_pii = 1u;
            uint8_t pmask = 0u;
            uint32_t missing_cnt = 0u;
            for (uint32_t c = 0; c < 6u; ++c) {
                if (match_pii_class(src, c)) pmask = static_cast<uint8_t>(pmask | (1u << c));
                else ++missing_cnt;
            }
            if (pmask != 0u && (((pmask & (1u << 4)) == 0u) || missing_cnt >= 3u)) {
                size_t pii_pos = 0;
                uint32_t pln = find_pii_file_rx(src, &pii_pos) ? lf_line_of(src, pii_pos) : 1u;
                if (!items.push(PrismDatasetItem{static_cast<uint32_t>(fi), pln, 0u, pmask, {0, 0}, 0u, 0u})) {
                    return PRISM_ERR_NOMEM;
                }
            }
            if (span_eq_cstr(suf, ".py") || span_eq_cstr(suf, ".pyw")) {
                size_t bs_s = 0, bs_e = 0;
                if (find_nonraw_regex_backspace(src, &bs_s, &bs_e)) {
                    if (!snip_utf8(ByteSpan{src.ptr + bs_s, bs_e - bs_s}, 80u, ev_buf)) return PRISM_ERR_NOMEM;
                    uint32_t eo = 0, el = 0;
                    if (!append_pool_bytes(pool, ev_buf.data, ev_buf.len, &eo, &el)) return PRISM_ERR_NOMEM;
                    if (!items.push(PrismDatasetItem{static_cast<uint32_t>(fi), lf_line_of(src, bs_s), 1u, 0u, {0, 0}, eo, el})) {
                        return PRISM_ERR_NOMEM;
                    }
                }
            }
        }

        bool is_code_cfg = span_eq_cstr(suf, ".py") || span_eq_cstr(suf, ".pyw") || span_eq_cstr(suf, ".rs") ||
                           span_eq_cstr(suf, ".yaml") || span_eq_cstr(suf, ".yml") ||
                           span_eq_cstr(suf, ".json") || span_eq_cstr(suf, ".sh") ||
                           span_eq_cstr(suf, ".ts") || span_eq_cstr(suf, ".js");
        if (!is_code_cfg) continue;
        if (any_needle(low, kSynthNeedles, 8u)) {
            size_t sy_s = 0, sy_e = 0;
            if (find_synthetic_signal(src, &sy_s, &sy_e) && !match_provenance_signal(src)) {
                uint32_t match_ln = lf_line_of(src, sy_s);
                bool skip = false;
                if (span_eq_cstr(suf, ".py") || span_eq_cstr(suf, ".pyw")) {
                    const prism::py::PyAstArena* ar = nullptr;
                    uint32_t rt = PRISM_NONE_U32;
                    prism::py::LexResult lr;
                    prism::py::PyAstArena local_a;
                    bool have_ar = (arena_lookup && arena_lookup(arena_ctx, fi, &ar, &rt));
                    if (!have_ar) {
                        int max_minor = 15;
                        if (f.flags & PRISM_PARSE_FLAG_MAX_PY310) max_minor = 10;
                        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY311) max_minor = 11;
                        else if (f.flags & PRISM_PARSE_FLAG_MAX_PY312) max_minor = 12;
                        PrismStatus pst = prism::py::parse_py_source(src, false, false, false, lr, local_a, &rt, max_minor);
                        if (pst == PRISM_ERR_NOMEM || pst == PRISM_ERR_OVERFLOW) return pst;
                        if (pst != PRISM_OK) {
                            // Fail closed to Python: roll back ALL items, pool bytes, and aggregate state for fi.
                            items.len = saved_items;
                            pool.len = saved_pool;
                            has_dedup = saved_dedup;
                            has_decontam = saved_decontam;
                            has_pii = saved_pii;
                            has_pipe = saved_pipe;
                            decontam_mask = saved_mask;
                            first_pipe = saved_first_pipe;
                            out_file_status[fi] = 1u;
                            continue;
                        }
                        ar = &local_a;
                    }
                    bool marker_oom = false;
                    skip = synth_match_in_marker_const(*ar, match_ln, &marker_oom);
                    if (marker_oom) return PRISM_ERR_NOMEM;
                }
                if (!skip) {
                    if (!snip_utf8(ByteSpan{src.ptr + sy_s, sy_e - sy_s}, 80u, ev_buf)) return PRISM_ERR_NOMEM;
                    uint32_t eo = 0, el = 0;
                    if (!append_pool_bytes(pool, ev_buf.data, ev_buf.len, &eo, &el)) return PRISM_ERR_NOMEM;
                    if (!items.push(PrismDatasetItem{static_cast<uint32_t>(fi), match_ln, 2u, 0u, {0, 0}, eo, el})) {
                        return PRISM_ERR_NOMEM;
                    }
                }
            }
        }
    }

    out->has_any_dedup = has_dedup;
    out->has_any_decontam = has_decontam;
    out->has_any_pii = has_pii;
    out->decontam_bench_mask = decontam_mask;
    out->first_pipeline_file_idx = first_pipe;
    out->has_pipeline_file = has_pipe;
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

// ============================================================================
// 4. Eval grader scar scanner (`prism/llm_anatomy.py:scan_eval_grader_scars`)
// ============================================================================

inline bool match_eval_file_hint(ByteSpan pnorm) noexcept {
    static constexpr const char* kHints[] = {
        "eval", "grader", "grading", "scorer", "scoring", "metric", "benchmark",
        "harness", "task", "humaneval", "mbpp", "swebench", "swe_bench",
        "livecodebench", "inspect", "gsm8k", "mmlu", "math", "filter"
    };
    for (size_t i = 0; i < pnorm.len; i = next_cp_pos(pnorm.ptr, pnorm.len, i)) {
        size_t e = 0;
        for (size_t k = 0; k < sizeof(kHints) / sizeof(kHints[0]); ++k) {
            if (match_lit_ci(pnorm.ptr, pnorm.len, i, kHints[k], &e)) return true;
        }
        if (match_lit_ci(pnorm.ptr, pnorm.len, i, "pass", 4u, &e)) {
            if (e < pnorm.len && pnorm.ptr[e] == '_') ++e;
            size_t e2 = 0;
            if (match_lit_ci(pnorm.ptr, pnorm.len, e, "at", 2u, &e2)) {
                if (e2 < pnorm.len && pnorm.ptr[e2] == '_') ++e2;
                size_t e3 = 0;
                if (match_lit_ci(pnorm.ptr, pnorm.len, e2, "k", 1u, &e3)) return true;
            }
        }
    }
    return false;
}

inline bool is_eval_self_test_path(ByteSpan p_norm) noexcept {
    // Match Python `pt.lower()` (ASCII-only here: no non-ASCII code point lowercases into {t,e,s,u,n,i,_}).
    size_t last_slash = p_norm.len;
    for (size_t i = 0; i < p_norm.len; ++i) {
        if (p_norm.ptr[i] == '/') last_slash = i;
    }
    size_t ps = 0;
    for (size_t i = 0; i < p_norm.len; ++i) {
        if (p_norm.ptr[i] == '/') {
            ByteSpan part{p_norm.ptr + ps, i - ps};
            if ((part.len == 5u && match_lit_ascii_ci(part.ptr, 5u, 0, "tests", 5u)) ||
                (part.len == 4u && match_lit_ascii_ci(part.ptr, 4u, 0, "test", 4u)) ||
                (part.len == 10u && match_lit_ascii_ci(part.ptr, 10u, 0, "unit_tests", 10u))) {
                return true;
            }
            ps = i + 1u;
        }
    }
    size_t base_st = (last_slash == p_norm.len) ? 0u : last_slash + 1u;
    return match_lit_ascii_ci(p_norm.ptr, p_norm.len, base_st, "test_", 5u);
}

inline bool match_eval_robust_grader(ByteSpan s) noexcept {
    static constexpr const char* kWords[] = {
        "sympy", "math_verify", "ast.parse", "tree_sitter", "check_correctness",
        "run_tests", "pytest", "unittest", "sandbox", "docker", "execute_code",
        "execution_result", "semantic_equiv", "parse_expr", "is_equiv",
        "grade_execution", "test_patch"
    };
    return match_wb_list_ci(s, kWords, sizeof(kWords) / sizeof(kWords[0]));
}

inline bool match_eval_id_list(ByteSpan s, const char* const* words, size_t n) noexcept {
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        if (!id_left_ok_ci(s.ptr, i)) continue;
        for (size_t k = 0; k < n; ++k) {
            size_t e = 0;
            if (match_lit_ci(s.ptr, s.len, i, words[k], &e) && id_right_ok_ci(s.ptr, s.len, e)) return true;
        }
    }
    return false;
}

inline bool find_brittle_grader(ByteSpan s, size_t* out_s, size_t* out_e) noexcept {
    static constexpr const char* kReFns[] = {"re.search", "re.match", "re.findall", "re.sub"};
    static constexpr const char* kKw[] = {"answer", "boxed", "####", "final", "yes", "no"};
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        size_t e = 0;
        for (size_t k = 0; k < 4u; ++k) {
            if (match_lit_ci(s.ptr, s.len, i, kReFns[k], &e)) {
                size_t ws = skip_py_ws(s.ptr, s.len, e);
                if (ws < s.len && s.ptr[ws] == '(') {
                    for (size_t r = ws + 1u; r < s.len && s.ptr[r] != ')'; r = next_cp_pos(s.ptr, s.len, r)) {
                        for (size_t kw = 0; kw < 6u; ++kw) {
                            size_t ke = 0;
                            if (match_lit_ci(s.ptr, s.len, r, kKw[kw], &ke)) {
                                *out_s = i; *out_e = ke; return true;
                            }
                        }
                        // Python raw regex `\\([A-D]\\)` matches `\` + `[A-D]` (re.I) + `\`.
                        if (s.ptr[r] == '\\' && r + 1u < s.len) {
                            size_t mid_end = next_cp_pos(s.ptr, s.len, r + 1u);
                            uint32_t mc = icase_cp(cp_at(s.ptr, s.len, r + 1u));
                            if (mc >= 'a' && mc <= 'd' && mid_end < s.len && s.ptr[mid_end] == '\\') {
                                *out_s = i; *out_e = mid_end + 1u; return true;
                            }
                        }
                    }
                }
            }
        }
        if (match_lit_ci(s.ptr, s.len, i, "metric", 6u, &e)) {
            size_t q = skip_py_ws(s.ptr, s.len, e);
            if (q < s.len && s.ptr[q] == ':') {
                size_t q2 = skip_py_ws(s.ptr, s.len, q + 1u);
                size_t e2 = 0;
                if (match_lit_ci(s.ptr, s.len, q2, "exact_match", 11u, &e2) && at_word_boundary(s.ptr, s.len, e2)) {
                    *out_s = i; *out_e = e2; return true;
                }
            }
        }
        if (match_lit_ci(s.ptr, s.len, i, "regexes_to_ignore", 17u, &e) ||
            match_lit_ci(s.ptr, s.len, i, "filter_list", 11u, &e)) {
            size_t q = skip_py_ws(s.ptr, s.len, e);
            if (q < s.len && s.ptr[q] == ':') {
                size_t colon = q + 1u;
                // Negative lookahead: (?![ \t]*\[\s*\](?:[ \t]*(?:#[^\n]*)?(?:\n|$)))
                size_t t = colon;
                while (t < s.len && (s.ptr[t] == ' ' || s.ptr[t] == '\t')) ++t;
                bool empty_list = false;
                if (t < s.len && s.ptr[t] == '[') {
                    size_t t2 = skip_py_ws(s.ptr, s.len, t + 1u);
                    if (t2 < s.len && s.ptr[t2] == ']') {
                        size_t t3 = t2 + 1u;
                        while (t3 < s.len && (s.ptr[t3] == ' ' || s.ptr[t3] == '\t')) ++t3;
                        if (t3 < s.len && s.ptr[t3] == '#') {
                            while (t3 < s.len && s.ptr[t3] != '\n') ++t3;
                        }
                        if (t3 == s.len || s.ptr[t3] == '\n') empty_list = true;
                    }
                }
                if (!empty_list) { *out_s = i; *out_e = colon; return true; }
            }
        }
        if (match_lit_ci(s.ptr, s.len, i, ".strip().lower()", 16u, &e)) {
            size_t q = skip_py_ws(s.ptr, s.len, e);
            if (q + 1u < s.len && s.ptr[q] == '=' && s.ptr[q + 1u] == '=') {
                *out_s = i; *out_e = q + 2u; return true;
            }
        }
        if (match_lit_ci(s.ptr, s.len, i, "exact_match", 11u, &e) ||
            match_lit_ci(s.ptr, s.len, i, "string_match", 12u, &e) ||
            match_lit_ci(s.ptr, s.len, i, "extract_answer", 14u, &e)) {
            size_t q = skip_py_ws(s.ptr, s.len, e);
            if (q < s.len && s.ptr[q] == '(') { *out_s = i; *out_e = q + 1u; return true; }
        }
        if (match_lit_ci(s.ptr, s.len, i, "answer_pattern", 14u, &e) ||
            match_lit_ci(s.ptr, s.len, i, "extracted_answer", 16u, &e)) {
            *out_s = i; *out_e = e; return true;
        }
    }
    return false;
}

inline bool find_nondet_temp(ByteSpan s, size_t* out_s, size_t* out_e) noexcept {
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        size_t e = 0;
        size_t st = i;
        if (s.ptr[st] == '\'' || s.ptr[st] == '"') {
            if (!match_lit_ci(s.ptr, s.len, st + 1u, "temperature", 11u, &e)) continue;
            if (e < s.len && (s.ptr[e] == '\'' || s.ptr[e] == '"')) ++e;
        } else if (match_lit_ci(s.ptr, s.len, st, "temperature", 11u, &e)) {
            if (e < s.len && (s.ptr[e] == '\'' || s.ptr[e] == '"')) ++e;
        } else if (at_word_boundary(s.ptr, s.len, st) && match_lit_ci(s.ptr, s.len, st, "do_sample", 9u, &e)) {
            size_t q = skip_py_ws(s.ptr, s.len, e);
            if (q < s.len && (s.ptr[q] == ':' || s.ptr[q] == '=')) {
                size_t q2 = skip_py_ws(s.ptr, s.len, q + 1u);
                size_t e2 = 0;
                if (match_lit_ci(s.ptr, s.len, q2, "true", 4u, &e2) && at_word_boundary(s.ptr, s.len, e2)) {
                    *out_s = st; *out_e = e2; return true;
                }
            }
            continue;
        } else {
            continue;
        }
        size_t q = skip_py_ws(s.ptr, s.len, e);
        if (q >= s.len || (s.ptr[q] != ':' && s.ptr[q] != '=')) continue;
        size_t q2 = skip_py_ws(s.ptr, s.len, q + 1u);
        if (q2 >= s.len) continue;
        // 0?\.[0-9]*[1-9]\d*
        size_t t = q2;
        if (s.ptr[t] == '0') ++t;
        if (t < s.len && s.ptr[t] == '.') {
            ++t;
            size_t last_nz = 0;
            while (t < s.len && s.ptr[t] >= '0' && s.ptr[t] <= '9') {
                if (s.ptr[t] != '0') last_nz = t + 1u;
                ++t;
            }
            if (last_nz > 0) {
                size_t fin = last_nz;
                while (fin < s.len && is_py_re_digit(cp_at(s.ptr, s.len, fin))) fin = next_cp_pos(s.ptr, s.len, fin);
                *out_s = st; *out_e = fin; return true;
            }
        }
        // [1-9](?:\.\d+)?
        if (s.ptr[q2] >= '1' && s.ptr[q2] <= '9') {
            size_t fin = q2 + 1u;
            if (fin < s.len && s.ptr[fin] == '.' && fin + 1u < s.len && is_py_re_digit(cp_at(s.ptr, s.len, fin + 1u))) {
                fin += 1u;
                while (fin < s.len && is_py_re_digit(cp_at(s.ptr, s.len, fin))) fin = next_cp_pos(s.ptr, s.len, fin);
            }
            *out_s = st; *out_e = fin; return true;
        }
    }
    return false;
}

inline bool find_format_trivia(ByteSpan s, size_t* out_s, size_t* out_e) noexcept {
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        size_t e = 0;
        if (match_lit_ci(s.ptr, s.len, i, "final", 5u, &e)) {
            size_t q = skip_py_ws(s.ptr, s.len, e);
            size_t e2 = 0;
            if (q > e && match_lit_ci(s.ptr, s.len, q, "answer", 6u, &e2)) {
                size_t q2 = skip_py_ws(s.ptr, s.len, e2);
                if (q2 < s.len && s.ptr[q2] == ':') { *out_s = i; *out_e = q2 + 1u; return true; }
            }
        }
        if (match_lit_ci(s.ptr, s.len, i, "the", 3u, &e)) {
            size_t q = skip_py_ws(s.ptr, s.len, e);
            if (q > e) {
                size_t e2 = 0;
                if (match_lit_ci(s.ptr, s.len, q, "final", 5u, &e2)) {
                    size_t qf = skip_py_ws(s.ptr, s.len, e2);
                    if (qf > e2) q = qf;
                }
                if (match_lit_ci(s.ptr, s.len, q, "answer", 6u, &e2)) {
                    size_t q2 = skip_py_ws(s.ptr, s.len, e2);
                    size_t e3 = 0;
                    if (q2 > e2 && match_lit_ci(s.ptr, s.len, q2, "is", 2u, &e3)) {
                        size_t q3 = skip_py_ws(s.ptr, s.len, e3);
                        if (q3 < s.len && s.ptr[q3] == ':') { *out_s = i; *out_e = q3 + 1u; return true; }
                        *out_s = i; *out_e = e3; return true;
                    }
                }
            }
        }
        if (match_lit_ci(s.ptr, s.len, i, "answer", 6u, &e)) {
            size_t q = skip_py_ws(s.ptr, s.len, e);
            if (q < s.len && s.ptr[q] == ':') {
                size_t q2 = skip_py_ws(s.ptr, s.len, q + 1u);
                if (q2 < s.len && s.ptr[q2] == '\\') ++q2;
                if (q2 < s.len && s.ptr[q2] == '(') ++q2;
                if (q2 < s.len && s.ptr[q2] == '[') ++q2;
                if (q2 < s.len) {
                    uint32_t c = icase_cp(cp_at(s.ptr, s.len, q2));
                    if (c >= 'a' && c <= 'd') { *out_s = i; *out_e = next_cp_pos(s.ptr, s.len, q2); return true; }
                }
            }
        }
        if (match_lit_cs(s.ptr, s.len, i, "####", 4u, &e)) {
            size_t q = skip_py_ws(s.ptr, s.len, e);
            if (q < s.len && s.ptr[q] == '\\') { *out_s = i; *out_e = q + 1u; return true; }
        }
        if (match_lit_cs(s.ptr, s.len, i, "```", 3u, &e)) {
            size_t e2 = 0;
            if (match_lit_ci(s.ptr, s.len, e, "python", 6u, &e2) || match_lit_ci(s.ptr, s.len, e, "json", 4u, &e2)) {
                *out_s = i; *out_e = e2; return true;
            }
            *out_s = i; *out_e = e; return true;
        }
        if (s.ptr[i] == '<') {
            size_t q = skip_py_ws(s.ptr, s.len, i + 1u);
            if (q < s.len && s.ptr[q] == '/') q = skip_py_ws(s.ptr, s.len, q + 1u);
            size_t e2 = 0;
            if (match_lit_ci(s.ptr, s.len, q, "answer", 6u, &e2) ||
                match_lit_ci(s.ptr, s.len, q, "final", 5u, &e2) ||
                match_lit_ci(s.ptr, s.len, q, "solution", 8u, &e2)) {
                size_t q2 = skip_py_ws(s.ptr, s.len, e2);
                if (q2 < s.len && s.ptr[q2] == '>') { *out_s = i; *out_e = q2 + 1u; return true; }
            }
        }
        if (match_lit_ci(s.ptr, s.len, i, ".startswith", 11u, &e) || match_lit_ci(s.ptr, s.len, i, ".endswith", 9u, &e)) {
            size_t q = skip_py_ws(s.ptr, s.len, e);
            if (q < s.len && s.ptr[q] == '(') {
                size_t q2 = skip_py_ws(s.ptr, s.len, q + 1u);
                if (q2 < s.len && (s.ptr[q2] == '\'' || s.ptr[q2] == '"')) {
                    size_t e2 = 0;
                    if (match_lit_ci(s.ptr, s.len, q2 + 1u, "answer", 6u, &e2) ||
                        match_lit_ci(s.ptr, s.len, q2 + 1u, "final", 5u, &e2) ||
                        match_lit_ci(s.ptr, s.len, q2 + 1u, "```", 3u, &e2) ||
                        match_lit_ci(s.ptr, s.len, q2 + 1u, "<answer", 7u, &e2)) {
                        *out_s = i; *out_e = e2; return true;
                    }
                }
            }
        }
    }
    return false;
}

inline bool match_py_assert_or_parse_line(ByteSpan s) noexcept {
    static constexpr const char* kRe[] = {"re.search", "re.match", "re.findall", "re.compile", "re.sub", "re.split"};
    static constexpr const char* kPlain[] = {
        "pattern", "regex", "extract", "==", "!=",
        ".startswith(", ".endswith(", ".split(", ".strip(", "replace("
    };
    for (size_t i = 0; i < s.len; i = next_cp_pos(s.ptr, s.len, i)) {
        size_t e = 0;
        for (size_t k = 0; k < 6u; ++k) if (match_lit_ci(s.ptr, s.len, i, kRe[k], &e)) return true;
        for (size_t k = 0; k < sizeof(kPlain) / sizeof(kPlain[0]); ++k) if (match_lit_ci(s.ptr, s.len, i, kPlain[k], &e)) return true;
        if (at_word_boundary(s.ptr, s.len, i) && match_lit_ci(s.ptr, s.len, i, "in", 2u, &e) && at_word_boundary(s.ptr, s.len, e)) {
            return true;
        }
    }
    return false;
}

inline bool scan_eval_unsafe_exec_arena(
    const prism::py::PyAstArena& A,
    uint32_t root,
    uint8_t* out_kind, /* 0=none, 1=inproc_exec, 2=shell_true */
    uint32_t* out_line,
    bool* out_oom
) noexcept {
    *out_oom = false;
    *out_kind = 0u;
    if (root >= A.nodes.len) return false;
    bool shad_exec = false, shad_eval = false;
    for (size_t i = 0; i < A.nodes.len; ++i) {
        const prism::py::PyNode& nd = A.nodes.data[i];
        ByteSpan nm{nullptr, 0};
        if (nd.kind == PRISM_AST_FUNCTION_DEF || nd.kind == PRISM_AST_ASYNC_FUNCTION_DEF ||
            nd.kind == PRISM_AST_CLASS_DEF || nd.kind == PRISM_AST_ARG) {
            nm = A.str(nd.s1_off, nd.s1_len);
        } else if (nd.kind == PRISM_AST_NAME && nd.ctx == prism::py::PY_CTX_STORE) {
            nm = A.str(nd.s1_off, nd.s1_len);
        }
        if (nm.len == 4u) {
            if (span_eq_cstr(nm, "exec")) shad_exec = true;
            else if (span_eq_cstr(nm, "eval")) shad_eval = true;
        }
    }
    Buf<uint32_t> q;
    if (!q.push(root)) { *out_oom = true; return false; }
    size_t head = 0;
    while (head < q.len) {
        uint32_t nid = q.data[head++];
        const prism::py::PyNode& nd = A.nodes.data[nid];
        if (nd.kind == PRISM_AST_CALL) {
            uint32_t fn_id = PRISM_NONE_U32;
            uint32_t first_arg = PRISM_NONE_U32;
            bool shell_true = false;
            for (uint32_t k = 0; k < nd.edge_count; ++k) {
                const prism::py::PyEdge& e = A.edges.data[nd.first_edge + k];
                if (e.role == PRISM_ROLE_FUNC) fn_id = e.child;
                else if (e.role == PRISM_ROLE_ARGS && first_arg == PRISM_NONE_U32) first_arg = e.child;
                else if (e.role == PRISM_ROLE_KEYWORDS) {
                    const prism::py::PyNode& kw = A.nodes.data[e.child];
                    if (span_eq_cstr(A.str(kw.s1_off, kw.s1_len), "shell")) {
                        for (uint32_t m = 0; m < kw.edge_count; ++m) {
                            if (kw.edge_count > 0 && A.edges.data[kw.first_edge + m].role == PRISM_ROLE_VALUE) {
                                const prism::py::PyNode& kv = A.nodes.data[A.edges.data[kw.first_edge + m].child];
                                if (kv.kind == PRISM_AST_CONSTANT && (kv.flags & prism::py::PYF_CONST_TRUE)) {
                                    shell_true = true;
                                }
                            }
                        }
                    }
                }
            }
            if (fn_id != PRISM_NONE_U32) {
                const prism::py::PyNode& fn = A.nodes.data[fn_id];
                if (fn.kind == PRISM_AST_NAME) {
                    ByteSpan id = A.str(fn.s1_off, fn.s1_len);
                    if ((span_eq_cstr(id, "exec") && !shad_exec) || (span_eq_cstr(id, "eval") && !shad_eval)) {
                        *out_kind = 1u;
                        *out_line = nd.line ? nd.line : 1u;
                        return true;
                    }
                } else if (fn.kind == PRISM_AST_ATTRIBUTE && shell_true && first_arg != PRISM_NONE_U32 &&
                           A.nodes.data[first_arg].kind != PRISM_AST_CONSTANT) {
                    ByteSpan at = A.str(fn.s1_off, fn.s1_len);
                    if (span_eq_cstr(at, "run") || span_eq_cstr(at, "Popen") || span_eq_cstr(at, "call") ||
                        span_eq_cstr(at, "check_call") || span_eq_cstr(at, "check_output")) {
                        *out_kind = 2u;
                        *out_line = nd.line ? nd.line : 1u;
                        return true;
                    }
                }
            }
        }
        for (uint32_t k = 0; k < nd.edge_count; ++k) {
            if (!q.push(A.edges.data[nd.first_edge + k].child)) { *out_oom = true; return false; }
        }
    }
    return false;
}

inline bool collect_py_doc_lines_arena(
    const prism::py::PyAstArena& A,
    size_t num_lines,
    Buf<uint8_t>& is_doc_line
) noexcept {
    if (!is_doc_line.resize_zero(num_lines + 1u)) return false;
    for (size_t i = 0; i < A.nodes.len; ++i) {
        const prism::py::PyNode& nd = A.nodes.data[i];
        if (nd.kind != PRISM_AST_MODULE && nd.kind != PRISM_AST_CLASS_DEF &&
            nd.kind != PRISM_AST_FUNCTION_DEF && nd.kind != PRISM_AST_ASYNC_FUNCTION_DEF) {
            continue;
        }
        for (uint32_t k = 0; k < nd.edge_count; ++k) {
            const prism::py::PyEdge& e = A.edges.data[nd.first_edge + k];
            if (e.role != PRISM_ROLE_BODY) continue;
            const prism::py::PyNode& st0 = A.nodes.data[e.child];
            if (st0.kind == PRISM_AST_EXPR) {
                for (uint32_t m = 0; m < st0.edge_count; ++m) {
                    const prism::py::PyEdge& ve = A.edges.data[st0.first_edge + m];
                    if (ve.role == PRISM_ROLE_VALUE) {
                        const prism::py::PyNode& v = A.nodes.data[ve.child];
                        if (v.kind == PRISM_AST_CONSTANT && (v.flags & prism::py::PYF_CONST_STR)) {
                            uint32_t s = st0.line, el = st0.end_line ? st0.end_line : s;
                            if (s >= 1u) {
                                for (uint32_t ln = s; ln <= el && ln <= num_lines; ++ln) {
                                    is_doc_line.data[ln] = 1u;
                                }
                            }
                        }
                        break;
                    }
                }
            }
            break; // only first body statement
        }
    }
    return true;
}

inline PrismStatus scan_eval_scars_impl(
    const PrismRawPyFileIn* files,
    size_t file_count,
    uint32_t ledger_flags,
    const void* arena_ctx,
    ArenaLookupFn arena_lookup,
    PrismEvalBatchOut* out,
    uint8_t* out_file_status
) noexcept {
    if (!out || out->struct_size < sizeof(PrismEvalBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr; out->count = 0; out->str_buf = nullptr; out->str_len = 0;
    if (file_count == 0) return PRISM_OK;
    if (!files || !out_file_status) return PRISM_ERR_INVALID_ARG;
    if (file_count > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
    if (file_count > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
    for (size_t i = 0; i < file_count; ++i) {
        if (files[i].struct_size < sizeof(PrismRawPyFileIn)) return PRISM_ERR_ABI_MISMATCH;
    }
    prism::rt::mem_set(out_file_status, 0, file_count);

    static constexpr const char* kGenCtx[] = {
        "completion", "generated", "candidate", "solution", "prediction", "model_output",
        "response", "check_program", "code_str", "fn_text", "test_code", "patch",
        "submission", "tmp_sol", "exec_globals"
    };
    static constexpr const char* kOsSandbox[] = {
        "docker", "container", "sandbox", "bwrap", "bubblewrap", "firejail", "nsjail",
        "seccomp", "gvisor", "chroot", "modal", "e2b", "kubernetes", "podman", "vm_exec"
    };
    static constexpr const char* kInprocGuard[] = {
        "reliability_guard", "setrlimit", "rlimit_", "restricted_globals"
    };
    static constexpr const char* kSeedPassk[] = {
        "seed", "random_seed", "manual_seed", "pass@k", "pass_at_k", "n_samples",
        "num_samples", "repeats", "num_return_sequences", "avg_at_k", "best_of_n"
    };

    const bool robust_trusted = (ledger_flags & PRISM_EVAL_F_ROBUST_TRUSTED) != 0u;
    const bool sandbox_trusted = (ledger_flags & PRISM_EVAL_F_OS_SANDBOX_TRUSTED) != 0u;

    Buf<PrismEvalItem> items;
    Buf<uint8_t> pool, pnorm_buf, suf_buf, ev_buf, doc_lines;
    Buf<LineSpan> lines;

    for (size_t fi = 0; fi < file_count; ++fi) {
        const PrismRawPyFileIn& f = files[fi];
        if (f.path.len > 0 && !f.path.ptr) return PRISM_ERR_INVALID_ARG;
        if (f.src.len > 0 && !f.src.ptr) return PRISM_ERR_INVALID_ARG;
        pnorm_buf.clear();
        if (!pnorm_buf.reserve(f.path.len)) return PRISM_ERR_NOMEM;
        for (size_t i = 0; i < f.path.len; ++i) pnorm_buf.push(f.path.ptr[i] == '\\' ? '/' : f.path.ptr[i]);
        ByteSpan pnorm{pnorm_buf.data, pnorm_buf.len};
        bool ok_suf = true;
        bool ambig_suf = false;
        ByteSpan suf = path_suffix_lower(pnorm, suf_buf, &ok_suf, &ambig_suf);
        if (!ok_suf) return PRISM_ERR_NOMEM;
        if (ambig_suf) {
            out_file_status[fi] = 1u;
            continue;
        }
        bool is_py = span_eq_cstr(suf, ".py") || span_eq_cstr(suf, ".pyw");
        if (!is_py && !span_eq_cstr(suf, ".yaml") && !span_eq_cstr(suf, ".yml") &&
            !span_eq_cstr(suf, ".js") && !span_eq_cstr(suf, ".ts") &&
            !span_eq_cstr(suf, ".mjs") && !span_eq_cstr(suf, ".sh")) {
            continue;
        }
        ByteSpan src{f.src.ptr, f.src.len};
        ByteSpan s1200 = prefix_codepoints(src, 1200u);
        ByteSpan s2000 = prefix_codepoints(src, 2000u);
        bool is_eval_ctx = match_eval_file_hint(pnorm) ||
                           s1200.contains("lm_eval", 7u) ||
                           s2000.contains("exact_match", 11u) ||
                           s2000.contains("score(", 6u);
        if (!is_eval_ctx || is_eval_self_test_path(pnorm)) continue;

        // If a .py eval-context file contains '#' AND raw src hits any comment-stripped guard keyword,
        // delegate exact tokenize-based strip_py_comments() to Python (rare, 100% exact).
        if (is_py && src.contains_byte('#') &&
            (match_eval_robust_grader(src) ||
             match_eval_id_list(src, kOsSandbox, sizeof(kOsSandbox) / sizeof(kOsSandbox[0])) ||
             match_eval_id_list(src, kInprocGuard, sizeof(kInprocGuard) / sizeof(kInprocGuard[0])))) {
            out_file_status[fi] = 1u;
            continue;
        }

        // For .py files, parse (or reuse fused PyAstArena) once; fail closed on unsupported/syntax edge.
        const prism::py::PyAstArena* ar = nullptr;
        uint32_t rt = PRISM_NONE_U32;
        prism::py::LexResult lr;
        prism::py::PyAstArena local_a;
        if (is_py) {
            bool have_ar = (arena_lookup && arena_lookup(arena_ctx, fi, &ar, &rt));
            if (!have_ar) {
                int max_minor = 15;
                if (f.flags & PRISM_PARSE_FLAG_MAX_PY310) max_minor = 10;
                else if (f.flags & PRISM_PARSE_FLAG_MAX_PY311) max_minor = 11;
                else if (f.flags & PRISM_PARSE_FLAG_MAX_PY312) max_minor = 12;
                PrismStatus pst = prism::py::parse_py_source(src, false, false, false, lr, local_a, &rt, max_minor);
                if (pst == PRISM_ERR_NOMEM || pst == PRISM_ERR_OVERFLOW) return pst;
                if (pst != PRISM_OK) {
                    out_file_status[fi] = 1u;
                    continue;
                }
                ar = &local_a;
            }
        }

        bool raw_robust = match_eval_robust_grader(src);
        bool has_robust = raw_robust && robust_trusted;
        uint8_t rnote = (raw_robust && !has_robust) ? 1u : 0u;

        // 1. Brittle regex / exact-string grader
        size_t bs = 0, be = 0;
        if (!has_robust && find_brittle_grader(src, &bs, &be)) {
            if (!snip_utf8(ByteSpan{src.ptr + bs, be - bs}, 80u, ev_buf)) return PRISM_ERR_NOMEM;
            uint32_t eo = 0, el = 0;
            if (!append_pool_bytes(pool, ev_buf.data, ev_buf.len, &eo, &el)) return PRISM_ERR_NOMEM;
            if (!items.push(PrismEvalItem{static_cast<uint32_t>(fi), lf_line_of(src, bs), 0u, rnote, {0, 0}, eo, el})) {
                return PRISM_ERR_NOMEM;
            }
        }

        bool need_lines = false;
        bool check_nondet = !match_eval_id_list(src, kSeedPassk, sizeof(kSeedPassk) / sizeof(kSeedPassk[0]));
        if (is_py || check_nondet) need_lines = true;
        if (need_lines && !py_splitlines(src, lines)) return PRISM_ERR_NOMEM;

        // 2. AST-verified unsandboxed / monkeypatch-only exec
        if (is_py) {
            uint8_t ek = 0u;
            uint32_t eln = 1u;
            bool oom = false;
            bool hit = scan_eval_unsafe_exec_arena(*ar, rt, &ek, &eln, &oom);
            if (oom) return PRISM_ERR_NOMEM;
            bool raw_os = match_eval_id_list(src, kOsSandbox, sizeof(kOsSandbox) / sizeof(kOsSandbox[0]));
            bool has_os = raw_os && sandbox_trusted;
            if (hit && match_eval_id_list(src, kGenCtx, sizeof(kGenCtx) / sizeof(kGenCtx[0])) && !has_os) {
                uint8_t snote = (raw_os && !has_os) ? 2u : 0u;
                ByteSpan ev_raw{nullptr, 0};
                if (eln >= 1u && eln <= lines.len) {
                    LineSpan ls = lines.data[eln - 1u];
                    ev_raw = prism::ast_ir::trim_py_space(ByteSpan{src.ptr + ls.start, ls.end - ls.start});
                } else {
                    ev_raw = prism::ds::cspan(ek == 1u ? "exec(...)" : "subprocess(..., shell=True)");
                }
                if (!snip_utf8(ev_raw, 80u, ev_buf)) return PRISM_ERR_NOMEM;
                uint32_t eo = 0, el = 0;
                if (!append_pool_bytes(pool, ev_buf.data, ev_buf.len, &eo, &el)) return PRISM_ERR_NOMEM;
                uint8_t out_k = 2u;
                if (ek == 1u && match_eval_id_list(src, kInprocGuard, sizeof(kInprocGuard) / sizeof(kInprocGuard[0]))) {
                    out_k = 1u;
                } else if (ek == 2u) {
                    out_k = 3u;
                }
                if (!items.push(PrismEvalItem{static_cast<uint32_t>(fi), eln, out_k, snote, {0, 0}, eo, el})) {
                    return PRISM_ERR_NOMEM;
                }
            }
        }

        // 3. Non-deterministic sampling config
        if (check_nondet) {
            for (size_t li = 0; li < lines.len; ++li) {
                LineSpan ls = lines.data[li];
                size_t code_end = ls.end;
                for (size_t q = ls.start; q < ls.end; ++q) {
                    if (src.ptr[q] == '#') { code_end = q; break; }
                }
                size_t ts = 0, te = 0;
                if (find_nondet_temp(ByteSpan{src.ptr + ls.start, code_end - ls.start}, &ts, &te)) {
                    if (!snip_utf8(ByteSpan{src.ptr + ls.start + ts, te - ts}, 80u, ev_buf)) return PRISM_ERR_NOMEM;
                    uint32_t eo = 0, el = 0;
                    if (!append_pool_bytes(pool, ev_buf.data, ev_buf.len, &eo, &el)) return PRISM_ERR_NOMEM;
                    if (!items.push(PrismEvalItem{static_cast<uint32_t>(fi), static_cast<uint32_t>(li + 1u), 4u, 0u, {0, 0}, eo, el})) {
                        return PRISM_ERR_NOMEM;
                    }
                    break;
                }
            }
        }

        // 4. Prompt-format trivia assertions
        if (!has_robust) {
            if (is_py) {
                if (!collect_py_doc_lines_arena(*ar, lines.len, doc_lines)) return PRISM_ERR_NOMEM;
                for (size_t li = 0; li < lines.len; ++li) {
                    if (doc_lines.data[li + 1u]) continue;
                    LineSpan ls = lines.data[li];
                    ByteSpan ln{src.ptr + ls.start, ls.end - ls.start};
                    ByteSpan ltrim = prism::ast_ir::ltrim_py_space(ln);
                    if (ltrim.len > 0 && ltrim.ptr[0] == '#') continue;
                    size_t fs = 0, fe = 0;
                    if (find_format_trivia(ln, &fs, &fe) && match_py_assert_or_parse_line(ln)) {
                        if (!snip_utf8(ByteSpan{ln.ptr + fs, fe - fs}, 80u, ev_buf)) return PRISM_ERR_NOMEM;
                        uint32_t eo = 0, el = 0;
                        if (!append_pool_bytes(pool, ev_buf.data, ev_buf.len, &eo, &el)) return PRISM_ERR_NOMEM;
                        if (!items.push(PrismEvalItem{static_cast<uint32_t>(fi), static_cast<uint32_t>(li + 1u), 5u, rnote, {0, 0}, eo, el})) {
                            return PRISM_ERR_NOMEM;
                        }
                        break;
                    }
                }
            } else {
                size_t fs = 0, fe = 0;
                if (find_format_trivia(src, &fs, &fe)) {
                    if (!snip_utf8(ByteSpan{src.ptr + fs, fe - fs}, 80u, ev_buf)) return PRISM_ERR_NOMEM;
                    uint32_t eo = 0, el = 0;
                    if (!append_pool_bytes(pool, ev_buf.data, ev_buf.len, &eo, &el)) return PRISM_ERR_NOMEM;
                    if (!items.push(PrismEvalItem{static_cast<uint32_t>(fi), lf_line_of(src, fs), 5u, rnote, {0, 0}, eo, el})) {
                        return PRISM_ERR_NOMEM;
                    }
                }
            }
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

} // namespace prism::scar

#endif // PRISM_NATIVE_KERNELS_SCAR_SCANNERS_HPP
