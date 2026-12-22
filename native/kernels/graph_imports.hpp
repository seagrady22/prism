// Stage 8d: Libc-only C++20 + 0-import WASM polyglot graph import & reference batch extractor.
// Exact regex-parity port of prism/eidophone.py extractors for JS/TS, C/C++, Rust, Swift, Go,
// plus cross-language _SYM_WORD_RX identifier scanning.
// -fno-exceptions, -fno-rtti, -ffp-contract=off, zero STL, strictly O(N) worst-case per file.
#ifndef PRISM_NATIVE_KERNELS_GRAPH_IMPORTS_HPP
#define PRISM_NATIVE_KERNELS_GRAPH_IMPORTS_HPP

#include "ast_tape.h"
#include "common_ds.hpp"

namespace prism::graph {

using prism::ds::Buf;
using prism::ds::ByteSpan;
using prism::ds::SpanMap;

enum class ScanRc : uint8_t {
    kOk = 0,
    kFallback = 1,
    kNomem = 2,
    kOverflow = 3,
};

// Validate UTF-8 allowing NUL (0x00) since Python `re` accepts NUL bytes,
// while rejecting malformed UTF-8 and UTF-16 surrogates (0xD800..0xDFFF).
inline bool validate_utf8_allow_nul(ByteSpan s) noexcept {
    size_t i = 0;
    while (i + 8u <= s.len) {
        uint64_t w = 0;
        prism::rt::mem_copy(&w, s.ptr + i, 8u);
        if ((w & 0x8080808080808080ULL) == 0ULL) {
            i += 8u;
            continue;
        }
        break;
    }
    while (i < s.len) {
        uint8_t b0 = s.ptr[i];
        if (b0 < 0x80u) {
            ++i;
            while (i + 8u <= s.len) {
                uint64_t w = 0;
                prism::rt::mem_copy(&w, s.ptr + i, 8u);
                if ((w & 0x8080808080808080ULL) == 0ULL) {
                    i += 8u;
                    continue;
                }
                break;
            }
            continue;
        }
        if (b0 >= 0xC2u && b0 <= 0xDFu) {
            if (i + 1u >= s.len) return false;
            if ((s.ptr[i + 1u] & 0xC0u) != 0x80u) return false;
            i += 2u;
        } else if (b0 >= 0xE0u && b0 <= 0xEFu) {
            if (i + 2u >= s.len) return false;
            uint8_t b1 = s.ptr[i + 1u], b2 = s.ptr[i + 2u];
            if ((b1 & 0xC0u) != 0x80u || (b2 & 0xC0u) != 0x80u) return false;
            if (b0 == 0xE0u && b1 < 0xA0u) return false;
            if (b0 == 0xEDu && b1 >= 0xA0u) return false; // surrogate
            i += 3u;
        } else if (b0 >= 0xF0u && b0 <= 0xF4u) {
            if (i + 3u >= s.len) return false;
            uint8_t b1 = s.ptr[i + 1u], b2 = s.ptr[i + 2u], b3 = s.ptr[i + 3u];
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

// Fast decode & advance over one Python `\s` / `str.strip()` whitespace codepoint (exact 29-char set).
// Returns length in bytes (1..3) if `src[pos..n)` begins with py_space, else 0.
inline size_t py_space_len_at(const uint8_t* src, size_t n, size_t pos) noexcept {
    if (pos >= n) return 0u;
    uint8_t b0 = src[pos];
    if (b0 < 0x80u) {
        return (b0 == 0x20u || (b0 >= 0x09u && b0 <= 0x0Du) || (b0 >= 0x1Cu && b0 <= 0x1Fu)) ? 1u : 0u;
    }
    if (b0 == 0xC2u && pos + 1u < n) {
        uint8_t b1 = src[pos + 1u];
        return (b1 == 0x85u || b1 == 0xA0u) ? 2u : 0u;
    }
    if (pos + 2u < n) {
        uint8_t b1 = src[pos + 1u], b2 = src[pos + 2u];
        if (b0 == 0xE1u && b1 == 0x9Au && b2 == 0x80u) return 3u; // U+1680
        if (b0 == 0xE2u) {
            if (b1 == 0x80u && ((b2 >= 0x80u && b2 <= 0x8Au) || b2 == 0xA8u || b2 == 0xA9u || b2 == 0xAFu)) {
                return 3u;
            }
            if (b1 == 0x81u && b2 == 0x9Fu) return 3u; // U+205F
        }
        if (b0 == 0xE3u && b1 == 0x80u && b2 == 0x80u) return 3u; // U+3000
    }
    return 0u;
}

inline void skip_py_ws(const uint8_t* src, size_t n, size_t& pos) noexcept {
    while (pos < n) {
        uint8_t b = src[pos];
        if (b == ' ' || b == '\t' || b == '\n' || b == '\r') {
            ++pos;
            continue;
        }
        size_t wl = py_space_len_at(src, n, pos);
        if (wl == 0u) break;
        pos += wl;
    }
}

// Length in bytes (1..3) of a Python `\s` codepoint ENDING at `end` (in `src[floor..end)`), else 0.
inline size_t py_space_len_before(const uint8_t* src, size_t floor, size_t end) noexcept {
    if (end <= floor) return 0u;
    uint8_t last = src[end - 1u];
    if (last < 0x80u) {
        return (last == 0x20u || (last >= 0x09u && last <= 0x0Du) || (last >= 0x1Cu && last <= 0x1Fu)) ? 1u : 0u;
    }
    // Walk back to UTF-8 lead byte (valid UTF-8 guaranteed, max 3 bytes for py_space)
    if (end >= floor + 2u && src[end - 2u] == 0xC2u) {
        return (last == 0x85u || last == 0xA0u) ? 2u : 0u;
    }
    if (end >= floor + 3u) {
        uint8_t b0 = src[end - 3u], b1 = src[end - 2u], b2 = last;
        if (b0 == 0xE1u && b1 == 0x9Au && b2 == 0x80u) return 3u;
        if (b0 == 0xE2u) {
            if (b1 == 0x80u && ((b2 >= 0x80u && b2 <= 0x8Au) || b2 == 0xA8u || b2 == 0xA9u || b2 == 0xAFu)) {
                return 3u;
            }
            if (b1 == 0x81u && b2 == 0x9Fu) return 3u;
        }
        if (b0 == 0xE3u && b1 == 0x80u && b2 == 0x80u) return 3u;
    }
    return 0u;
}

inline size_t next_line_after(const uint8_t* src, size_t n, size_t pos) noexcept {
    while (pos < n && src[pos] != '\n') ++pos;
    return (pos < n) ? (pos + 1u) : n;
}

inline size_t start_of_line_at(const uint8_t* src, size_t pos) noexcept {
    while (pos > 0u && src[pos - 1u] != '\n') --pos;
    return pos;
}

inline ScanRc append_pool_item(
    Buf<PrismGraphImportItem>& items,
    Buf<uint8_t>& pool,
    uint32_t file_index,
    uint8_t kind,
    const uint8_t* p,
    size_t slen
) noexcept {
    if (pool.len > 0xFFFFFFFFu || slen > 0xFFFFFFFFu || slen > 0xFFFFFFFFu - pool.len) {
        return ScanRc::kOverflow;
    }
    uint32_t off = static_cast<uint32_t>(pool.len);
    if (slen > 0u) {
        size_t old = pool.len;
        if (!pool.reserve(old + slen)) return ScanRc::kNomem;
        prism::rt::mem_copy(pool.data + old, p, slen);
        pool.len = old + slen;
    }
    PrismGraphImportItem it{};
    it.file_index = file_index;
    it.kind = kind;
    it.str_off = off;
    it.str_len = static_cast<uint32_t>(slen);
    return items.push(it) ? ScanRc::kOk : ScanRc::kNomem;
}

inline bool append_span_item(
    Buf<PrismGraphImportItem>& items,
    uint32_t file_index,
    uint8_t kind,
    uint32_t start_off,
    uint32_t span_len
) noexcept {
    PrismGraphImportItem it{};
    it.file_index = file_index;
    it.kind = kind;
    it.str_off = start_off;
    it.str_len = span_len;
    return items.push(it);
}

// Detect PrismGraphLang from path suffix (case-insensitive ASCII).
inline uint32_t detect_graph_lang(ByteSpan path) noexcept {
    if (path.len == 0u || !path.ptr) return PRISM_GRAPH_LANG_GENERIC;
    size_t dot = path.len;
    for (size_t i = path.len; i > 0u; --i) {
        uint8_t c = path.ptr[i - 1u];
        if (c == '/' || c == '\\') break;
        if (c == '.') { dot = i - 1u; break; }
    }
    if (dot >= path.len || dot == 0u || path.ptr[dot - 1u] == '/' || path.ptr[dot - 1u] == '\\') {
        return PRISM_GRAPH_LANG_GENERIC;
    }
    size_t elen = path.len - dot;
    if (elen > 8u) return PRISM_GRAPH_LANG_GENERIC;
    uint8_t ext[8];
    for (size_t i = 0; i < elen; ++i) ext[i] = prism::ds::ascii_lower(path.ptr[dot + i]);
    auto eq = [&](const char* s, size_t n) noexcept -> bool {
        return elen == n && prism::rt::mem_cmp(ext, s, n) == 0;
    };
    if (eq(".js", 3u) || eq(".ts", 3u) || eq(".mjs", 4u) || eq(".cjs", 4u) || eq(".jsx", 4u) || eq(".tsx", 4u) ||
        eq(".mts", 4u) || eq(".cts", 4u)) {
        return PRISM_GRAPH_LANG_JS;
    }
    if (eq(".c", 2u) || eq(".h", 2u) || eq(".cc", 3u) || eq(".hh", 3u) || eq(".cpp", 4u) || eq(".cxx", 4u) ||
        eq(".hpp", 4u) || eq(".hxx", 4u) || eq(".inl", 4u)) {
        return PRISM_GRAPH_LANG_CPP;
    }
    if (eq(".rs", 3u)) return PRISM_GRAPH_LANG_RUST;
    if (eq(".swift", 6u)) return PRISM_GRAPH_LANG_SWIFT;
    if (eq(".go", 3u)) return PRISM_GRAPH_LANG_GO;
    return PRISM_GRAPH_LANG_GENERIC;
}

// ---------------- `_SYM_WORD_RX = \b[A-Za-z_][A-Za-z0-9_]{3,63}\b` ----------------

inline ScanRc scan_sym_words(
    const uint8_t* src,
    size_t n,
    uint32_t file_index,
    uint8_t out_kind,
    const SpanMap<uint8_t>* exclude_map,
    bool exclude_type_from,
    SpanMap<uint8_t>* record_map,
    bool emit_items,
    Buf<PrismGraphImportItem>& items,
    Buf<uint8_t>& pool
) noexcept {
    if (!prism::ds::is_all_ascii(src, n)) return ScanRc::kFallback;
    SpanMap<uint8_t> local_seen;
    SpanMap<uint8_t>& seen = record_map ? *record_map : local_seen;
    size_t i = 0u;
    while (i < n) {
        uint8_t c = src[i];
        if (prism::ds::is_ascii_alpha(c) || c == '_') {
            if (i > 0u && prism::ds::is_ascii_word(src[i - 1u])) {
                while (i < n && prism::ds::is_ascii_word(src[i])) ++i;
                continue;
            }
            size_t j = i + 1u;
            while (j < n && prism::ds::is_ascii_word(src[j])) ++j;
            size_t wlen = j - i;
            if (wlen >= 4u && wlen <= 64u) {
                bool skip = false;
                if (exclude_type_from && wlen == 4u &&
                    (prism::rt::mem_cmp(src + i, "type", 4u) == 0 ||
                     prism::rt::mem_cmp(src + i, "from", 4u) == 0)) {
                    skip = true;
                }
                if (!skip && exclude_map && exclude_map->find(src + i, wlen) != nullptr) {
                    skip = true;
                }
                if (!skip) {
                    bool inserted = false;
                    uint8_t* slot = seen.upsert(src + i, wlen, &inserted);
                    if (!slot) return ScanRc::kNomem;
                    if (inserted && emit_items) {
                        ScanRc arc = append_pool_item(items, pool, file_index, out_kind, src + i, wlen);
                        if (arc != ScanRc::kOk) return arc;
                    }
                }
            }
            i = j;
        } else if (prism::ds::is_ascii_digit(c)) {
            while (i < n && prism::ds::is_ascii_word(src[i])) ++i;
        } else {
            ++i;
        }
    }
    return ScanRc::kOk;
}

// ---------------- C / C++ (`_CPP_INCLUDE_RX`) ----------------

inline ScanRc scan_cpp_includes(
    const uint8_t* src,
    size_t n,
    uint32_t file_index,
    Buf<PrismGraphImportItem>& items,
    Buf<uint8_t>& pool
) noexcept {
    // Exact parity with `_CPP_INCLUDE_RX = r'^[ \t]*#[ \t]*include[ \t]*(?:"([^"\r\n]+)"|<([^>\r\n]+)>)'`
    // applied to `txt.replace("\r", "\n")` (re.MULTILINE).
    size_t line_start = 0u;
    while (line_start < n) {
        size_t p = line_start;
        while (p < n && (src[p] == ' ' || src[p] == '\t')) ++p;
        if (p < n && src[p] == '#') {
            ++p;
            while (p < n && (src[p] == ' ' || src[p] == '\t')) ++p;
            if (p + 7u <= n && prism::rt::mem_cmp(src + p, "include", 7u) == 0) {
                p += 7u;
                while (p < n && (src[p] == ' ' || src[p] == '\t')) ++p;
                if (p < n && (src[p] == '"' || src[p] == '<')) {
                    const uint8_t open = src[p++];
                    const uint8_t close = (open == '"') ? '"' : '>';
                    const size_t inc0 = p;
                    while (p < n && src[p] != close && src[p] != '\r' && src[p] != '\n') ++p;
                    if (p < n && src[p] == close && p > inc0) {
                        const uint8_t kind = (open == '"')
                            ? PRISM_GRAPH_TOK_CPP_INCLUDE
                            : PRISM_GRAPH_TOK_CPP_ANGLE_INCLUDE;
                        ScanRc arc = append_pool_item(items, pool, file_index, kind, src + inc0, p - inc0);
                        if (arc != ScanRc::kOk) return arc;
                        ++p;
                    }
                }
            }
        }
        while (p < n && src[p] != '\r' && src[p] != '\n') ++p;
        line_start = (p < n) ? (p + 1u) : n;
    }
    return ScanRc::kOk;
}

// ---------------- Rust (`_RUST_MOD_RX` + `_RUST_USE_RX`) ----------------

inline ScanRc scan_rust_imports(
    const uint8_t* src,
    size_t n,
    uint32_t file_index,
    Buf<PrismGraphImportItem>& items,
    Buf<uint8_t>& pool
) noexcept {
    // 1. _RUST_MOD_RX: r"^\s*(?:pub\s+)?mod\s+([A-Za-z_][A-Za-z0-9_]*)\s*;" (re.MULTILINE)
    size_t line_start = 0u;
    while (line_start < n) {
        size_t p = line_start;
        skip_py_ws(src, n, p);
        size_t p1 = p;
        if (p1 >= n) break;
        bool matched = false;
        if (p + 3u <= n && prism::rt::mem_cmp(src + p, "pub", 3u) == 0) {
            size_t q = p + 3u;
            size_t ws0 = q;
            skip_py_ws(src, n, q);
            if (q > ws0) p = q;
        }
        if (p + 3u <= n && prism::rt::mem_cmp(src + p, "mod", 3u) == 0) {
            p += 3u;
            size_t ws0 = p;
            skip_py_ws(src, n, p);
            if (p > ws0 && p < n && (prism::ds::is_ascii_alpha(src[p]) || src[p] == '_')) {
                size_t id0 = p++;
                while (p < n && prism::ds::is_ascii_word(src[p])) ++p;
                size_t id1 = p;
                skip_py_ws(src, n, p);
                if (p < n && src[p] == ';') {
                    ScanRc arc = append_pool_item(items, pool, file_index, PRISM_GRAPH_TOK_RUST_MOD, src + id0, id1 - id0);
                    if (arc != ScanRc::kOk) return arc;
                    line_start = next_line_after(src, n, p + 1u);
                    matched = true;
                }
            }
        }
        if (!matched) {
            line_start = next_line_after(src, n, p1);
        }
    }

    // 2. _RUST_USE_RX: r"\buse\s+(?:crate|super)::([A-Za-z0-9_:]+)"
    size_t i = 0u;
    while (i + 3u <= n) {
        if (src[i] != 'u') { ++i; continue; }
        if (src[i + 1u] != 's' || src[i + 2u] != 'e') { ++i; continue; }
        bool prev_non_ascii = false;
        if (i > 0u) {
            uint8_t prev = src[i - 1u];
            if (prev >= 0x80u) {
                prev_non_ascii = (py_space_len_before(src, 0u, i) == 0u);
            } else if (prism::ds::is_ascii_word(prev)) {
                i += 3u;
                continue;
            }
        }
        size_t p = i + 3u;
        size_t ws0 = p;
        skip_py_ws(src, n, p);
        if (p == ws0) { i += 3u; continue; }
        if (p + 7u <= n &&
            (prism::rt::mem_cmp(src + p, "crate::", 7u) == 0 ||
             prism::rt::mem_cmp(src + p, "super::", 7u) == 0)) {
            p += 7u;
            size_t g0 = p;
            while (p < n && (prism::ds::is_ascii_word(src[p]) || src[p] == ':')) ++p;
            if (p > g0) {
                if (prev_non_ascii) return ScanRc::kFallback;
                // top = m.group(1).split("::", 1)[0]
                size_t top_end = g0;
                while (top_end < p) {
                    if (src[top_end] == ':' && top_end + 1u < p && src[top_end + 1u] == ':') break;
                    ++top_end;
                }
                ScanRc arc = append_pool_item(items, pool, file_index, PRISM_GRAPH_TOK_RUST_USE_TOP, src + g0, top_end - g0);
                if (arc != ScanRc::kOk) return arc;
                i = p;
                continue;
            }
        }
        // Safe strictly-O(N) advance: no 'u' exists inside whitespace [ws0, p).
        i = p;
    }
    return ScanRc::kOk;
}

// ---------------- Swift (`_SWIFT_DECL_RX`, `_SWIFT_LINE_COMMENT_RX`, `_SWIFT_IDENT_RX`) ----------------

inline bool is_swift_stop_type(const uint8_t* p, size_t len) noexcept {
    if (len < 3u || len > 16u) return false;
    static constexpr const char* kStop[] = {
        "View", "App", "Scene", "Body", "Error", "Result", "State", "Binding",
        "Config", "Data", "Item", "Node", "Keys", "CodingKeys", "Coordinator",
        "Preview", "Previews", "Builder", "Factory", "Helper", "Utils", "Types",
        "Model", "Models", "Style", "Theme", "Color", "Font", "Text", "Image",
        "String", "Int", "Double", "Float", "Bool", "Array", "Dictionary", "Set",
        "Date", "URL", "UUID", "Task", "Actor", "MainActor", "Codable", "Hashable",
        "Equatable", "Identifiable", "Sendable", "ObservableObject",
    };
    for (const char* s : kStop) {
        size_t sl = prism::rt::c_strlen(s);
        if (sl == len && prism::rt::mem_cmp(p, s, len) == 0) return true;
    }
    return false;
}

inline bool match_kw_ws(const uint8_t* src, size_t n, size_t& pos, const char* kw, size_t klen) noexcept {
    if (pos + klen > n || prism::rt::mem_cmp(src + pos, kw, klen) != 0) return false;
    size_t q = pos + klen;
    size_t ws0 = q;
    skip_py_ws(src, n, q);
    if (q == ws0) return false;
    pos = q;
    return true;
}

inline ScanRc scan_swift_decls(
    const uint8_t* src,
    size_t n,
    uint32_t file_index,
    Buf<PrismGraphImportItem>& items,
    Buf<uint8_t>& pool
) noexcept {
    SpanMap<uint8_t> seen;
    size_t line_start = 0u;
    while (line_start < n) {
        size_t p = line_start;
        uint8_t c0 = src[p];
        // Quick column-0 reject: must start with '@', or first letter of vis/mod/decl keywords
        if (c0 != '@' && c0 != 'p' && c0 != 'f' && c0 != 'i' && c0 != 'o' &&
            c0 != 'n' && c0 != 'c' && c0 != 'r' && c0 != 's' && c0 != 'e' &&
            c0 != 'a' && c0 != 't') {
            line_start = next_line_after(src, n, line_start);
            continue;
        }
        bool ok = true;
        // 0+ attributes: @[A-Za-z_][A-Za-z0-9_]*(?:\([^)\n]*\))?\s+
        while (p < n && src[p] == '@') {
            ++p;
            if (p >= n || !(prism::ds::is_ascii_alpha(src[p]) || src[p] == '_')) { ok = false; break; }
            ++p;
            while (p < n && prism::ds::is_ascii_word(src[p])) ++p;
            if (p < n && src[p] == '(') {
                ++p;
                while (p < n && src[p] != ')' && src[p] != '\n') ++p;
                if (p >= n || src[p] != ')') { ok = false; break; }
                ++p;
            }
            size_t ws0 = p;
            skip_py_ws(src, n, p);
            if (p == ws0) { ok = false; break; }
        }
        bool is_priv = false;
        if (ok) {
            if (match_kw_ws(src, n, p, "public", 6u)) {
                is_priv = false;
            } else if (match_kw_ws(src, n, p, "private", 7u)) {
                is_priv = true;
            } else if (match_kw_ws(src, n, p, "fileprivate", 11u)) {
                is_priv = true;
            } else if (match_kw_ws(src, n, p, "internal", 8u)) {
                is_priv = false;
            } else if (match_kw_ws(src, n, p, "open", 4u)) {
                is_priv = false;
            }
            // 0+ modifiers
            while (p < n) {
                if (match_kw_ws(src, n, p, "final", 5u) ||
                    match_kw_ws(src, n, p, "indirect", 8u) ||
                    match_kw_ws(src, n, p, "nonisolated", 11u) ||
                    match_kw_ws(src, n, p, "convenience", 11u) ||
                    match_kw_ws(src, n, p, "required", 8u) ||
                    match_kw_ws(src, n, p, "override", 8u)) {
                    continue;
                }
                break;
            }
            // Required decl keyword
            bool has_decl =
                match_kw_ws(src, n, p, "struct", 6u) ||
                match_kw_ws(src, n, p, "class", 5u) ||
                match_kw_ws(src, n, p, "enum", 4u) ||
                match_kw_ws(src, n, p, "protocol", 8u) ||
                match_kw_ws(src, n, p, "actor", 5u) ||
                match_kw_ws(src, n, p, "typealias", 9u);
            if (!has_decl) {
                ok = false;
            } else if (p < n && prism::ds::is_ascii_upper(src[p])) {
                size_t id0 = p++;
                while (p < n && prism::ds::is_ascii_word(src[p])) ++p;
                size_t id_len = p - id0;
                if (id_len >= 3u && id_len <= 64u) {
                    if (p < n && src[p] >= 0x80u && py_space_len_at(src, n, p) == 0u) {
                        return ScanRc::kFallback;
                    }
                    if (!is_priv && !is_swift_stop_type(src + id0, id_len)) {
                        bool inserted = false;
                        uint8_t* slot = seen.upsert(src + id0, id_len, &inserted);
                        if (!slot) return ScanRc::kNomem;
                        if (inserted) {
                            ScanRc arc = append_pool_item(items, pool, file_index, PRISM_GRAPH_TOK_SWIFT_DECL, src + id0, id_len);
                            if (arc != ScanRc::kOk) return arc;
                        }
                    }
                    line_start = next_line_after(src, n, p);
                    continue;
                }
                ok = false;
            } else {
                ok = false;
            }
        }
        // Strictly O(N) fail recovery: advance to fail line if strictly beyond line_start, else next line
        size_t fail_sol = start_of_line_at(src, p < n ? p : n);
        if (fail_sol > line_start) {
            line_start = fail_sol;
        } else {
            line_start = next_line_after(src, n, line_start);
        }
    }
    return ScanRc::kOk;
}

inline ScanRc scan_swift_refs(
    const uint8_t* src,
    size_t n,
    uint32_t file_index,
    Buf<PrismGraphImportItem>& items,
    Buf<uint8_t>& pool
) noexcept {
    SpanMap<uint8_t> seen;
    size_t i = 0u;
    while (i < n) {
        uint8_t c = src[i];
        if (c == '/' && i + 1u < n && src[i + 1u] == '/') {
            i += 2u;
            while (i < n && src[i] != '\n') ++i;
            continue;
        }
        if (prism::ds::is_ascii_upper(c)) {
            bool prev_non_ascii = false;
            if (i > 0u) {
                uint8_t prev = src[i - 1u];
                if (prev >= 0x80u) {
                    prev_non_ascii = (py_space_len_before(src, 0u, i) == 0u);
                } else if (prism::ds::is_ascii_word(prev)) {
                    while (i < n && prism::ds::is_ascii_word(src[i])) ++i;
                    continue;
                }
            }
            size_t j = i + 1u;
            while (j < n && prism::ds::is_ascii_word(src[j])) ++j;
            size_t wlen = j - i;
            if (wlen >= 3u && wlen <= 64u) {
                if (prev_non_ascii) return ScanRc::kFallback;
                if (j < n && src[j] >= 0x80u && py_space_len_at(src, n, j) == 0u) {
                    return ScanRc::kFallback;
                }
                bool inserted = false;
                uint8_t* slot = seen.upsert(src + i, wlen, &inserted);
                if (!slot) return ScanRc::kNomem;
                if (inserted) {
                    ScanRc arc = append_pool_item(items, pool, file_index, PRISM_GRAPH_TOK_SWIFT_REF, src + i, wlen);
                    if (arc != ScanRc::kOk) return arc;
                }
            }
            i = j;
        } else if (prism::ds::is_ascii_word(c)) {
            while (i < n && prism::ds::is_ascii_word(src[i])) ++i;
        } else {
            ++i;
        }
    }
    return ScanRc::kOk;
}

// ---------------- JS / TS (`_JS_IMPORT_STMT_RX`, `_is_type_only_js_clause`, `_strip_js_type_only_imports`) ----------------

enum class JsClauseKind : uint8_t {
    kRuntime  = 0,
    kTypeOnly = 1,
    kFallback = 2
};

inline JsClauseKind is_type_only_js_clause(const uint8_t* p, size_t len, uint8_t uni_mode) noexcept {
    // Trim leading & trailing Python whitespace (matching `c = clause.strip()`)
    size_t s = 0u, e = len;
    while (s < e) {
        size_t wl = py_space_len_at(p, e, s);
        if (wl == 0u) break;
        s += wl;
    }
    while (e > s) {
        size_t wl = py_space_len_before(p, s, e);
        if (wl == 0u) break;
        e -= wl;
    }
    size_t clen = e - s;
    if (clen == 0u) return JsClauseKind::kRuntime;
    const uint8_t* c = p + s;

    // _JS_TYPE_PREFIX_RX: r"^type(?:\s|\{|\*)"
    if (clen >= 5u && prism::rt::mem_cmp(c, "type", 4u) == 0) {
        if (c[4u] == '{' || c[4u] == '*' || py_space_len_at(c, clen, 4u) > 0u) {
            return JsClauseKind::kTypeOnly;
        }
    }
    // { ... } with all non-empty comma specs matching r"^type\s+(?:[^\W\d]|\$)"
    if (clen >= 2u && c[0] == '{' && c[clen - 1u] == '}') {
        size_t is = 1u, ie = clen - 1u;
        while (is < ie) {
            size_t wl = py_space_len_at(c, ie, is);
            if (wl == 0u) break;
            is += wl;
        }
        while (ie > is) {
            size_t wl = py_space_len_before(c, is, ie);
            if (wl == 0u) break;
            ie -= wl;
        }
        if (is == ie) return JsClauseKind::kTypeOnly; // empty `{}` -> type-only
        size_t spec_cnt = 0u;
        size_t cur = is;
        while (cur <= ie) {
            size_t seg_end = cur;
            while (seg_end < ie && c[seg_end] != ',') ++seg_end;
            size_t a = cur, b = seg_end;
            while (a < b) {
                size_t wl = py_space_len_at(c, b, a);
                if (wl == 0u) break;
                a += wl;
            }
            while (b > a) {
                size_t wl = py_space_len_before(c, a, b);
                if (wl == 0u) break;
                b -= wl;
            }
            if (a < b) {
                ++spec_cnt;
                size_t slen = b - a;
                if (slen < 6u || prism::rt::mem_cmp(c + a, "type", 4u) != 0) return JsClauseKind::kRuntime;
                size_t q = a + 4u;
                size_t ws0 = q;
                skip_py_ws(c, b, q);
                if (q == ws0 || q >= b) return JsClauseKind::kRuntime;
                uint8_t ch = c[q];
                if (ch < 0x80u) {
                    if (!(prism::ds::is_ascii_alpha(ch) || ch == '_' || ch == '$')) return JsClauseKind::kRuntime;
                } else {
                    size_t probe = q;
                    uint32_t cp = prism::ds::utf8_next(c, b, probe);
                    bool is_non_digit_word = prism::ds::is_py_word_cp(cp) && !prism::ds::is_py_decimal_cp(cp);
                    // Matches poly_skeleton.hpp UniCheck: Py3.10..Py3.14 (< Unicode 17.0) may lack
                    // codepoints >= U+0870; Py3.16+ (> Unicode 17.0) may add any non-ASCII codepoint.
                    if (uni_mode == 2u || (uni_mode == 1u && cp >= 0x0870u && is_non_digit_word)) {
                        return JsClauseKind::kFallback;
                    }
                    if (!is_non_digit_word) return JsClauseKind::kRuntime;
                }
            }
            if (seg_end >= ie) break;
            cur = seg_end + 1u;
        }
        return spec_cnt > 0u ? JsClauseKind::kTypeOnly : JsClauseKind::kRuntime;
    }
    return JsClauseKind::kRuntime;
}

struct ByteRange {
    size_t start;
    size_t end;
};

// Match `['"](?P<spec>\.[^'"]*|[@~]/[^'"]+)['"]` starting at opening quote `qpos`.
inline bool match_js_spec(
    const uint8_t* src,
    size_t n,
    size_t qpos,
    size_t* out_sp0,
    size_t* out_sp1
) noexcept {
    if (qpos >= n || (src[qpos] != '\'' && src[qpos] != '"')) return false;
    size_t sp0 = qpos + 1u;
    if (sp0 >= n) return false;
    size_t sp1 = sp0;
    size_t min_end = sp0;
    if (src[sp0] == '.') {
        sp1 = sp0 + 1u;
        min_end = sp0 + 1u; // '.' followed by 0+ non-quote chars (allows bare ".")
    } else if ((src[sp0] == '@' || src[sp0] == '~') && sp0 + 1u < n && src[sp0 + 1u] == '/') {
        sp1 = sp0 + 2u;
        min_end = sp0 + 3u; // '@/' or '~/' followed by 1+ non-quote chars
    } else {
        return false;
    }
    while (sp1 < n && src[sp1] != '\'' && src[sp1] != '"') ++sp1;
    if (sp1 >= n || sp1 < min_end) return false;
    *out_sp0 = sp0;
    *out_sp1 = sp1;
    return true;
}

inline ScanRc scan_js_imports(
    const uint8_t* src,
    size_t n,
    uint32_t file_index,
    uint32_t flags,
    Buf<PrismGraphImportItem>& items,
    Buf<uint8_t>& pool
) noexcept {
    const bool want_split = (flags & PRISM_GRAPH_F_JS_SPLIT) != 0u;
    const bool want_syms = (flags & PRISM_GRAPH_F_SYM_WORDS) != 0u;
    uint8_t uni_mode = 0u;
    if (flags & PRISM_GRAPH_F_FUTURE_UNICODE) {
        uni_mode = 2u;
    } else if (flags & PRISM_GRAPH_F_LEGACY_UNICODE) {
        uni_mode = 1u;
    }
    if (want_split && n > 0xFFFFFFFFu) return ScanRc::kFallback;

    SpanMap<uint8_t> type_syms;
    Buf<ByteRange> type_spans;

    // Strictly O(N) cached stop-character scanner for Branch 1:
    // `(?P<clause>[^\s'";=](?:[^'";=]*?[^\s'";=])?)\s+from\s+['"](?P<spec>\.[^'"]*|[@~]/[^'"]+)['"]`.
    size_t cached_lim = 0u;
    bool cached_lim_inited = false;
    bool cached_lim_valid = false;
    size_t cached_trim_clause_end = 0u;
    size_t cached_spec_start = 0u;
    size_t cached_spec_end = 0u;
    size_t cached_match_end = 0u;

    auto ensure_lim = [&](size_t min_start) noexcept {
        if (cached_lim_inited && min_start <= cached_lim) return;
        size_t lim = min_start;
        while (lim < n) {
            uint8_t ch = src[lim];
            if (ch == '\'' || ch == '"' || ch == ';' || ch == '=') break;
            ++lim;
        }
        cached_lim = lim;
        cached_lim_inited = true;
        cached_lim_valid = false;
        size_t sp0 = 0u, sp1 = 0u;
        if (match_js_spec(src, n, lim, &sp0, &sp1)) {
            // Verify `\s+from\s+` immediately before `lim`
            size_t af = lim;
            while (af > 0u) {
                size_t wl = py_space_len_before(src, 0u, af);
                if (wl == 0u) break;
                af -= wl;
            }
            if (af < lim && af >= 5u && prism::rt::mem_cmp(src + af - 4u, "from", 4u) == 0) {
                size_t bf = af - 4u;
                size_t wl1 = py_space_len_before(src, 0u, bf);
                if (wl1 > 0u) {
                    size_t tc_end = bf - wl1;
                    while (tc_end > 0u) {
                        size_t wl = py_space_len_before(src, 0u, tc_end);
                        if (wl == 0u) break;
                        tc_end -= wl;
                    }
                    cached_lim_valid = true;
                    cached_trim_clause_end = tc_end;
                    cached_spec_start = sp0;
                    cached_spec_end = sp1;
                    cached_match_end = sp1 + 1u;
                }
            }
        }
    };

    size_t pos = 0u;
    while (pos < n) {
        uint8_t c = src[pos];
        if (pos == 0u || c == ';' || c == '\n') {
            size_t m_start = pos;
            size_t p = (c == ';' || c == '\n') ? (pos + 1u) : pos;
            while (p < n && (src[p] == ' ' || src[p] == '\t')) ++p;
            bool is_import = (p + 6u <= n && prism::rt::mem_cmp(src + p, "import", 6u) == 0);
            bool is_export = (!is_import && p + 6u <= n && prism::rt::mem_cmp(src + p, "export", 6u) == 0);
            if (is_import || is_export) {
                size_t after_kw = p + 6u;
                size_t first_ws_len = py_space_len_at(src, n, after_kw);
                if (first_ws_len > 0u) {
                    size_t ws1_end = after_kw + first_ws_len;
                    skip_py_ws(src, n, ws1_end);
                    // Branch 1: (import|export)\s+(clause)\s+from\s+['"](spec)['"]
                    ensure_lim(ws1_end);
                    if (cached_lim_valid && ws1_end < cached_trim_clause_end) {
                        const uint8_t* cl_ptr = src + ws1_end;
                        size_t cl_len = cached_trim_clause_end - ws1_end;
                        JsClauseKind ck = is_type_only_js_clause(cl_ptr, cl_len, uni_mode);
                        if (ck == JsClauseKind::kFallback) return ScanRc::kFallback;
                        if (ck == JsClauseKind::kTypeOnly) {
                            if (want_split) {
                                ScanRc arc = append_pool_item(items, pool, file_index, PRISM_GRAPH_TOK_JS_TYPE_SPEC,
                                                              src + cached_spec_start, cached_spec_end - cached_spec_start);
                                if (arc != ScanRc::kOk) return arc;
                                if (!append_span_item(items, file_index, PRISM_GRAPH_TOK_JS_TYPE_SPAN,
                                                      static_cast<uint32_t>(m_start),
                                                      static_cast<uint32_t>(cached_match_end - m_start))) {
                                    return ScanRc::kNomem;
                                }
                            }
                            if (want_split || want_syms) {
                                // Scan _SYM_WORD_RX on exact clause slice (excluding "type", "from")
                                ScanRc src_rc = scan_sym_words(
                                    cl_ptr, cl_len, file_index, PRISM_GRAPH_TOK_JS_TYPE_SYM,
                                    nullptr, true, &type_syms, want_split, items, pool
                                );
                                if (src_rc != ScanRc::kOk) return src_rc;
                            }
                            if (want_syms) {
                                if (!type_spans.push(ByteRange{m_start, cached_match_end})) return ScanRc::kNomem;
                            }
                        } else {
                            ScanRc arc = append_pool_item(items, pool, file_index, PRISM_GRAPH_TOK_JS_RUNTIME_SPEC,
                                                          src + cached_spec_start, cached_spec_end - cached_spec_start);
                            if (arc != ScanRc::kOk) return arc;
                        }
                        pos = cached_match_end;
                        continue;
                    }
                    // Branch 2: import\s+['"](spec)['"]
                    size_t sp0 = 0u, sp1 = 0u;
                    if (is_import && match_js_spec(src, n, ws1_end, &sp0, &sp1)) {
                        ScanRc arc = append_pool_item(items, pool, file_index, PRISM_GRAPH_TOK_JS_RUNTIME_SPEC,
                                                      src + sp0, sp1 - sp0);
                        if (arc != ScanRc::kOk) return arc;
                        pos = sp1 + 1u;
                        continue;
                    }
                }
            }
        }
        // Branch 3: require\s*\(\s*['"](spec)['"]
        if (c == 'r' && pos + 7u <= n && prism::rt::mem_cmp(src + pos, "require", 7u) == 0) {
            size_t p = pos + 7u;
            skip_py_ws(src, n, p);
            if (p < n && src[p] == '(') {
                ++p;
                skip_py_ws(src, n, p);
                size_t sp0 = 0u, sp1 = 0u;
                if (match_js_spec(src, n, p, &sp0, &sp1)) {
                    ScanRc arc = append_pool_item(items, pool, file_index, PRISM_GRAPH_TOK_JS_RUNTIME_SPEC,
                                                  src + sp0, sp1 - sp0);
                    if (arc != ScanRc::kOk) return arc;
                    pos = sp1 + 1u;
                    continue;
                }
            }
        }
        ++pos;
        // Fast skip bytes that cannot trigger Branch 1/2/3
        while (pos < n) {
            uint8_t b = src[pos];
            if (b == '\n' || b == ';' || b == 'r') break;
            ++pos;
        }
    }

    if (want_syms) {
        if (type_spans.len == 0u) {
            return scan_sym_words(src, n, file_index, PRISM_GRAPH_TOK_SYM_WORD,
                                  &type_syms, false, nullptr, true, items, pool);
        }
        // Materialize exact stripped buffer (matching _strip_js_type_only_imports) so stitched boundaries match 100%.
        Buf<uint8_t> stripped;
        size_t out_sz = n;
        for (size_t k = 0; k < type_spans.len; ++k) {
            out_sz -= (type_spans.data[k].end - type_spans.data[k].start);
        }
        if (out_sz > 0u) {
            if (!stripped.reserve(out_sz)) return ScanRc::kNomem;
            size_t cur = 0u;
            for (size_t k = 0; k < type_spans.len; ++k) {
                size_t s0 = type_spans.data[k].start;
                if (s0 > cur) {
                    size_t chunk = s0 - cur;
                    prism::rt::mem_copy(stripped.data + stripped.len, src + cur, chunk);
                    stripped.len += chunk;
                }
                cur = type_spans.data[k].end;
            }
            if (n > cur) {
                size_t chunk = n - cur;
                prism::rt::mem_copy(stripped.data + stripped.len, src + cur, chunk);
                stripped.len += chunk;
            }
        }
        return scan_sym_words(stripped.data, stripped.len, file_index, PRISM_GRAPH_TOK_SYM_WORD,
                              &type_syms, false, nullptr, true, items, pool);
    }
    return ScanRc::kOk;
}

// ---------------- Go (`import "pkg"` and grouped `import ( ... )`) ----------------

// Exact non-ASCII Unicode Nl+No ranges inside Python `\w` (82 ranges, 0 mismatches over 0..0x10FFFF):
// subtracting these from `is_py_word_cp` gives exact Go identifier continuation (`Lu|Ll|Lt|Lm|Lo|Nd`),
// and further subtracting `is_py_decimal_cp` (`Nd`) gives exact Go `unicode_letter` (`Lu|Ll|Lt|Lm|Lo`).
inline bool is_go_non_ident_word_cp(uint32_t cp) noexcept {
    static constexpr prism::unicode_data::CpRange kNlNo[] = {
        {0xB2u, 0xB3u}, {0xB9u, 0xB9u}, {0xBCu, 0xBEu}, {0x9F4u, 0x9F9u},
        {0xB72u, 0xB77u}, {0xBF0u, 0xBF2u}, {0xC78u, 0xC7Eu}, {0xD58u, 0xD5Eu},
        {0xD70u, 0xD78u}, {0xF2Au, 0xF33u}, {0x1369u, 0x137Cu}, {0x16EEu, 0x16F0u},
        {0x17F0u, 0x17F9u}, {0x19DAu, 0x19DAu}, {0x2070u, 0x2070u}, {0x2074u, 0x2079u},
        {0x2080u, 0x2089u}, {0x2150u, 0x2182u}, {0x2185u, 0x2189u}, {0x2460u, 0x249Bu},
        {0x24EAu, 0x24FFu}, {0x2776u, 0x2793u}, {0x2CFDu, 0x2CFDu}, {0x3007u, 0x3007u},
        {0x3021u, 0x3029u}, {0x3038u, 0x303Au}, {0x3192u, 0x3195u}, {0x3220u, 0x3229u},
        {0x3248u, 0x324Fu}, {0x3251u, 0x325Fu}, {0x3280u, 0x3289u}, {0x32B1u, 0x32BFu},
        {0xA6E6u, 0xA6EFu}, {0xA830u, 0xA835u}, {0x10107u, 0x10133u}, {0x10140u, 0x10178u},
        {0x1018Au, 0x1018Bu}, {0x102E1u, 0x102FBu}, {0x10320u, 0x10323u}, {0x10341u, 0x10341u},
        {0x1034Au, 0x1034Au}, {0x103D1u, 0x103D5u}, {0x10858u, 0x1085Fu}, {0x10879u, 0x1087Fu},
        {0x108A7u, 0x108AFu}, {0x108FBu, 0x108FFu}, {0x10916u, 0x1091Bu}, {0x109BCu, 0x109BDu},
        {0x109C0u, 0x109CFu}, {0x109D2u, 0x109FFu}, {0x10A40u, 0x10A48u}, {0x10A7Du, 0x10A7Eu},
        {0x10A9Du, 0x10A9Fu}, {0x10AEBu, 0x10AEFu}, {0x10B58u, 0x10B5Fu}, {0x10B78u, 0x10B7Fu},
        {0x10BA9u, 0x10BAFu}, {0x10CFAu, 0x10CFFu}, {0x10E60u, 0x10E7Eu}, {0x10F1Du, 0x10F26u},
        {0x10F51u, 0x10F54u}, {0x10FC5u, 0x10FCBu}, {0x11052u, 0x11065u}, {0x111E1u, 0x111F4u},
        {0x1173Au, 0x1173Bu}, {0x118EAu, 0x118F2u}, {0x11C5Au, 0x11C6Cu}, {0x11FC0u, 0x11FD4u},
        {0x12400u, 0x1246Eu}, {0x16B5Bu, 0x16B61u}, {0x16E80u, 0x16E96u}, {0x16FF4u, 0x16FF6u},
        {0x1D2C0u, 0x1D2D3u}, {0x1D2E0u, 0x1D2F3u}, {0x1D360u, 0x1D378u}, {0x1E8C7u, 0x1E8CFu},
        {0x1EC71u, 0x1ECABu}, {0x1ECADu, 0x1ECAFu}, {0x1ECB1u, 0x1ECB4u}, {0x1ED01u, 0x1ED2Du},
        {0x1ED2Fu, 0x1ED3Du}, {0x1F100u, 0x1F10Cu},
    };
    constexpr size_t kN = sizeof(kNlNo) / sizeof(kNlNo[0]);
    return prism::unicode_data::cp_in_ranges(kNlNo, kN, cp);
}

inline bool is_go_ident_start_cp(uint32_t cp) noexcept {
    if (cp < 0x80u) return cp == '_' || prism::ds::is_ascii_alpha(static_cast<uint8_t>(cp));
    return prism::ds::is_py_word_cp(cp) && !is_go_non_ident_word_cp(cp) && !prism::ds::is_py_decimal_cp(cp);
}

inline bool is_go_ident_cont_cp(uint32_t cp) noexcept {
    if (cp < 0x80u) return prism::ds::is_ascii_word(static_cast<uint8_t>(cp));
    return prism::ds::is_py_word_cp(cp) && !is_go_non_ident_word_cp(cp);
}

inline void skip_go_ws_and_comments(const uint8_t* src, size_t n, size_t& pos) noexcept {
    while (pos < n) {
        uint8_t c = src[pos];
        if (c == ' ' || c == '\t' || c == '\r' || c == '\n') {
            ++pos;
            continue;
        }
        if (c == '/' && pos + 1u < n && src[pos + 1u] == '/') {
            pos += 2u;
            while (pos < n && src[pos] != '\n') ++pos;
            continue;
        }
        if (c == '/' && pos + 1u < n && src[pos + 1u] == '*') {
            pos += 2u;
            while (pos + 1u < n && !(src[pos] == '*' && src[pos + 1u] == '/')) ++pos;
            if (pos + 1u < n) pos += 2u;
            else pos = n;
            continue;
        }
        break;
    }
}

inline bool read_go_import_spec(
    const uint8_t* src,
    size_t n,
    size_t& pos,
    uint32_t file_index,
    Buf<PrismGraphImportItem>& items,
    Buf<uint8_t>& pool,
    ScanRc* err_rc
) noexcept {
    skip_go_ws_and_comments(src, n, pos);
    if (pos >= n) return false;
    // Optional alias: `.`, `_`, or ASCII/Unicode Go identifier (e.g. `import π "fmt"`)
    if (src[pos] == '.') {
        ++pos;
        skip_go_ws_and_comments(src, n, pos);
    } else if (prism::ds::is_ascii_alpha(src[pos]) || src[pos] == '_' || src[pos] >= 0x80u) {
        size_t probe = pos;
        uint32_t cp0 = prism::ds::utf8_next(src, n, probe);
        if (is_go_ident_start_cp(cp0)) {
            pos = probe;
            while (pos < n) {
                if (src[pos] < 0x80u) {
                    if (!prism::ds::is_ascii_word(src[pos])) break;
                    ++pos;
                } else {
                    size_t nxt = pos;
                    uint32_t cp = prism::ds::utf8_next(src, n, nxt);
                    if (!is_go_ident_cont_cp(cp)) break;
                    pos = nxt;
                }
            }
            skip_go_ws_and_comments(src, n, pos);
        }
    }
    if (pos >= n) return false;
    uint8_t q = src[pos];
    if (q != '"' && q != '`') return false;
    ++pos;
    size_t s0 = pos;
    if (q == '"') {
        while (pos < n && src[pos] != '"' && src[pos] != '\n') {
            if (src[pos] == '\\' && pos + 1u < n && src[pos + 1u] != '\n') pos += 2u;
            else ++pos;
        }
        if (pos >= n || src[pos] != '"') return false;
    } else {
        while (pos < n && src[pos] != '`') ++pos;
        if (pos >= n) return false;
    }
    size_t s1 = pos;
    ++pos;
    if (s1 > s0) {
        ScanRc arc = append_pool_item(items, pool, file_index, PRISM_GRAPH_TOK_GO_IMPORT, src + s0, s1 - s0);
        if (arc != ScanRc::kOk) {
            *err_rc = arc;
            return false;
        }
    }
    return true;
}

inline ScanRc scan_go_imports(
    const uint8_t* src,
    size_t n,
    uint32_t file_index,
    Buf<PrismGraphImportItem>& items,
    Buf<uint8_t>& pool
) noexcept {
    size_t pos = 0u;
    while (pos < n) {
        skip_go_ws_and_comments(src, n, pos);
        if (pos >= n) break;
        uint8_t c = src[pos];
        if (c == '"' || c == '\'' || c == '`') {
            // Skip string/rune literal outside import declarations
            ++pos;
            if (c == '`') {
                while (pos < n && src[pos] != '`') ++pos;
                if (pos < n) ++pos;
            } else {
                while (pos < n && src[pos] != c && src[pos] != '\n') {
                    if (src[pos] == '\\' && pos + 1u < n && src[pos + 1u] != '\n') pos += 2u;
                    else ++pos;
                }
                if (pos < n && src[pos] == c) ++pos;
            }
            continue;
        }
        if (prism::ds::is_ascii_digit(c)) {
            while (pos < n && prism::ds::is_ascii_word(src[pos])) ++pos;
            continue;
        }
        if (prism::ds::is_ascii_alpha(c) || c == '_' || c >= 0x80u) {
            size_t id0 = pos;
            if (c < 0x80u) {
                ++pos;
            } else {
                size_t probe = pos;
                uint32_t cp0 = prism::ds::utf8_next(src, n, probe);
                if (!is_go_ident_start_cp(cp0)) {
                    pos = (probe > pos) ? probe : (pos + 1u);
                    continue;
                }
                pos = probe;
            }
            while (pos < n) {
                if (src[pos] < 0x80u) {
                    if (!prism::ds::is_ascii_word(src[pos])) break;
                    ++pos;
                } else {
                    size_t nxt = pos;
                    uint32_t cp = prism::ds::utf8_next(src, n, nxt);
                    if (!is_go_ident_cont_cp(cp)) break;
                    pos = nxt;
                }
            }
            size_t id_len = pos - id0;
            if (id_len == 6u && prism::rt::mem_cmp(src + id0, "import", 6u) == 0) {
                skip_go_ws_and_comments(src, n, pos);
                ScanRc err_rc = ScanRc::kOk;
                if (pos < n && src[pos] == '(') {
                    ++pos;
                    while (pos < n) {
                        skip_go_ws_and_comments(src, n, pos);
                        if (pos >= n) break;
                        if (src[pos] == ')') { ++pos; break; }
                        if (src[pos] == ';') { ++pos; continue; }
                        if (!read_go_import_spec(src, n, pos, file_index, items, pool, &err_rc)) {
                            if (err_rc != ScanRc::kOk) return err_rc;
                            // Skip invalid spec (comment/string-aware) to next line, ';', or unquoted ')'
                            while (pos < n) {
                                uint8_t ec = src[pos];
                                if (ec == '\n' || ec == ';' || ec == ')') break;
                                if (ec == '/' && pos + 1u < n && src[pos + 1u] == '/') {
                                    pos += 2u;
                                    while (pos < n && src[pos] != '\n') ++pos;
                                    break;
                                }
                                if (ec == '/' && pos + 1u < n && src[pos + 1u] == '*') {
                                    pos += 2u;
                                    while (pos + 1u < n && !(src[pos] == '*' && src[pos + 1u] == '/')) ++pos;
                                    if (pos + 1u < n) pos += 2u;
                                    else pos = n;
                                    continue;
                                }
                                if (ec == '`') {
                                    ++pos;
                                    while (pos < n && src[pos] != '`') ++pos;
                                    if (pos < n) ++pos;
                                    continue;
                                }
                                if (ec == '"' || ec == '\'') {
                                    ++pos;
                                    while (pos < n && src[pos] != ec && src[pos] != '\n') {
                                        if (src[pos] == '\\' && pos + 1u < n && src[pos + 1u] != '\n') pos += 2u;
                                        else ++pos;
                                    }
                                    if (pos < n && src[pos] == ec) ++pos;
                                    continue;
                                }
                                ++pos;
                            }
                        }
                    }
                } else {
                    read_go_import_spec(src, n, pos, file_index, items, pool, &err_rc);
                    if (err_rc != ScanRc::kOk) return err_rc;
                }
                continue;
            }
            // Stop early at top-level Go declarations (Go requires all imports before func/type/var/const)
            if ((id0 == 0u || src[id0 - 1u] == '\n') &&
                ((id_len == 4u && (prism::rt::mem_cmp(src + id0, "func", 4u) == 0 ||
                                   prism::rt::mem_cmp(src + id0, "type", 4u) == 0)) ||
                 (id_len == 3u && prism::rt::mem_cmp(src + id0, "var", 3u) == 0) ||
                 (id_len == 5u && prism::rt::mem_cmp(src + id0, "const", 5u) == 0))) {
                break;
            }
            continue;
        }
        ++pos;
    }
    return ScanRc::kOk;
}

// ---------------- Batch entrypoint ----------------

inline PrismStatus extract_graph_imports_batch(
    const PrismGraphFileIn* files,
    size_t file_count,
    PrismGraphImportBatchOut* out,
    uint8_t* out_file_status
) noexcept {
    if (!out || out->struct_size < sizeof(PrismGraphImportBatchOut)) {
        return out ? PRISM_ERR_ABI_MISMATCH : PRISM_ERR_INVALID_ARG;
    }
    out->items = nullptr;
    out->count = 0u;
    out->str_buf = nullptr;
    out->str_len = 0u;
    if (file_count == 0u) return PRISM_OK;
    if (!files || !out_file_status) return PRISM_ERR_INVALID_ARG;
    if (file_count > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
    for (size_t i = 0; i < file_count; ++i) {
        if (files[i].struct_size < sizeof(PrismGraphFileIn)) return PRISM_ERR_ABI_MISMATCH;
        if (files[i].lang_id >= PRISM_GRAPH_LANG_COUNT) return PRISM_ERR_INVALID_ARG;
        if (files[i].path.len > 0u && !files[i].path.ptr) return PRISM_ERR_INVALID_ARG;
        if (files[i].src.len > 0u && !files[i].src.ptr) return PRISM_ERR_INVALID_ARG;
    }

    prism::rt::mem_set(out_file_status, 0, file_count);
    Buf<PrismGraphImportItem> items;
    Buf<uint8_t> pool;

    for (size_t i = 0; i < file_count; ++i) {
        const PrismGraphFileIn& f = files[i];
        if (f.src.len == 0u) continue;
        ByteSpan src{f.src.ptr, f.src.len};
        if (!validate_utf8_allow_nul(src)) {
            out_file_status[i] = 1u;
            continue;
        }
        uint32_t lang = f.lang_id;
        if (lang == PRISM_GRAPH_LANG_AUTO) {
            lang = detect_graph_lang(ByteSpan{f.path.ptr, f.path.len});
        }
        const size_t saved_items = items.len;
        const size_t saved_pool = pool.len;
        const uint32_t fidx = static_cast<uint32_t>(i);
        ScanRc rc = ScanRc::kOk;

        switch (lang) {
            case PRISM_GRAPH_LANG_JS:
                rc = scan_js_imports(src.ptr, src.len, fidx, f.flags, items, pool);
                break;
            case PRISM_GRAPH_LANG_CPP:
                rc = scan_cpp_includes(src.ptr, src.len, fidx, items, pool);
                if (rc == ScanRc::kOk && (f.flags & PRISM_GRAPH_F_SYM_WORDS)) {
                    rc = scan_sym_words(src.ptr, src.len, fidx, PRISM_GRAPH_TOK_SYM_WORD,
                                        nullptr, false, nullptr, true, items, pool);
                }
                break;
            case PRISM_GRAPH_LANG_RUST:
                rc = scan_rust_imports(src.ptr, src.len, fidx, items, pool);
                if (rc == ScanRc::kOk && (f.flags & PRISM_GRAPH_F_SYM_WORDS)) {
                    rc = scan_sym_words(src.ptr, src.len, fidx, PRISM_GRAPH_TOK_SYM_WORD,
                                        nullptr, false, nullptr, true, items, pool);
                }
                break;
            case PRISM_GRAPH_LANG_SWIFT:
                if (f.flags & PRISM_GRAPH_F_SWIFT_DECLS) {
                    rc = scan_swift_decls(src.ptr, src.len, fidx, items, pool);
                }
                if (rc == ScanRc::kOk && (f.flags & PRISM_GRAPH_F_SWIFT_REFS)) {
                    rc = scan_swift_refs(src.ptr, src.len, fidx, items, pool);
                }
                if (rc == ScanRc::kOk && (f.flags & PRISM_GRAPH_F_SYM_WORDS)) {
                    rc = scan_sym_words(src.ptr, src.len, fidx, PRISM_GRAPH_TOK_SYM_WORD,
                                        nullptr, false, nullptr, true, items, pool);
                }
                break;
            case PRISM_GRAPH_LANG_GO:
                rc = scan_go_imports(src.ptr, src.len, fidx, items, pool);
                if (rc == ScanRc::kOk && (f.flags & PRISM_GRAPH_F_SYM_WORDS)) {
                    rc = scan_sym_words(src.ptr, src.len, fidx, PRISM_GRAPH_TOK_SYM_WORD,
                                        nullptr, false, nullptr, true, items, pool);
                }
                break;
            default:
                if (f.flags & PRISM_GRAPH_F_SYM_WORDS) {
                    rc = scan_sym_words(src.ptr, src.len, fidx, PRISM_GRAPH_TOK_SYM_WORD,
                                        nullptr, false, nullptr, true, items, pool);
                }
                break;
        }

        if (rc == ScanRc::kNomem) return PRISM_ERR_NOMEM;
        if (rc == ScanRc::kOverflow) return PRISM_ERR_OVERFLOW;
        if (rc == ScanRc::kFallback) {
            items.len = saved_items;
            pool.len = saved_pool;
            out_file_status[i] = 1u;
        }
    }

    if (items.len > 0u) {
        out->items = items.data;
        out->count = items.len;
        items.data = nullptr;
        items.len = 0u;
        items.cap = 0u;
    }
    if (pool.len > 0u) {
        out->str_buf = pool.data;
        out->str_len = pool.len;
        pool.data = nullptr;
        pool.len = 0u;
        pool.cap = 0u;
    }
    return PRISM_OK;
}

} // namespace prism::graph

#endif // PRISM_NATIVE_KERNELS_GRAPH_IMPORTS_HPP
