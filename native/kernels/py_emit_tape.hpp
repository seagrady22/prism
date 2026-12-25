// Stage 4: Emit Flat SoA PrismAstTape directly from C++20 PyAstArena (no Python ast.parse / build_ast_tape).
// Includes exact cleandoc (DOC_FIRST), CPython-exact ast.unparse() subset for skeleton metadata,
// canonical injective dump() for duplicate-elif checks, and recursive eval-mode forward-ref annotations.
// Fails closed with PRISM_ERR_UNSUPPORTED whenever exact CPython parity cannot be guaranteed.
#ifndef PRISM_NATIVE_KERNELS_PY_EMIT_TAPE_HPP
#define PRISM_NATIVE_KERNELS_PY_EMIT_TAPE_HPP

#include "ast_tape_helpers.hpp"
#include "py_parser.hpp"

namespace prism::py {

using prism::ast_ir::str_append_bytes;
using prism::ast_ir::str_append_char;
using prism::ast_ir::str_append_cstr;
using prism::ast_ir::str_append_span;
using prism::ast_ir::str_append_u32_dec;

// Parse flags for prism_parse_py_to_tape / raw batch APIs
enum PrismParseFlags : uint32_t {
    PRISM_PARSE_F_DEFECTS            = 1u << 0,
    PRISM_PARSE_F_SKELETON           = 1u << 1,
    PRISM_PARSE_F_DISQ_DATA_FILTER   = 1u << 2,
    PRISM_PARSE_F_DISQ_HAND_TAR      = 1u << 3,
    PRISM_PARSE_F_DISQ_RUAMEL_SAFE   = 1u << 4,
    PRISM_PARSE_F_DISQ_NOQA_S506     = 1u << 5,
    PRISM_PARSE_F_HAS_EXPLICIT_BAND  = 1u << 6,
    PRISM_PARSE_F_NOT_IN_CORPUS      = 1u << 7,
    PRISM_PARSE_F_PY310_UNPARSE      = 1u << 9,
    PRISM_PARSE_F_MAX_PY310          = 1u << 10,
    PRISM_PARSE_F_MAX_PY311          = 1u << 11,
    PRISM_PARSE_F_MAX_PY312          = 1u << 12,
};

struct OwnedPrismTape {
    PrismAstTape tape{};
    Buf<uint8_t> kinds;
    Buf<uint16_t> node_flags;
    Buf<uint32_t> lineno;
    Buf<uint32_t> end_lineno;
    Buf<uint32_t> name_str;
    Buf<uint32_t> aux_str;
    Buf<uint32_t> extra_u32;
    Buf<uint32_t> first_child;
    Buf<uint32_t> child_count;
    Buf<uint32_t> edge_nodes;
    Buf<uint8_t> edge_roles;
    Buf<uint32_t> str_offsets;
    Buf<uint8_t> str_bytes;
    Buf<PrismAstMetaEntry> meta;
    Buf<uint8_t> path_buf;
    Buf<uint8_t> src_buf;
    Buf<uint8_t> code_no_comments;
    Buf<uint32_t> noqa_s506_lines;

    void finalize_views(uint32_t flags, uint32_t root, uint32_t exp_band) noexcept {
        tape = PrismAstTape{};
        tape.struct_size = sizeof(PrismAstTape);
        tape.flags = flags;
        tape.root_node = root;
        tape.explicit_band_id = exp_band;
        tape.node_count = kinds.len;
        tape.kinds = kinds.data;
        tape.node_flags = node_flags.data;
        tape.lineno = lineno.data;
        tape.end_lineno = end_lineno.data;
        tape.name_str = name_str.data;
        tape.aux_str = aux_str.data;
        tape.extra_u32 = extra_u32.data;
        tape.first_child = first_child.data;
        tape.child_count = child_count.data;
        tape.edge_count = edge_nodes.len;
        tape.edge_nodes = edge_nodes.data;
        tape.edge_roles = edge_roles.data;
        tape.str_count = str_offsets.len > 0 ? (str_offsets.len - 1u) : 0u;
        tape.str_offsets = str_offsets.data;
        tape.str_bytes = str_bytes.data;
        tape.str_bytes_len = str_bytes.len;
        tape.meta_count = meta.len;
        tape.meta = meta.data;
        tape.path = PrismBytes{path_buf.data, path_buf.len};
        tape.src = PrismBytes{src_buf.data, src_buf.len};
        tape.code_no_comments = PrismBytes{code_no_comments.data, code_no_comments.len};
        tape.noqa_s506_lines = noqa_s506_lines.data;
        tape.noqa_s506_count = noqa_s506_lines.len;
    }
};

// ---------------- Exact string/bytes repr for ast.unparse() ----------------

inline bool append_py_str_repr_exact(Buf<uint8_t>& out, ByteSpan s) noexcept {
    bool has_sq = false, has_dq = false;
    for (size_t i = 0; i < s.len; ++i) {
        if (s.ptr[i] == '\'') has_sq = true;
        else if (s.ptr[i] == '"') has_dq = true;
    }
    char q = (has_sq && !has_dq) ? '"' : '\'';
    if (!out.push(static_cast<uint8_t>(q))) return false;
    static const char kHex[] = "0123456789abcdef";
    size_t pos = 0;
    while (pos < s.len) {
        uint8_t b0 = s.ptr[pos];
        if (b0 < 0x80u) {
            ++pos;
            if (b0 == '\\') { if (!str_append_cstr(out, "\\\\")) return false; }
            else if (b0 == '\n') { if (!str_append_cstr(out, "\\n")) return false; }
            else if (b0 == '\r') { if (!str_append_cstr(out, "\\r")) return false; }
            else if (b0 == '\t') { if (!str_append_cstr(out, "\\t")) return false; }
            else if (b0 == static_cast<uint8_t>(q)) { if (!out.push('\\') || !out.push(b0)) return false; }
            else if (b0 < 0x20u || b0 == 0x7Fu) {
                char esc[4] = {'\\', 'x', kHex[(b0 >> 4) & 0xFu], kHex[b0 & 0xFu]};
                if (!str_append_bytes(out, reinterpret_cast<const uint8_t*>(esc), 4)) return false;
            } else {
                if (!out.push(b0)) return false;
            }
        } else {
            size_t st = pos;
            uint32_t cp = prism::ds::utf8_next(s.ptr, s.len, pos);
            if (prism::ast_ir::is_py_nonprintable_cp(cp)) {
                if (cp <= 0xFFu) {
                    char esc[4] = {'\\', 'x', kHex[(cp >> 4) & 0xFu], kHex[cp & 0xFu]};
                    if (!str_append_bytes(out, reinterpret_cast<const uint8_t*>(esc), 4)) return false;
                } else if (cp <= 0xFFFFu) {
                    char esc[6] = {'\\', 'u', kHex[(cp >> 12) & 0xFu], kHex[(cp >> 8) & 0xFu], kHex[(cp >> 4) & 0xFu], kHex[cp & 0xFu]};
                    if (!str_append_bytes(out, reinterpret_cast<const uint8_t*>(esc), 6)) return false;
                } else {
                    char esc[10] = {
                        '\\', 'U', kHex[(cp >> 28) & 0xFu], kHex[(cp >> 24) & 0xFu],
                        kHex[(cp >> 20) & 0xFu], kHex[(cp >> 16) & 0xFu],
                        kHex[(cp >> 12) & 0xFu], kHex[(cp >> 8) & 0xFu],
                        kHex[(cp >> 4) & 0xFu], kHex[cp & 0xFu]
                    };
                    if (!str_append_bytes(out, reinterpret_cast<const uint8_t*>(esc), 10)) return false;
                }
            } else {
                if (!str_append_bytes(out, s.ptr + st, pos - st)) return false;
            }
        }
    }
    return out.push(static_cast<uint8_t>(q));
}

inline bool append_py_bytes_repr_exact(Buf<uint8_t>& out, ByteSpan s) noexcept {
    bool has_sq = false, has_dq = false;
    for (size_t i = 0; i < s.len; ++i) {
        if (s.ptr[i] == '\'') has_sq = true;
        else if (s.ptr[i] == '"') has_dq = true;
    }
    char q = (has_sq && !has_dq) ? '"' : '\'';
    if (!out.push('b') || !out.push(static_cast<uint8_t>(q))) return false;
    static const char kHex[] = "0123456789abcdef";
    for (size_t i = 0; i < s.len; ++i) {
        uint8_t b = s.ptr[i];
        if (b == '\\') { if (!str_append_cstr(out, "\\\\")) return false; }
        else if (b == '\n') { if (!str_append_cstr(out, "\\n")) return false; }
        else if (b == '\r') { if (!str_append_cstr(out, "\\r")) return false; }
        else if (b == '\t') { if (!str_append_cstr(out, "\\t")) return false; }
        else if (b == static_cast<uint8_t>(q)) { if (!out.push('\\') || !out.push(b)) return false; }
        else if (b < 0x20u || b >= 0x7Fu) {
            char esc[4] = {'\\', 'x', kHex[(b >> 4) & 0xFu], kHex[b & 0xFu]};
            if (!str_append_bytes(out, reinterpret_cast<const uint8_t*>(esc), 4)) return false;
        } else {
            if (!out.push(b)) return false;
        }
    }
    return out.push(static_cast<uint8_t>(q));
}

inline bool append_u64_dec(Buf<uint8_t>& out, uint64_t v) noexcept {
    char tmp[24];
    size_t n = 0;
    if (v == 0) return out.push('0');
    while (v > 0 && n < sizeof(tmp)) {
        tmp[n++] = static_cast<char>('0' + (v % 10u));
        v /= 10u;
    }
    for (size_t i = n; i > 0; --i) {
        if (!out.push(static_cast<uint8_t>(tmp[i - 1u]))) return false;
    }
    return true;
}

struct ParsedDecConst {
    bool seen_nz = false;
    char sig[16]{};
    size_t sig_len = 0;
    int64_t norm_exp = 0; // base-10 exponent of sig[0] (i.e. sig[0].sig[1..] * 10^norm_exp)
};

inline PrismStatus parse_py_decimal_const(ByteSpan raw, bool is_imag, ParsedDecConst* out) noexcept {
    *out = ParsedDecConst{};
    if (raw.len == 0) return PRISM_ERR_UNSUPPORTED;
    size_t n = raw.len;
    if (is_imag) {
        if (raw.ptr[n - 1u] != 'j' && raw.ptr[n - 1u] != 'J') return PRISM_ERR_UNSUPPORTED;
        --n;
    }
    if (n == 0) return PRISM_ERR_UNSUPPORTED;
    // Stack buffer holds up to 15 significant digits (strictly injective into normal IEEE-754 binary64 for |exp| <= 300).
    size_t pending_zeros = 0;
    bool seen_dot = false;
    int64_t frac_digits = 0;
    int64_t exp_after_nz = 0;
    size_t i = 0;
    while (i < n) {
        uint8_t c = raw.ptr[i];
        if (c == '_') { ++i; continue; }
        if (c == '.') {
            if (seen_dot) return PRISM_ERR_UNSUPPORTED;
            seen_dot = true;
            ++i;
            continue;
        }
        if (c == 'e' || c == 'E') { ++i; break; }
        if (c < '0' || c > '9') return PRISM_ERR_UNSUPPORTED;
        if (seen_dot) {
            if (++frac_digits > 10000) return PRISM_ERR_UNSUPPORTED;
        }
        if (c == '0') {
            if (out->seen_nz) {
                ++pending_zeros;
                if (++exp_after_nz > 10000) return PRISM_ERR_UNSUPPORTED;
            }
        } else {
            if (out->seen_nz) {
                if (out->sig_len + pending_zeros >= 15u) return PRISM_ERR_UNSUPPORTED;
                for (size_t z = 0; z < pending_zeros; ++z) out->sig[out->sig_len++] = '0';
                pending_zeros = 0;
                if (++exp_after_nz > 10000) return PRISM_ERR_UNSUPPORTED;
            } else {
                out->seen_nz = true;
            }
            if (out->sig_len >= 15u) return PRISM_ERR_UNSUPPORTED;
            out->sig[out->sig_len++] = static_cast<char>(c);
        }
        ++i;
    }
    int64_t e_val = 0;
    if (i < n) {
        bool neg = false;
        if (raw.ptr[i] == '-') { neg = true; ++i; }
        else if (raw.ptr[i] == '+') { ++i; }
        bool any_e = false;
        while (i < n) {
            uint8_t c = raw.ptr[i++];
            if (c == '_') continue;
            if (c < '0' || c > '9') return PRISM_ERR_UNSUPPORTED;
            any_e = true;
            e_val = e_val * 10 + (c - '0');
            if (e_val > 10000) return PRISM_ERR_UNSUPPORTED;
        }
        if (!any_e) return PRISM_ERR_UNSUPPORTED;
        if (neg) e_val = -e_val;
    }
    if (out->seen_nz) {
        out->norm_exp = e_val - frac_digits + exp_after_nz;
        if (out->norm_exp < -300 || out->norm_exp > 300) return PRISM_ERR_UNSUPPORTED;
    }
    return PRISM_OK;
}

inline PrismStatus canonicalize_py_decimal_const(ByteSpan raw, bool is_imag, Buf<uint8_t>& out) noexcept {
    ParsedDecConst p{};
    PrismStatus st = parse_py_decimal_const(raw, is_imag, &p);
    if (st != PRISM_OK) return st;
    if (!p.seen_nz) return out.push('0') ? PRISM_OK : PRISM_ERR_NOMEM;
    if (!str_append_bytes(out, reinterpret_cast<const uint8_t*>(p.sig), p.sig_len)) return PRISM_ERR_NOMEM;
    if (!out.push('e')) return PRISM_ERR_NOMEM;
    if (p.norm_exp < 0) {
        if (!out.push('-')) return PRISM_ERR_NOMEM;
        return append_u64_dec(out, static_cast<uint64_t>(-p.norm_exp)) ? PRISM_OK : PRISM_ERR_NOMEM;
    }
    return append_u64_dec(out, static_cast<uint64_t>(p.norm_exp)) ? PRISM_OK : PRISM_ERR_NOMEM;
}

// Exact CPython `repr(float)` / `ast.unparse()` formatting for normal IEEE-754 decimal literals
// with <= 15 significant digits and |norm_exp| <= 300 (zero libm, zero rounding-mode dependence).
// Fails closed with PRISM_ERR_UNSUPPORTED outside that guaranteed-injective domain.
inline PrismStatus format_py_float_const(ByteSpan raw, Buf<uint8_t>& out) noexcept {
    ParsedDecConst p{};
    PrismStatus st = parse_py_decimal_const(raw, false, &p);
    if (st != PRISM_OK) return st;
    if (!p.seen_nz) return str_append_cstr(out, "0.0") ? PRISM_OK : PRISM_ERR_NOMEM;
    int64_t e = p.norm_exp;
    if (e < -4 || e >= 16) {
        if (!out.push(static_cast<uint8_t>(p.sig[0]))) return PRISM_ERR_NOMEM;
        if (p.sig_len > 1u) {
            if (!out.push('.') ||
                !str_append_bytes(out, reinterpret_cast<const uint8_t*>(p.sig + 1u), p.sig_len - 1u)) {
                return PRISM_ERR_NOMEM;
            }
        }
        if (!out.push('e') || !out.push(e < 0 ? '-' : '+')) return PRISM_ERR_NOMEM;
        uint64_t ae = static_cast<uint64_t>(e < 0 ? -e : e);
        if (ae < 10u && !out.push('0')) return PRISM_ERR_NOMEM;
        return append_u64_dec(out, ae) ? PRISM_OK : PRISM_ERR_NOMEM;
    }
    if (e >= static_cast<int64_t>(p.sig_len) - 1) {
        if (!str_append_bytes(out, reinterpret_cast<const uint8_t*>(p.sig), p.sig_len)) return PRISM_ERR_NOMEM;
        int64_t trailing = e - (static_cast<int64_t>(p.sig_len) - 1);
        for (int64_t k = 0; k < trailing; ++k) {
            if (!out.push('0')) return PRISM_ERR_NOMEM;
        }
        return str_append_cstr(out, ".0") ? PRISM_OK : PRISM_ERR_NOMEM;
    }
    if (e >= 0) {
        size_t int_digs = static_cast<size_t>(e) + 1u;
        if (!str_append_bytes(out, reinterpret_cast<const uint8_t*>(p.sig), int_digs) ||
            !out.push('.') ||
            !str_append_bytes(out, reinterpret_cast<const uint8_t*>(p.sig + int_digs), p.sig_len - int_digs)) {
            return PRISM_ERR_NOMEM;
        }
        return PRISM_OK;
    }
    if (!str_append_cstr(out, "0.")) return PRISM_ERR_NOMEM;
    int64_t lead_zeros = -e - 1;
    for (int64_t k = 0; k < lead_zeros; ++k) {
        if (!out.push('0')) return PRISM_ERR_NOMEM;
    }
    return str_append_bytes(out, reinterpret_cast<const uint8_t*>(p.sig), p.sig_len) ? PRISM_OK : PRISM_ERR_NOMEM;
}

// Parse Python integer literal bytes into uint64_t (returns false if > uint64_t).
inline bool parse_py_int_u64(ByteSpan raw, uint64_t* out_v) noexcept {
    uint64_t val = 0;
    uint32_t base = 10u;
    size_t i = 0;
    if (raw.len >= 2 && raw.ptr[0] == '0') {
        uint8_t p1 = prism::ds::ascii_lower(raw.ptr[1]);
        if (p1 == 'x') { base = 16u; i = 2u; }
        else if (p1 == 'o') { base = 8u; i = 2u; }
        else if (p1 == 'b') { base = 2u; i = 2u; }
    }
    bool any = false;
    for (; i < raw.len; ++i) {
        if (raw.ptr[i] == '_') continue;
        int d = hex_val(raw.ptr[i]);
        if (d < 0 || static_cast<uint32_t>(d) >= base) return false;
        if (val > (0xFFFFFFFFFFFFFFFFULL - static_cast<uint64_t>(d)) / base) return false;
        val = val * base + static_cast<uint64_t>(d);
        any = true;
    }
    if (!any) return false;
    *out_v = val;
    return true;
}

// ---------------- Exact inspect.cleandoc() first stripped line ----------------

inline bool is_py_ws_cp(uint32_t cp) noexcept {
    if (cp == ' ' || cp == '\t' || cp == '\n' || cp == '\r' || cp == '\f' || cp == '\v' ||
        (cp >= 0x1Cu && cp <= 0x1Fu)) return true;
    if (cp < 0x80u) return false;
    return cp == 0x85u || cp == 0xA0u || cp == 0x1680u || (cp >= 0x2000u && cp <= 0x200Au) ||
           cp == 0x2028u || cp == 0x2029u || cp == 0x202Fu || cp == 0x205Fu || cp == 0x3000u;
}

inline PrismStatus extract_doc_first_line(ByteSpan doc, bool is_module_doc, Buf<uint8_t>& out) noexcept {
    // Expand tabs & split on Python linebreaks matching inspect.cleandoc(doc)
    // Reject rare Unicode linebreaks (\x1c-\x1e, \x85) to guarantee exact parity.
    struct DocLn { size_t start; size_t end; };
    Buf<uint8_t> expanded;
    Buf<DocLn> lines;
    size_t col = 0;
    size_t ln_start = 0;
    size_t i = 0;
    while (i < doc.len) {
        uint8_t b = doc.ptr[i];
        if (b == '\r' || b == '\n' || b == '\f' || b == '\v') {
            if (!lines.push(DocLn{ln_start, expanded.len})) return PRISM_ERR_NOMEM;
            if (b == '\r' && i + 1u < doc.len && doc.ptr[i + 1u] == '\n') i += 2u;
            else ++i;
            ln_start = expanded.len;
            col = 0;
        } else if (b == '\t') {
            size_t sp = 8u - (col % 8u);
            for (size_t k = 0; k < sp; ++k) if (!expanded.push(' ')) return PRISM_ERR_NOMEM;
            col += sp;
            ++i;
        } else if (b == 0x1Cu || b == 0x1Du || b == 0x1Eu) {
            return PRISM_ERR_UNSUPPORTED;
        } else if (b < 0x80u) {
            if (!expanded.push(b)) return PRISM_ERR_NOMEM;
            ++col;
            ++i;
        } else {
            size_t st = i;
            uint32_t cp = prism::ds::utf8_next(doc.ptr, doc.len, i);
            if (cp == 0x85u || cp == 0x2028u || cp == 0x2029u) {
                if (!lines.push(DocLn{ln_start, expanded.len})) return PRISM_ERR_NOMEM;
                ln_start = expanded.len;
                col = 0;
            } else {
                for (size_t k = st; k < i; ++k) if (!expanded.push(doc.ptr[k])) return PRISM_ERR_NOMEM;
                ++col;
            }
        }
    }
    if (!lines.push(DocLn{ln_start, expanded.len})) return PRISM_ERR_NOMEM;

    auto trim_span = [&](DocLn dl) noexcept -> ByteSpan {
        const uint8_t* p = expanded.data + dl.start;
        size_t n = dl.end - dl.start;
        size_t a = 0;
        while (a < n) {
            size_t nx = a;
            uint32_t cp = prism::ds::utf8_next(p, n, nx);
            if (!is_py_ws_cp(cp)) break;
            a = nx;
        }
        size_t e = n;
        while (e > a) {
            size_t st = e - 1u;
            while (st > a && (p[st] & 0xC0u) == 0x80u) --st;
            size_t tmp = st;
            uint32_t cp = prism::ds::utf8_next(p, e, tmp);
            if (!is_py_ws_cp(cp)) break;
            e = st;
        }
        return ByteSpan{p + a, e - a};
    };

    // Strip leading blank lines from line 0; find first non-blank line!
    for (size_t li = 0; li < lines.len; ++li) {
        ByteSpan tr = trim_span(lines.data[li]);
        if (tr.len > 0) {
            return str_append_span(out, tr) ? PRISM_OK : PRISM_ERR_NOMEM;
        }
    }
    if (is_module_doc) {
        return str_append_cstr(out, "\"\"\"") ? PRISM_OK : PRISM_ERR_NOMEM;
    }
    return PRISM_OK;
}

// ---------------- Emitter ----------------

struct StrInternMap {
    struct Entry { uint64_t hash; uint32_t sid; uint32_t gen; };
    Entry* table = nullptr;
    size_t cap = 0;
    size_t count = 0;
    uint32_t cur_gen = 0;

    StrInternMap() noexcept = default;
    StrInternMap(const StrInternMap&) = delete;
    StrInternMap& operator=(const StrInternMap&) = delete;
    ~StrInternMap() noexcept { if (table) prism::rt::free_bytes(table); }

    bool reset_gen(size_t init_cap = 256u) noexcept {
        count = 0;
        if (cap == 0) {
            size_t ncap = 64u;
            while (ncap < init_cap) {
                if (ncap > (static_cast<size_t>(-1) / 2u)) return false;
                ncap <<= 1u;
            }
            if (ncap > static_cast<size_t>(-1) / sizeof(Entry)) return false;
            table = static_cast<Entry*>(prism::rt::alloc_bytes(ncap * sizeof(Entry)));
            if (!table) return false;
            prism::rt::mem_set(table, 0, ncap * sizeof(Entry));
            cap = ncap;
            cur_gen = 1u;
            return true;
        }
        ++cur_gen;
        if (cur_gen == 0u) {
            prism::rt::mem_set(table, 0, cap * sizeof(Entry));
            cur_gen = 1u;
        }
        return true;
    }

    bool grow(size_t ncap) noexcept {
        if (ncap == 0 || (ncap & (ncap - 1u)) != 0u || ncap > static_cast<size_t>(-1) / sizeof(Entry)) return false;
        Entry* nt = static_cast<Entry*>(prism::rt::alloc_bytes(ncap * sizeof(Entry)));
        if (!nt) return false;
        prism::rt::mem_set(nt, 0, ncap * sizeof(Entry));
        size_t mask = ncap - 1u;
        for (size_t i = 0; i < cap; ++i) {
            if (table[i].gen != cur_gen) continue;
            size_t slot = static_cast<size_t>(table[i].hash) & mask;
            while (nt[slot].gen == cur_gen) slot = (slot + 1u) & mask;
            nt[slot] = table[i];
        }
        if (table) prism::rt::free_bytes(table);
        table = nt;
        cap = ncap;
        return true;
    }

    PrismStatus intern(ByteSpan s, OwnedPrismTape& out, uint32_t* out_id) noexcept {
        if (cap == 0 || cur_gen == 0u) {
            if (!reset_gen(256u)) return PRISM_ERR_NOMEM;
        } else if ((count + 1u) * 10u >= cap * 7u) {
            size_t ncap = cap * 2u;
            if (ncap <= cap || !grow(ncap)) return PRISM_ERR_NOMEM;
        }
        uint64_t h = prism::ds::fnv1a_bytes(s.ptr, s.len);
        size_t mask = cap - 1u;
        size_t slot = static_cast<size_t>(h) & mask;
        while (table[slot].gen == cur_gen) {
            if (table[slot].hash == h) {
                uint32_t sid = table[slot].sid;
                uint32_t a = out.str_offsets.data[sid];
                uint32_t b = out.str_offsets.data[sid + 1u];
                if (static_cast<size_t>(b - a) == s.len &&
                    (s.len == 0 || prism::rt::mem_cmp(out.str_bytes.data + a, s.ptr, s.len) == 0)) {
                    *out_id = sid;
                    return PRISM_OK;
                }
            }
            slot = (slot + 1u) & mask;
        }
        if (out.str_offsets.len == 0) {
            if (!out.str_offsets.push(0u)) return PRISM_ERR_NOMEM;
        }
        size_t id = out.str_offsets.len - 1u;
        if (id >= 0xFFFFFFFEu || out.str_bytes.len > 0xFFFFFFFFu || s.len > 0xFFFFFFFFu ||
            out.str_bytes.len + s.len > 0xFFFFFFFFu) {
            return PRISM_ERR_OVERFLOW;
        }
        if (s.len > 0) {
            size_t old = out.str_bytes.len;
            if (!out.str_bytes.reserve(old + s.len)) return PRISM_ERR_NOMEM;
            prism::rt::mem_copy(out.str_bytes.data + old, s.ptr, s.len);
            out.str_bytes.len = old + s.len;
        }
        if (!out.str_offsets.push(static_cast<uint32_t>(out.str_bytes.len))) return PRISM_ERR_NOMEM;
        table[slot] = Entry{h, static_cast<uint32_t>(id), cur_gen};
        ++count;
        *out_id = static_cast<uint32_t>(id);
        return PRISM_OK;
    }
};

struct TapeEmitScratch {
    StrInternMap str_map;
    Buf<uint8_t> elif_marks;
    Buf<PyEdge> edge_stack;
    Buf<uint8_t> tmp_unp;
    Buf<uint8_t> tmp_doc;
    Buf<uint8_t> tmp_dt;
    Buf<uint8_t> tmp_db;
};

struct TapeEmitter {
    OwnedPrismTape& out;
    TapeEmitScratch& sc;
    bool inc_defects = false;
    bool inc_skeleton = false;
    bool py310_unparse = false;
    int max_py_minor = 15;
    size_t node_cap_ready = 0u;

    struct EdgeFrame {
        Buf<PyEdge>& s;
        size_t base;
        explicit EdgeFrame(Buf<PyEdge>& st) noexcept : s(st), base(st.len) {}
        ~EdgeFrame() noexcept { s.len = base; }
    };

    TapeEmitter(OwnedPrismTape& o, TapeEmitScratch& scratch, bool d, bool s, bool p310 = false, int py_minor = 15) noexcept
        : out(o), sc(scratch), inc_defects(d), inc_skeleton(s), py310_unparse(p310), max_py_minor(py_minor) {}

    bool ensure_node_cap(size_t need) noexcept {
        if (need <= node_cap_ready) return true;
        if (!out.kinds.reserve(need) || !out.node_flags.reserve(need) ||
            !out.lineno.reserve(need) || !out.end_lineno.reserve(need) ||
            !out.name_str.reserve(need) || !out.aux_str.reserve(need) ||
            !out.extra_u32.reserve(need) || !out.first_child.reserve(need) ||
            !out.child_count.reserve(need)) {
            return false;
        }
        size_t m = out.kinds.cap;
        if (out.node_flags.cap < m) m = out.node_flags.cap;
        if (out.lineno.cap < m) m = out.lineno.cap;
        if (out.end_lineno.cap < m) m = out.end_lineno.cap;
        if (out.name_str.cap < m) m = out.name_str.cap;
        if (out.aux_str.cap < m) m = out.aux_str.cap;
        if (out.extra_u32.cap < m) m = out.extra_u32.cap;
        if (out.first_child.cap < m) m = out.first_child.cap;
        if (out.child_count.cap < m) m = out.child_count.cap;
        node_cap_ready = m;
        return true;
    }

    PrismStatus intern(ByteSpan s, uint32_t* out_id) noexcept {
        return sc.str_map.intern(s, out, out_id);
    }

    PrismStatus add_meta(uint32_t nid, uint8_t mkind, ByteSpan txt) noexcept {
        if (txt.len == 0) return PRISM_OK;
        uint32_t sid = 0u;
        PrismStatus st = intern(txt, &sid);
        if (st != PRISM_OK) return st;
        PrismAstMetaEntry e{};
        e.node_id = nid;
        e.meta_kind = mkind;
        e.str_id = sid;
        return out.meta.push(e) ? PRISM_OK : PRISM_ERR_NOMEM;
    }

    PrismStatus alloc_node(uint8_t kind, uint16_t flags, uint32_t ln, uint32_t eln,
                           uint32_t nstr, uint32_t astr, uint32_t ext, uint32_t* out_id) noexcept {
        const size_t id = out.kinds.len;
        if (id >= 0xFFFFFFFEu) return PRISM_ERR_OVERFLOW;
        if (id >= node_cap_ready && !ensure_node_cap(id + 1u)) {
            return PRISM_ERR_NOMEM;
        }
        out.kinds.data[id] = kind;
        out.node_flags.data[id] = flags;
        out.lineno.data[id] = ln;
        out.end_lineno.data[id] = eln;
        out.name_str.data[id] = nstr;
        out.aux_str.data[id] = astr;
        out.extra_u32.data[id] = ext;
        out.first_child.data[id] = 0u;
        out.child_count.data[id] = 0u;
        const size_t nlen = id + 1u;
        out.kinds.len = nlen;
        out.node_flags.len = nlen;
        out.lineno.len = nlen;
        out.end_lineno.len = nlen;
        out.name_str.len = nlen;
        out.aux_str.len = nlen;
        out.extra_u32.len = nlen;
        out.first_child.len = nlen;
        out.child_count.len = nlen;
        *out_id = static_cast<uint32_t>(id);
        return PRISM_OK;
    }

    PrismStatus commit_children_arr(uint32_t nid, const PyEdge* arr, size_t cnt) noexcept {
        if (out.edge_nodes.len > 0xFFFFFFFFu || cnt > 0xFFFFFFFFu ||
            out.edge_nodes.len + cnt > 0xFFFFFFFFu) {
            return PRISM_ERR_OVERFLOW;
        }
        uint32_t fc = static_cast<uint32_t>(out.edge_nodes.len);
        out.first_child.data[nid] = fc;
        out.child_count.data[nid] = static_cast<uint32_t>(cnt);
        if (cnt > 0) {
            size_t old = out.edge_nodes.len;
            if (!out.edge_nodes.reserve(old + cnt) || !out.edge_roles.reserve(old + cnt)) {
                return PRISM_ERR_NOMEM;
            }
            for (size_t i = 0; i < cnt; ++i) {
                out.edge_nodes.data[old + i] = arr[i].child;
                out.edge_roles.data[old + i] = arr[i].role;
            }
            out.edge_nodes.len = old + cnt;
            out.edge_roles.len = old + cnt;
        }
        return PRISM_OK;
    }

    static uint32_t first_role_child(const PyAstArena& A, uint32_t nid, uint8_t role) noexcept {
        const PyNode& n = A.nodes.data[nid];
        for (uint32_t i = 0; i < n.edge_count; ++i) {
            if (A.edges.data[n.first_edge + i].role == role) return A.edges.data[n.first_edge + i].child;
        }
        return PRISM_NONE_U32;
    }

    static uint32_t count_role_children(const PyAstArena& A, uint32_t nid, uint8_t role) noexcept {
        const PyNode& n = A.nodes.data[nid];
        uint32_t c = 0;
        for (uint32_t i = 0; i < n.edge_count; ++i) {
            if (A.edges.data[n.first_edge + i].role == role) ++c;
        }
        return c;
    }

    // Precedence levels matching CPython Lib/ast.py `_Precedence`
    static int binop_prec(uint32_t op) noexcept {
        switch (op) {
            case PY_BOP_BITOR: return 7;
            case PY_BOP_BITXOR: return 8;
            case PY_BOP_BITAND: return 9;
            case PY_BOP_LSHIFT: case PY_BOP_RSHIFT: return 10;
            case PY_BOP_ADD: case PY_BOP_SUB: return 11;
            case PY_BOP_MULT: case PY_BOP_MATMULT: case PY_BOP_DIV: case PY_BOP_MOD: case PY_BOP_FLOORDIV: return 12;
            case PY_BOP_POW: return 14;
            default: return 0;
        }
    }

    static const char* binop_str(uint32_t op) noexcept {
        switch (op) {
            case PY_BOP_ADD: return " + ";
            case PY_BOP_SUB: return " - ";
            case PY_BOP_MULT: return " * ";
            case PY_BOP_MATMULT: return " @ ";
            case PY_BOP_DIV: return " / ";
            case PY_BOP_MOD: return " % ";
            case PY_BOP_POW: return " ** ";
            case PY_BOP_LSHIFT: return " << ";
            case PY_BOP_RSHIFT: return " >> ";
            case PY_BOP_BITOR: return " | ";
            case PY_BOP_BITXOR: return " ^ ";
            case PY_BOP_BITAND: return " & ";
            case PY_BOP_FLOORDIV: return " // ";
            default: return "";
        }
    }

    static const char* cmpop_str(uint32_t op) noexcept {
        switch (op) {
            case PRISM_CMPOP_EQ: return " == ";
            case PRISM_CMPOP_NOTEQ: return " != ";
            case PRISM_CMPOP_LT: return " < ";
            case PRISM_CMPOP_LTE: return " <= ";
            case PRISM_CMPOP_GT: return " > ";
            case PRISM_CMPOP_GTE: return " >= ";
            case PRISM_CMPOP_IS: return " is ";
            case PRISM_CMPOP_ISNOT: return " is not ";
            case PRISM_CMPOP_IN: return " in ";
            case PRISM_CMPOP_NOTIN: return " not in ";
            default: return "";
        }
    }

    // Exact CPython `ast.unparse()` for expressions, arguments, keywords (fails closed on float/complex/bigint/rare nodes).
    PrismStatus unparse_node(const PyAstArena& A, uint32_t nid, int parent_prec, Buf<uint8_t>& buf, int d = 0) noexcept {
        if (d > 100) return PRISM_ERR_UNSUPPORTED;
        const PyNode& n = A.nodes.data[nid];
        auto maybe_lp = [&](int my_prec) noexcept -> bool {
            return parent_prec > my_prec ? buf.push('(') : true;
        };
        auto maybe_rp = [&](int my_prec) noexcept -> bool {
            return parent_prec > my_prec ? buf.push(')') : true;
        };
        switch (n.kind) {
            case PRISM_AST_NAME:
                return str_append_span(buf, A.str(n.s1_off, n.s1_len)) ? PRISM_OK : PRISM_ERR_NOMEM;
            case PRISM_AST_CONSTANT: {
                if (n.flags & PYF_CONST_NONE) return str_append_cstr(buf, "None") ? PRISM_OK : PRISM_ERR_NOMEM;
                if (n.flags & PYF_CONST_TRUE) return str_append_cstr(buf, "True") ? PRISM_OK : PRISM_ERR_NOMEM;
                if (n.flags & PYF_CONST_FALSE) return str_append_cstr(buf, "False") ? PRISM_OK : PRISM_ERR_NOMEM;
                if (n.flags & PYF_CONST_ELLIPSIS) return str_append_cstr(buf, "...") ? PRISM_OK : PRISM_ERR_NOMEM;
                if (n.flags & PYF_CONST_INT) {
                    uint64_t v = 0;
                    if (!parse_py_int_u64(A.str(n.s1_off, n.s1_len), &v)) return PRISM_ERR_UNSUPPORTED;
                    return append_u64_dec(buf, v) ? PRISM_OK : PRISM_ERR_NOMEM;
                }
                if (n.flags & PYF_CONST_STR) {
                    if ((n.flags & PYF_CONST_U_PREFIX) && !buf.push('u')) return PRISM_ERR_NOMEM;
                    return append_py_str_repr_exact(buf, A.str(n.s1_off, n.s1_len)) ? PRISM_OK : PRISM_ERR_NOMEM;
                }
                if (n.flags & PYF_CONST_BYTES) {
                    return append_py_bytes_repr_exact(buf, A.str(n.s1_off, n.s1_len)) ? PRISM_OK : PRISM_ERR_NOMEM;
                }
                if (n.flags & PYF_CONST_FLOAT) {
                    return format_py_float_const(A.str(n.s1_off, n.s1_len), buf);
                }
                return PRISM_ERR_UNSUPPORTED; // complex/other repr fallback
            }
            case PRISM_AST_ATTRIBUTE: {
                uint32_t v = first_role_child(A, nid, PRISM_ROLE_VALUE);
                if (v == PRISM_NONE_U32) return PRISM_ERR_UNSUPPORTED;
                // CPython puts a space between an int/bool literal and `.attr`: `1 .real`, `True .attr`
                const PyNode& vn = A.nodes.data[v];
                bool space_int = (vn.kind == PRISM_AST_CONSTANT && (vn.flags & (PYF_CONST_INT | PYF_CONST_TRUE | PYF_CONST_FALSE)));
                PrismStatus st = unparse_node(A, v, 16, buf, d + 1);
                if (st != PRISM_OK) return st;
                if (space_int && !buf.push(' ')) return PRISM_ERR_NOMEM;
                if (!buf.push('.') || !str_append_span(buf, A.str(n.s1_off, n.s1_len))) return PRISM_ERR_NOMEM;
                return PRISM_OK;
            }
            case PRISM_AST_SUBSCRIPT: {
                uint32_t v = first_role_child(A, nid, PRISM_ROLE_VALUE);
                uint32_t sl = first_role_child(A, nid, PRISM_ROLE_SLICE);
                if (v == PRISM_NONE_U32 || sl == PRISM_NONE_U32) return PRISM_ERR_UNSUPPORTED;
                PrismStatus st = unparse_node(A, v, 16, buf, d + 1);
                if (st != PRISM_OK) return st;
                if (!buf.push('[')) return PRISM_ERR_NOMEM;
                if (A.nodes.data[sl].kind == PRISM_AST_TUPLE && A.nodes.data[sl].edge_count > 0) {
                    const PyNode& tn = A.nodes.data[sl];
                    for (uint32_t i = 0; i < tn.edge_count; ++i) {
                        if (i > 0 && !str_append_cstr(buf, ", ")) return PRISM_ERR_NOMEM;
                        st = unparse_node(A, A.edges.data[tn.first_edge + i].child, 0, buf, d + 1);
                        if (st != PRISM_OK) return st;
                    }
                    if (tn.edge_count == 1u && !buf.push(',')) return PRISM_ERR_NOMEM;
                } else {
                    st = unparse_node(A, sl, 0, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
                return buf.push(']') ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_SLICE: {
                uint32_t mask = n.extra;
                uint32_t ei = 0;
                if (mask & 1u) {
                    PrismStatus st = unparse_node(A, A.edges.data[n.first_edge + ei++].child, 0, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
                if (!buf.push(':')) return PRISM_ERR_NOMEM;
                if (mask & 2u) {
                    PrismStatus st = unparse_node(A, A.edges.data[n.first_edge + ei++].child, 0, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
                if (mask & 4u) {
                    if (!buf.push(':')) return PRISM_ERR_NOMEM;
                    PrismStatus st = unparse_node(A, A.edges.data[n.first_edge + ei++].child, 0, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
                return PRISM_OK;
            }
            case PRISM_AST_CALL: {
                uint32_t fn = first_role_child(A, nid, PRISM_ROLE_FUNC);
                if (fn == PRISM_NONE_U32) return PRISM_ERR_UNSUPPORTED;
                PrismStatus st = unparse_node(A, fn, 16, buf, d + 1);
                if (st != PRISM_OK) return st;
                if (!buf.push('(')) return PRISM_ERR_NOMEM;
                bool first = true;
                // CPython ast.unparse emits all positional args before all keywords
                for (uint8_t pass = 0; pass < 2u; ++pass) {
                    uint8_t want_role = (pass == 0u) ? PRISM_ROLE_ARGS : PRISM_ROLE_KEYWORDS;
                    for (uint32_t i = 0; i < n.edge_count; ++i) {
                        PyEdge e = A.edges.data[n.first_edge + i];
                        if (e.role != want_role) continue;
                        if (!first && !str_append_cstr(buf, ", ")) return PRISM_ERR_NOMEM;
                        first = false;
                        // CPython ast.unparse always keeps parens around generator args: `sum((x for x in xs))`
                        st = unparse_node(A, e.child, 0, buf, d + 1);
                        if (st != PRISM_OK) return st;
                    }
                }
                return buf.push(')') ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_KEYWORD: {
                uint32_t v = first_role_child(A, nid, PRISM_ROLE_VALUE);
                if (v == PRISM_NONE_U32) return PRISM_ERR_UNSUPPORTED;
                if (n.s1_len > 0) {
                    if (!str_append_span(buf, A.str(n.s1_off, n.s1_len)) || !buf.push('=')) return PRISM_ERR_NOMEM;
                } else {
                    if (!str_append_cstr(buf, "**")) return PRISM_ERR_NOMEM;
                }
                return unparse_node(A, v, 0, buf, d + 1);
            }
            case PRISM_AST_STARRED: {
                uint32_t v = first_role_child(A, nid, PRISM_ROLE_VALUE);
                if (v == PRISM_NONE_U32) return PRISM_ERR_UNSUPPORTED;
                if (!buf.push('*')) return PRISM_ERR_NOMEM;
                return unparse_node(A, v, 7, buf, d + 1);
            }
            case PRISM_AST_TUPLE: {
                if (n.edge_count == 0) return str_append_cstr(buf, "()") ? PRISM_OK : PRISM_ERR_NOMEM;
                if (!buf.push('(')) return PRISM_ERR_NOMEM;
                for (uint32_t i = 0; i < n.edge_count; ++i) {
                    if (i > 0 && !str_append_cstr(buf, ", ")) return PRISM_ERR_NOMEM;
                    PrismStatus st = unparse_node(A, A.edges.data[n.first_edge + i].child, 0, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
                if (n.edge_count == 1u && !buf.push(',')) return PRISM_ERR_NOMEM;
                return buf.push(')') ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_LIST: {
                if (!buf.push('[')) return PRISM_ERR_NOMEM;
                for (uint32_t i = 0; i < n.edge_count; ++i) {
                    if (i > 0 && !str_append_cstr(buf, ", ")) return PRISM_ERR_NOMEM;
                    PrismStatus st = unparse_node(A, A.edges.data[n.first_edge + i].child, 0, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
                return buf.push(']') ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_SET: {
                if (!buf.push('{')) return PRISM_ERR_NOMEM;
                for (uint32_t i = 0; i < n.edge_count; ++i) {
                    if (i > 0 && !str_append_cstr(buf, ", ")) return PRISM_ERR_NOMEM;
                    PrismStatus st = unparse_node(A, A.edges.data[n.first_edge + i].child, 0, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
                return buf.push('}') ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_DICT: {
                if (!buf.push('{')) return PRISM_ERR_NOMEM;
                Buf<uint32_t> ks, vs;
                for (uint32_t i = 0; i < n.edge_count; ++i) {
                    PyEdge e = A.edges.data[n.first_edge + i];
                    if (e.role == PRISM_ROLE_KEYS) { if (!ks.push(e.child)) return PRISM_ERR_NOMEM; }
                    else if (e.role == PRISM_ROLE_VALUES) { if (!vs.push(e.child)) return PRISM_ERR_NOMEM; }
                }
                for (size_t i = 0; i < ks.len && i < vs.len; ++i) {
                    if (i > 0 && !str_append_cstr(buf, ", ")) return PRISM_ERR_NOMEM;
                    if (A.nodes.data[ks.data[i]].kind == PRISM_AST_NONE_SLOT) {
                        if (!str_append_cstr(buf, "**")) return PRISM_ERR_NOMEM;
                        PrismStatus st = unparse_node(A, vs.data[i], 7, buf, d + 1);
                        if (st != PRISM_OK) return st;
                    } else {
                        PrismStatus st = unparse_node(A, ks.data[i], 0, buf, d + 1);
                        if (st != PRISM_OK) return st;
                        if (!str_append_cstr(buf, ": ")) return PRISM_ERR_NOMEM;
                        st = unparse_node(A, vs.data[i], 0, buf, d + 1);
                        if (st != PRISM_OK) return st;
                    }
                }
                return buf.push('}') ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_BIN_OP: {
                uint32_t l = first_role_child(A, nid, PRISM_ROLE_LEFT);
                uint32_t r = first_role_child(A, nid, PRISM_ROLE_RIGHT);
                int prec = binop_prec(n.extra);
                if (!maybe_lp(prec)) return PRISM_ERR_NOMEM;
                int lp = (n.extra == PY_BOP_POW) ? (prec + 1) : prec;
                int rp = (n.extra == PY_BOP_POW) ? prec : (prec + 1);
                PrismStatus st = unparse_node(A, l, lp, buf, d + 1);
                if (st != PRISM_OK) return st;
                if (!str_append_cstr(buf, binop_str(n.extra))) return PRISM_ERR_NOMEM;
                st = unparse_node(A, r, rp, buf, d + 1);
                if (st != PRISM_OK) return st;
                return maybe_rp(prec) ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_UNARY_OP: {
                uint32_t op = first_role_child(A, nid, PRISM_ROLE_OPERAND);
                int prec = (n.op == PY_UOP_NOT) ? 5 : 13;
                if (!maybe_lp(prec)) return PRISM_ERR_NOMEM;
                const char* s = (n.op == PY_UOP_NOT) ? "not " : (n.op == PY_UOP_USUB ? "-" : (n.op == PY_UOP_UADD ? "+" : "~"));
                if (!str_append_cstr(buf, s)) return PRISM_ERR_NOMEM;
                PrismStatus st = unparse_node(A, op, prec, buf, d + 1);
                if (st != PRISM_OK) return st;
                return maybe_rp(prec) ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_BOOL_OP: {
                int prec = (n.op == PY_BOOL_AND) ? 4 : 3;
                if (!maybe_lp(prec)) return PRISM_ERR_NOMEM;
                const char* sep = (n.op == PY_BOOL_AND) ? " and " : " or ";
                bool first = true;
                // Matches CPython _ast_unparse.Unparser.visit_BoolOp increasing_level_traverse
                int op_prec = prec;
                for (uint32_t i = 0; i < n.edge_count; ++i) {
                    if (!first && !str_append_cstr(buf, sep)) return PRISM_ERR_NOMEM;
                    first = false;
                    if (op_prec < 16) ++op_prec;
                    PrismStatus st = unparse_node(A, A.edges.data[n.first_edge + i].child, op_prec, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
                return maybe_rp(prec) ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_COMPARE: {
                int prec = 6;
                if (!maybe_lp(prec)) return PRISM_ERR_NOMEM;
                uint32_t l = first_role_child(A, nid, PRISM_ROLE_LEFT);
                PrismStatus st = unparse_node(A, l, prec + 1, buf, d + 1);
                if (st != PRISM_OK) return st;
                Buf<uint32_t> ops, cmps;
                for (uint32_t i = 0; i < n.edge_count; ++i) {
                    PyEdge e = A.edges.data[n.first_edge + i];
                    if (e.role == PRISM_ROLE_OPS) { if (!ops.push(e.child)) return PRISM_ERR_NOMEM; }
                    else if (e.role == PRISM_ROLE_COMPARATORS) { if (!cmps.push(e.child)) return PRISM_ERR_NOMEM; }
                }
                for (size_t i = 0; i < ops.len && i < cmps.len; ++i) {
                    if (!str_append_cstr(buf, cmpop_str(A.nodes.data[ops.data[i]].extra))) return PRISM_ERR_NOMEM;
                    st = unparse_node(A, cmps.data[i], prec + 1, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
                return maybe_rp(prec) ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_IF_EXP: {
                int prec = 2;
                if (!maybe_lp(prec)) return PRISM_ERR_NOMEM;
                PrismStatus st = unparse_node(A, first_role_child(A, nid, PRISM_ROLE_BODY), prec + 1, buf, d + 1);
                if (st != PRISM_OK) return st;
                if (!str_append_cstr(buf, " if ")) return PRISM_ERR_NOMEM;
                st = unparse_node(A, first_role_child(A, nid, PRISM_ROLE_TEST), prec + 1, buf, d + 1);
                if (st != PRISM_OK) return st;
                if (!str_append_cstr(buf, " else ")) return PRISM_ERR_NOMEM;
                st = unparse_node(A, first_role_child(A, nid, PRISM_ROLE_ORELSE), prec, buf, d + 1);
                if (st != PRISM_OK) return st;
                return maybe_rp(prec) ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_LAMBDA: {
                int prec = 2;
                if (!maybe_lp(prec)) return PRISM_ERR_NOMEM;
                if (!str_append_cstr(buf, "lambda")) return PRISM_ERR_NOMEM;
                uint32_t ar = first_role_child(A, nid, PRISM_ROLE_PARAM_ARGS);
                Buf<uint8_t> ab;
                PrismStatus st = unparse_args(A, ar, ab, d + 1);
                if (st != PRISM_OK) return st;
                if (ab.len > 0) {
                    if (!buf.push(' ') || !str_append_bytes(buf, ab.data, ab.len)) return PRISM_ERR_NOMEM;
                } else if (py310_unparse) {
                    if (!buf.push(' ')) return PRISM_ERR_NOMEM;
                }
                if (!str_append_cstr(buf, ": ")) return PRISM_ERR_NOMEM;
                st = unparse_node(A, first_role_child(A, nid, PRISM_ROLE_BODY), prec, buf, d + 1);
                if (st != PRISM_OK) return st;
                return maybe_rp(prec) ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_AWAIT: {
                int prec = 15;
                if (!maybe_lp(prec) || !str_append_cstr(buf, "await ")) return PRISM_ERR_NOMEM;
                PrismStatus st = unparse_node(A, first_role_child(A, nid, PRISM_ROLE_VALUE), 16, buf, d + 1);
                if (st != PRISM_OK) return st;
                return maybe_rp(prec) ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_NAMED_EXPR: {
                if (!buf.push('(')) return PRISM_ERR_NOMEM;
                PrismStatus st = unparse_node(A, first_role_child(A, nid, PRISM_ROLE_TARGET), 16, buf, d + 1);
                if (st != PRISM_OK) return st;
                if (!str_append_cstr(buf, " := ")) return PRISM_ERR_NOMEM;
                st = unparse_node(A, first_role_child(A, nid, PRISM_ROLE_VALUE), 16, buf, d + 1);
                if (st != PRISM_OK) return st;
                return buf.push(')') ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            case PRISM_AST_LIST_COMP: return unparse_comp_body(A, nid, '[', ']', false, buf, d + 1);
            case PRISM_AST_SET_COMP:  return unparse_comp_body(A, nid, '{', '}', false, buf, d + 1);
            case PRISM_AST_DICT_COMP: return unparse_comp_body(A, nid, '{', '}', false, buf, d + 1);
            case PRISM_AST_GENERATOR_EXP: return unparse_comp_body(A, nid, '(', ')', false, buf, d + 1);
            default:
                return PRISM_ERR_UNSUPPORTED; // JoinedStr/Yield/etc. in signature/default falls back cleanly
        }
    }

    PrismStatus unparse_comp_body(const PyAstArena& A, uint32_t nid, char open_c, char close_c, bool omit_parens, Buf<uint8_t>& buf, int d) noexcept {
        const PyNode& n = A.nodes.data[nid];
        if (!omit_parens && !buf.push(static_cast<uint8_t>(open_c))) return PRISM_ERR_NOMEM;
        if (n.kind == PRISM_AST_DICT_COMP) {
            PrismStatus st = unparse_node(A, first_role_child(A, nid, PRISM_ROLE_KEY), 0, buf, d + 1);
            if (st != PRISM_OK) return st;
            if (!str_append_cstr(buf, ": ")) return PRISM_ERR_NOMEM;
            st = unparse_node(A, first_role_child(A, nid, PRISM_ROLE_VALUE), 0, buf, d + 1);
            if (st != PRISM_OK) return st;
        } else {
            PrismStatus st = unparse_node(A, first_role_child(A, nid, PRISM_ROLE_ELT), 0, buf, d + 1);
            if (st != PRISM_OK) return st;
        }
        for (uint32_t i = 0; i < n.edge_count; ++i) {
            PyEdge e = A.edges.data[n.first_edge + i];
            if (e.role != PRISM_ROLE_GENERATORS) continue;
            const PyNode& g = A.nodes.data[e.child];
            if (!str_append_cstr(buf, (g.flags & PYF_COMP_ASYNC) ? " async for " : " for ")) return PRISM_ERR_NOMEM;
            uint32_t gt = first_role_child(A, e.child, PRISM_ROLE_TARGET);
            PrismStatus st = PRISM_OK;
            if (!py310_unparse && A.nodes.data[gt].kind == PRISM_AST_TUPLE && A.nodes.data[gt].edge_count >= 1u) {
                const PyNode& tn = A.nodes.data[gt];
                for (uint32_t ti = 0; ti < tn.edge_count; ++ti) {
                    if (ti > 0 && !str_append_cstr(buf, ", ")) return PRISM_ERR_NOMEM;
                    st = unparse_node(A, A.edges.data[tn.first_edge + ti].child, 0, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
                if (tn.edge_count == 1u && !buf.push(',')) return PRISM_ERR_NOMEM;
            } else {
                st = unparse_node(A, gt, 0, buf, d + 1);
                if (st != PRISM_OK) return st;
            }
            if (!str_append_cstr(buf, " in ")) return PRISM_ERR_NOMEM;
            st = unparse_node(A, first_role_child(A, e.child, PRISM_ROLE_ITER), 3, buf, d + 1);
            if (st != PRISM_OK) return st;
            for (uint32_t j = 0; j < g.edge_count; ++j) {
                PyEdge ge = A.edges.data[g.first_edge + j];
                if (ge.role == PRISM_ROLE_IFS) {
                    if (!str_append_cstr(buf, " if ")) return PRISM_ERR_NOMEM;
                    st = unparse_node(A, ge.child, 3, buf, d + 1);
                    if (st != PRISM_OK) return st;
                }
            }
        }
        if (!omit_parens && !buf.push(static_cast<uint8_t>(close_c))) return PRISM_ERR_NOMEM;
        return PRISM_OK;
    }

    PrismStatus unparse_arg(const PyAstArena& A, uint32_t aid, Buf<uint8_t>& buf, int d) noexcept {
        const PyNode& a = A.nodes.data[aid];
        if (!str_append_span(buf, A.str(a.s1_off, a.s1_len))) return PRISM_ERR_NOMEM;
        uint32_t an = first_role_child(A, aid, PRISM_ROLE_ANNOTATION);
        if (an != PRISM_NONE_U32) {
            if (!str_append_cstr(buf, ": ")) return PRISM_ERR_NOMEM;
            return unparse_node(A, an, 0, buf, d + 1);
        }
        return PRISM_OK;
    }

    PrismStatus unparse_args(const PyAstArena& A, uint32_t ar, Buf<uint8_t>& buf, int d) noexcept {
        if (ar == PRISM_NONE_U32) return PRISM_OK;
        const PyNode& n = A.nodes.data[ar];
        Buf<uint32_t> posonly, reg, kwonly, defs, kwdefs;
        uint32_t vararg = PRISM_NONE_U32, kwarg = PRISM_NONE_U32;
        for (uint32_t i = 0; i < n.edge_count; ++i) {
            PyEdge e = A.edges.data[n.first_edge + i];
            if (e.role == PRISM_ROLE_POSONLYARGS) { if (!posonly.push(e.child)) return PRISM_ERR_NOMEM; }
            else if (e.role == PRISM_ROLE_ARG_ARGS) { if (!reg.push(e.child)) return PRISM_ERR_NOMEM; }
            else if (e.role == PRISM_ROLE_KWONLYARGS) { if (!kwonly.push(e.child)) return PRISM_ERR_NOMEM; }
            else if (e.role == PRISM_ROLE_DEFAULTS) { if (!defs.push(e.child)) return PRISM_ERR_NOMEM; }
            else if (e.role == PRISM_ROLE_KW_DEFAULTS) { if (!kwdefs.push(e.child)) return PRISM_ERR_NOMEM; }
            else if (e.role == PRISM_ROLE_VARARG) vararg = e.child;
            else if (e.role == PRISM_ROLE_KWARG) kwarg = e.child;
        }
        size_t total_pos = posonly.len + reg.len;
        size_t def_start = defs.len <= total_pos ? (total_pos - defs.len) : 0u;
        bool first = true;
        auto sep = [&]() noexcept -> bool {
            if (!first) return str_append_cstr(buf, ", ");
            first = false;
            return true;
        };
        for (size_t i = 0; i < posonly.len; ++i) {
            if (!sep()) return PRISM_ERR_NOMEM;
            PrismStatus st = unparse_arg(A, posonly.data[i], buf, d + 1);
            if (st != PRISM_OK) return st;
            if (i >= def_start) {
                if (!buf.push('=')) return PRISM_ERR_NOMEM;
                st = unparse_node(A, defs.data[i - def_start], 0, buf, d + 1);
                if (st != PRISM_OK) return st;
            }
        }
        if (posonly.len > 0) {
            if (!sep() || !buf.push('/')) return PRISM_ERR_NOMEM;
        }
        for (size_t i = 0; i < reg.len; ++i) {
            size_t gi = posonly.len + i;
            if (!sep()) return PRISM_ERR_NOMEM;
            PrismStatus st = unparse_arg(A, reg.data[i], buf, d + 1);
            if (st != PRISM_OK) return st;
            if (gi >= def_start) {
                if (!buf.push('=')) return PRISM_ERR_NOMEM;
                st = unparse_node(A, defs.data[gi - def_start], 0, buf, d + 1);
                if (st != PRISM_OK) return st;
            }
        }
        if (vararg != PRISM_NONE_U32) {
            if (!sep() || !buf.push('*')) return PRISM_ERR_NOMEM;
            PrismStatus st = unparse_arg(A, vararg, buf, d + 1);
            if (st != PRISM_OK) return st;
        } else if (kwonly.len > 0) {
            if (!sep() || !buf.push('*')) return PRISM_ERR_NOMEM;
        }
        for (size_t i = 0; i < kwonly.len; ++i) {
            if (!sep()) return PRISM_ERR_NOMEM;
            PrismStatus st = unparse_arg(A, kwonly.data[i], buf, d + 1);
            if (st != PRISM_OK) return st;
            if (i < kwdefs.len && A.nodes.data[kwdefs.data[i]].kind != PRISM_AST_NONE_SLOT) {
                if (!buf.push('=')) return PRISM_ERR_NOMEM;
                st = unparse_node(A, kwdefs.data[i], 0, buf, d + 1);
                if (st != PRISM_OK) return st;
            }
        }
        if (kwarg != PRISM_NONE_U32) {
            if (!sep() || !str_append_cstr(buf, "**")) return PRISM_ERR_NOMEM;
            PrismStatus st = unparse_arg(A, kwarg, buf, d + 1);
            if (st != PRISM_OK) return st;
        }
        return PRISM_OK;
    }

    // ---------------- Canonical injective structural dump for elif checks ----------------

    PrismStatus dump_node(const PyAstArena& A, uint32_t nid, Buf<uint8_t>& buf, int d = 0) noexcept {
        if (d > 120) return PRISM_ERR_UNSUPPORTED;
        const PyNode& n = A.nodes.data[nid];
        if (!str_append_u32_dec(buf, n.kind) || !buf.push(':')) return PRISM_ERR_NOMEM;
        if (!str_append_u32_dec(buf, n.ctx) || !buf.push(':')) return PRISM_ERR_NOMEM;
        if (!str_append_u32_dec(buf, n.op) || !buf.push(':')) return PRISM_ERR_NOMEM;
        if (n.kind == PRISM_AST_CONSTANT) {
            uint16_t type_tag = static_cast<uint16_t>(n.flags & (PYF_CONST_NONE | PYF_CONST_TRUE | PYF_CONST_FALSE |
                                                                  PYF_CONST_INT | PYF_CONST_FLOAT | PYF_CONST_COMPLEX |
                                                                  PYF_CONST_STR | PYF_CONST_BYTES | PYF_CONST_ELLIPSIS | PYF_CONST_U_PREFIX));
            if (!str_append_u32_dec(buf, type_tag) || !buf.push(':')) return PRISM_ERR_NOMEM;
            if (n.flags & PYF_CONST_INT) {
                uint64_t v = 0;
                if (!parse_py_int_u64(A.str(n.s1_off, n.s1_len), &v)) return PRISM_ERR_UNSUPPORTED;
                if (!append_u64_dec(buf, v)) return PRISM_ERR_NOMEM;
            } else if (type_tag & (PYF_CONST_FLOAT | PYF_CONST_COMPLEX)) {
                Buf<uint8_t> norm;
                PrismStatus cst = canonicalize_py_decimal_const(A.str(n.s1_off, n.s1_len), (type_tag & PYF_CONST_COMPLEX) != 0u, norm);
                if (cst != PRISM_OK) return cst; // >15 sig digits or |exp|>300 -> UNSUPPORTED, OOM -> NOMEM
                if (!str_append_bytes(buf, norm.data, norm.len)) return PRISM_ERR_NOMEM;
            } else {
                ByteSpan s = A.str(n.s1_off, n.s1_len);
                if (!str_append_u32_dec(buf, static_cast<uint32_t>(s.len)) || !buf.push('=') || !str_append_span(buf, s)) {
                    return PRISM_ERR_NOMEM;
                }
            }
        } else {
            // Include extra for BinOp/AugAssign/CmpOp/ImportFrom/Slice and semantic flags (is_async, simple)
            uint32_t sem_flags = static_cast<uint32_t>(n.flags & (PYF_COMP_ASYNC | PYF_ANN_SIMPLE));
            if (!str_append_u32_dec(buf, n.extra) || !buf.push(':') || !str_append_u32_dec(buf, sem_flags) || !buf.push(':')) return PRISM_ERR_NOMEM;
            if (n.s1_len > 0) {
                ByteSpan s1 = A.str(n.s1_off, n.s1_len);
                if (!str_append_u32_dec(buf, static_cast<uint32_t>(s1.len)) || !buf.push('=') || !str_append_span(buf, s1)) return PRISM_ERR_NOMEM;
            }
            if (n.s2_len > 0) {
                ByteSpan s2 = A.str(n.s2_off, n.s2_len);
                if (!buf.push('#') || !str_append_u32_dec(buf, static_cast<uint32_t>(s2.len)) || !buf.push('=') || !str_append_span(buf, s2)) return PRISM_ERR_NOMEM;
            }
        }
        if (!buf.push('(')) return PRISM_ERR_NOMEM;
        for (uint32_t i = 0; i < n.edge_count; ++i) {
            PyEdge e = A.edges.data[n.first_edge + i];
            if (i > 0 && !buf.push(',')) return PRISM_ERR_NOMEM;
            if (!str_append_u32_dec(buf, e.role) || !buf.push('=')) return PRISM_ERR_NOMEM;
            PrismStatus st = dump_node(A, e.child, buf, d + 1);
            if (st != PRISM_OK) return st;
        }
        return buf.push(')') ? PRISM_OK : PRISM_ERR_NOMEM;
    }

    PrismStatus dump_body_stmts(const PyAstArena& A, uint32_t if_nid, Buf<uint8_t>& buf) noexcept {
        if (!str_append_cstr(buf, "M(")) return PRISM_ERR_NOMEM;
        const PyNode& n = A.nodes.data[if_nid];
        bool first = true;
        for (uint32_t i = 0; i < n.edge_count; ++i) {
            PyEdge e = A.edges.data[n.first_edge + i];
            if (e.role != PRISM_ROLE_BODY) continue;
            if (!first && !buf.push(',')) return PRISM_ERR_NOMEM;
            first = false;
            PrismStatus st = dump_node(A, e.child, buf, 0);
            if (st != PRISM_OK) return st;
        }
        return buf.push(')') ? PRISM_OK : PRISM_ERR_NOMEM;
    }

    // ---------------- Main recursive node emitter ----------------

    PrismStatus emit_node(const PyAstArena& A, uint32_t nid, bool in_ann, int ann_depth, bool skel_stmt,
                          uint32_t* out_id, int rec_depth = 0) noexcept {
        if (rec_depth > 220) return PRISM_ERR_UNSUPPORTED;
        const PyNode& n = A.nodes.data[nid];
        uint16_t nf = 0u;
        if (n.ctx == PY_CTX_LOAD) nf |= PRISM_NF_CTX_LOAD;
        else if (n.ctx == PY_CTX_STORE) nf |= PRISM_NF_CTX_STORE;
        else if (n.ctx == PY_CTX_DEL) nf |= PRISM_NF_CTX_DEL;

        uint32_t nstr = PRISM_NONE_U32;
        uint32_t astr = PRISM_NONE_U32;
        uint32_t ext = 0u;

        switch (n.kind) {
            case PRISM_AST_NAME:
            case PRISM_AST_ATTRIBUTE:
            case PRISM_AST_FUNCTION_DEF:
            case PRISM_AST_ASYNC_FUNCTION_DEF:
            case PRISM_AST_CLASS_DEF:
            case PRISM_AST_ARG:
            case PRISM_AST_TYPE_VAR:
            case PRISM_AST_PARAM_SPEC:
            case PRISM_AST_TYPE_VAR_TUPLE:
            case PRISM_AST_IDENT_STR: {
                PrismStatus st = intern(A.str(n.s1_off, n.s1_len), &nstr);
                if (st != PRISM_OK) return st;
                break;
            }
            case PRISM_AST_IMPORT_FROM:
                if (n.s1_len > 0) {
                    PrismStatus st = intern(A.str(n.s1_off, n.s1_len), &nstr);
                    if (st != PRISM_OK) return st;
                }
                ext = n.extra;
                break;
            case PRISM_AST_ALIAS: {
                PrismStatus st = intern(A.str(n.s1_off, n.s1_len), &nstr);
                if (st != PRISM_OK) return st;
                if (n.s2_len > 0) {
                    st = intern(A.str(n.s2_off, n.s2_len), &astr);
                    if (st != PRISM_OK) return st;
                }
                break;
            }
            case PRISM_AST_KEYWORD:
            case PRISM_AST_EXCEPT_HANDLER:
            case PRISM_AST_MATCH_AS:
            case PRISM_AST_MATCH_STAR:
            case PRISM_AST_MATCH_MAPPING:
                if (n.s1_len > 0) {
                    PrismStatus st = intern(A.str(n.s1_off, n.s1_len), &nstr);
                    if (st != PRISM_OK) return st;
                }
                break;
            case PRISM_AST_CONSTANT:
                if (n.flags & PYF_CONST_NONE) nf |= PRISM_NF_CONST_NONE;
                else if (n.flags & PYF_CONST_TRUE) nf |= PRISM_NF_CONST_BOOL_TRUE;
                else if (n.flags & PYF_CONST_FALSE) nf |= PRISM_NF_CONST_BOOL_FALSE;
                else if (n.flags & PYF_CONST_INT) {
                    nf |= PRISM_NF_CONST_INT;
                    if (n.flags & PYF_RAW_STR_QUOTED) {
                        nf |= PRISM_NF_INT_FITS_I32;
                        ext = n.extra;
                    }
                } else if (n.flags & PYF_CONST_STR) {
                    nf |= PRISM_NF_CONST_STR;
                    PrismStatus st = intern(A.str(n.s1_off, n.s1_len), &astr);
                    if (st != PRISM_OK) return st;
                } else if (n.flags & PYF_CONST_BYTES) {
                    nf |= PRISM_NF_CONST_BYTES;
                    PrismStatus st = intern(A.str(n.s1_off, n.s1_len), &astr);
                    if (st != PRISM_OK) return st;
                } else {
                    nf |= PRISM_NF_CONST_OTHER;
                }
                break;
            case PRISM_AST_BOOL_OP:
                ext = (n.op == PY_BOOL_AND) ? PRISM_BOOLOP_AND : ((n.op == PY_BOOL_OR) ? PRISM_BOOLOP_OR : 0u);
                break;
            case PRISM_AST_UNARY_OP:
                ext = (n.op == PY_UOP_NOT) ? PRISM_UNARYOP_NOT : ((n.op == PY_UOP_USUB) ? PRISM_UNARYOP_USUB : 0u);
                break;
            case PRISM_AST_BIN_OP:
                ext = (n.extra == PY_BOP_BITOR) ? PRISM_BINOP_BITOR : 0u;
                break;
            case PRISM_AST_COMPREHENSION:
                if (n.flags & PYF_COMP_ASYNC) nf |= PRISM_NF_COMP_IS_ASYNC;
                break;
            case PRISM_AST_CMP_OP:
                ext = n.extra;
                break;
            default:
                break;
        }

        uint32_t out_nid = 0u;
        PrismStatus st = alloc_node(n.kind, nf, n.line, n.end_line, nstr, astr, ext, &out_nid);
        if (st != PRISM_OK) return st;

        // Fast leaf exit for the ~55% of AST nodes with zero children and no post-node metadata
        if (n.edge_count == 0u &&
            (n.kind == PRISM_AST_NAME ||
             (n.kind == PRISM_AST_CONSTANT && !in_ann) ||
             n.kind == PRISM_AST_CMP_OP ||
             n.kind == PRISM_AST_ALIAS ||
             n.kind == PRISM_AST_PASS ||
             n.kind == PRISM_AST_BREAK ||
             n.kind == PRISM_AST_CONTINUE)) {
            out.first_child.data[out_nid] = static_cast<uint32_t>(out.edge_nodes.len);
            *out_id = out_nid;
            return PRISM_OK;
        }

        EdgeFrame ef(sc.edge_stack);
        auto emit_child = [&](uint32_t cid, uint8_t role, bool c_in_ann, int c_ann_d, bool c_skel, uint32_t* got = nullptr) noexcept -> PrismStatus {
            uint32_t oc = 0u;
            PrismStatus es = emit_node(A, cid, c_in_ann, c_ann_d, c_skel, &oc, rec_depth + 1);
            if (es != PRISM_OK) return es;
            if (!sc.edge_stack.push(PyEdge{oc, role})) return PRISM_ERR_NOMEM;
            if (got) *got = oc;
            return PRISM_OK;
        };

        if (n.kind == PRISM_AST_MODULE) {
            for (uint32_t i = 0; i < n.edge_count; ++i) {
                PyEdge e = A.edges.data[n.first_edge + i];
                st = emit_child(e.child, e.role, false, 0, inc_skeleton);
                if (st != PRISM_OK) return st;
            }
        } else if (n.kind == PRISM_AST_FUNCTION_DEF || n.kind == PRISM_AST_ASYNC_FUNCTION_DEF) {
            uint32_t first_body = PRISM_NONE_U32;
            for (uint32_t i = 0; i < n.edge_count; ++i) {
                PyEdge e = A.edges.data[n.first_edge + i];
                if (e.role == PRISM_ROLE_DECORATORS) {
                    uint32_t dc = 0u;
                    st = emit_child(e.child, e.role, false, 0, false, &dc);
                    if (st != PRISM_OK) return st;
                    if (inc_skeleton && skel_stmt) {
                        sc.tmp_unp.clear();
                        st = unparse_node(A, e.child, 0, sc.tmp_unp);
                        if (st != PRISM_OK) return st;
                        st = add_meta(dc, PRISM_META_UNPARSE, ByteSpan{sc.tmp_unp.data, sc.tmp_unp.len});
                        if (st != PRISM_OK) return st;
                    }
                } else if (e.role == PRISM_ROLE_RETURNS) {
                    uint32_t rc = 0u;
                    st = emit_child(e.child, e.role, inc_defects, 0, false, &rc);
                    if (st != PRISM_OK) return st;
                    if (inc_skeleton && skel_stmt) {
                        sc.tmp_unp.clear();
                        st = unparse_node(A, e.child, 0, sc.tmp_unp);
                        if (st != PRISM_OK) return st;
                        st = add_meta(rc, PRISM_META_UNPARSE, ByteSpan{sc.tmp_unp.data, sc.tmp_unp.len});
                        if (st != PRISM_OK) return st;
                    }
                } else if (e.role == PRISM_ROLE_BODY) {
                    if (first_body == PRISM_NONE_U32) first_body = e.child;
                    st = emit_child(e.child, e.role, false, 0, false);
                    if (st != PRISM_OK) return st;
                } else {
                    st = emit_child(e.child, e.role, false, 0, false);
                    if (st != PRISM_OK) return st;
                }
            }
            if (inc_skeleton && skel_stmt) {
                uint32_t ar = first_role_child(A, nid, PRISM_ROLE_PARAM_ARGS);
                sc.tmp_unp.clear();
                st = unparse_args(A, ar, sc.tmp_unp, 0);
                if (st != PRISM_OK) return st;
                st = add_meta(out_nid, PRISM_META_DEF_ARGS_UNP, ByteSpan{sc.tmp_unp.data, sc.tmp_unp.len});
                if (st != PRISM_OK) return st;
                if (first_body != PRISM_NONE_U32 && A.nodes.data[first_body].kind == PRISM_AST_EXPR) {
                    uint32_t bv = first_role_child(A, first_body, PRISM_ROLE_VALUE);
                    if (bv != PRISM_NONE_U32 && A.nodes.data[bv].kind == PRISM_AST_CONSTANT &&
                        (A.nodes.data[bv].flags & PYF_CONST_STR)) {
                        sc.tmp_doc.clear();
                        st = extract_doc_first_line(A.str(A.nodes.data[bv].s1_off, A.nodes.data[bv].s1_len), false, sc.tmp_doc);
                        if (st != PRISM_OK) return st;
                        st = add_meta(out_nid, PRISM_META_DOC_FIRST, ByteSpan{sc.tmp_doc.data, sc.tmp_doc.len});
                        if (st != PRISM_OK) return st;
                    }
                }
            }
        } else if (n.kind == PRISM_AST_CLASS_DEF) {
            uint32_t first_body = PRISM_NONE_U32;
            for (uint32_t i = 0; i < n.edge_count; ++i) {
                PyEdge e = A.edges.data[n.first_edge + i];
                if (e.role == PRISM_ROLE_DECORATORS || e.role == PRISM_ROLE_BASES || e.role == PRISM_ROLE_KEYWORDS) {
                    uint32_t cc = 0u;
                    st = emit_child(e.child, e.role, false, 0, false, &cc);
                    if (st != PRISM_OK) return st;
                    if (inc_skeleton && skel_stmt) {
                        sc.tmp_unp.clear();
                        st = unparse_node(A, e.child, 0, sc.tmp_unp);
                        if (st != PRISM_OK) return st;
                        st = add_meta(cc, PRISM_META_UNPARSE, ByteSpan{sc.tmp_unp.data, sc.tmp_unp.len});
                        if (st != PRISM_OK) return st;
                    }
                } else if (e.role == PRISM_ROLE_BODY) {
                    if (first_body == PRISM_NONE_U32) first_body = e.child;
                    st = emit_child(e.child, e.role, false, 0, skel_stmt);
                    if (st != PRISM_OK) return st;
                } else {
                    st = emit_child(e.child, e.role, false, 0, false);
                    if (st != PRISM_OK) return st;
                }
            }
            if (inc_skeleton && skel_stmt && first_body != PRISM_NONE_U32 && A.nodes.data[first_body].kind == PRISM_AST_EXPR) {
                uint32_t bv = first_role_child(A, first_body, PRISM_ROLE_VALUE);
                if (bv != PRISM_NONE_U32 && A.nodes.data[bv].kind == PRISM_AST_CONSTANT &&
                    (A.nodes.data[bv].flags & PYF_CONST_STR)) {
                    sc.tmp_doc.clear();
                    st = extract_doc_first_line(A.str(A.nodes.data[bv].s1_off, A.nodes.data[bv].s1_len), false, sc.tmp_doc);
                    if (st != PRISM_OK) return st;
                    st = add_meta(out_nid, PRISM_META_DOC_FIRST, ByteSpan{sc.tmp_doc.data, sc.tmp_doc.len});
                    if (st != PRISM_OK) return st;
                }
            }
        } else if (n.kind == PRISM_AST_ASSIGN || n.kind == PRISM_AST_AUG_ASSIGN || n.kind == PRISM_AST_ANN_ASSIGN) {
            for (uint32_t i = 0; i < n.edge_count; ++i) {
                PyEdge e = A.edges.data[n.first_edge + i];
                bool c_ann = (n.kind == PRISM_AST_ANN_ASSIGN && e.role == PRISM_ROLE_ANNOTATION && inc_defects);
                uint32_t cc = 0u;
                st = emit_child(e.child, e.role, c_ann, 0, false, &cc);
                if (st != PRISM_OK) return st;
                if (inc_skeleton && skel_stmt && (e.role == PRISM_ROLE_TARGET || e.role == PRISM_ROLE_TARGETS)) {
                    sc.tmp_unp.clear();
                    st = unparse_node(A, e.child, 0, sc.tmp_unp);
                    if (st != PRISM_OK) return st;
                    st = add_meta(cc, PRISM_META_UNPARSE, ByteSpan{sc.tmp_unp.data, sc.tmp_unp.len});
                    if (st != PRISM_OK) return st;
                }
            }
        } else if (n.kind == PRISM_AST_IF) {
            for (uint32_t i = 0; i < n.edge_count; ++i) {
                PyEdge e = A.edges.data[n.first_edge + i];
                uint32_t cc = 0u;
                st = emit_child(e.child, e.role, false, 0, false, &cc);
                if (st != PRISM_OK) return st;
                if (inc_skeleton && skel_stmt && e.role == PRISM_ROLE_TEST) {
                    // O(1) structural check for `if __name__ == '__main__':` (matches skeleton.py:_is_main_guard).
                    const PyNode& tn = A.nodes.data[e.child];
                    if (tn.kind == PRISM_AST_COMPARE && tn.edge_count == 3u) {
                        uint32_t l_nd = PRISM_NONE_U32, op_nd = PRISM_NONE_U32, cmp_nd = PRISM_NONE_U32;
                        uint32_t l_cnt = 0u, op_cnt = 0u, cmp_cnt = 0u;
                        for (uint32_t ei = 0; ei < tn.edge_count; ++ei) {
                            PyEdge te = A.edges.data[tn.first_edge + ei];
                            if (te.role == PRISM_ROLE_LEFT) { l_nd = te.child; ++l_cnt; }
                            else if (te.role == PRISM_ROLE_OPS) { op_nd = te.child; ++op_cnt; }
                            else if (te.role == PRISM_ROLE_COMPARATORS) { cmp_nd = te.child; ++cmp_cnt; }
                        }
                        if (l_cnt == 1u && op_cnt == 1u && cmp_cnt == 1u) {
                            const PyNode& ln = A.nodes.data[l_nd];
                            const PyNode& on = A.nodes.data[op_nd];
                            const PyNode& cn = A.nodes.data[cmp_nd];
                            if (ln.kind == PRISM_AST_NAME &&
                                prism::ast_ir::span_eq_cstr(A.str(ln.s1_off, ln.s1_len), "__name__") &&
                                on.kind == PRISM_AST_CMP_OP && on.extra == PRISM_CMPOP_EQ &&
                                cn.kind == PRISM_AST_CONSTANT && (cn.flags & PYF_CONST_STR) != 0u &&
                                prism::ast_ir::span_eq_cstr(A.str(cn.s1_off, cn.s1_len), "__main__")) {
                                st = add_meta(cc, PRISM_META_UNPARSE, prism::ds::cspan("__name__ == '__main__'"));
                                if (st != PRISM_OK) return st;
                            }
                        }
                    }
                }
            }
            if (inc_defects && sc.elif_marks.data && nid < sc.elif_marks.len && sc.elif_marks.data[nid]) {
                uint32_t tst = first_role_child(A, nid, PRISM_ROLE_TEST);
                if (tst != PRISM_NONE_U32) {
                    sc.tmp_dt.clear();
                    sc.tmp_db.clear();
                    st = dump_node(A, tst, sc.tmp_dt, 0);
                    if (st != PRISM_OK) return st;
                    st = dump_body_stmts(A, nid, sc.tmp_db);
                    if (st != PRISM_OK) return st;
                    st = add_meta(out_nid, PRISM_META_DUMP_TEST, ByteSpan{sc.tmp_dt.data, sc.tmp_dt.len});
                    if (st != PRISM_OK) return st;
                    st = add_meta(out_nid, PRISM_META_DUMP_BODY, ByteSpan{sc.tmp_db.data, sc.tmp_db.len});
                    if (st != PRISM_OK) return st;
                }
            }
        } else if (n.kind == PRISM_AST_CONSTANT) {
            if (in_ann && (n.flags & PYF_CONST_STR) && ann_depth <= 4) {
                ByteSpan ann_src = A.str(n.s1_off, n.s1_len);
                LexResult sub_lex;
                PyAstArena sub_arena;
                uint32_t sub_root = PRISM_NONE_U32;
                PrismStatus pst = parse_py_source(ann_src, true, false, false, sub_lex, sub_arena, &sub_root, max_py_minor);
                if (pst == PRISM_ERR_NOMEM || pst == PRISM_ERR_OVERFLOW) return pst;
                if (pst == PRISM_OK) {
                    uint32_t ac = 0u;
                    st = emit_node(sub_arena, sub_root, true, ann_depth + 1, false, &ac, rec_depth + 1);
                    if (st != PRISM_OK) return st;
                    if (!sc.edge_stack.push(PyEdge{ac, PRISM_ROLE_EVAL_ANN})) return PRISM_ERR_NOMEM;
                } else {
                    // Fail closed so unsupported valid Python annotations (e.g. t-strings) never masquerade as SyntaxError
                    return PRISM_ERR_UNSUPPORTED;
                }
            }
        } else if (n.kind == PRISM_AST_ARG) {
            for (uint32_t i = 0; i < n.edge_count; ++i) {
                PyEdge e = A.edges.data[n.first_edge + i];
                st = emit_child(e.child, e.role, e.role == PRISM_ROLE_ANNOTATION && inc_defects, 0, false);
                if (st != PRISM_OK) return st;
            }
        } else if (n.kind == PRISM_AST_BIN_OP) {
            // Iterative left-spine flattening so 300+ (or 10,000+) term BinOp chains never touch C stack.
            struct BinFrame { uint32_t py_nid; uint32_t rhs_py; uint32_t out_nid; };
            Buf<BinFrame> spine;
            uint32_t cur_py = nid;
            uint32_t cur_out = out_nid;
            while (true) {
                uint32_t l_py = first_role_child(A, cur_py, PRISM_ROLE_LEFT);
                uint32_t r_py = first_role_child(A, cur_py, PRISM_ROLE_RIGHT);
                if (!spine.push(BinFrame{cur_py, r_py, cur_out})) return PRISM_ERR_NOMEM;
                if (l_py != PRISM_NONE_U32 && A.nodes.data[l_py].kind == PRISM_AST_BIN_OP) {
                    const PyNode& ln = A.nodes.data[l_py];
                    uint32_t l_ext = (ln.extra == PY_BOP_BITOR) ? PRISM_BINOP_BITOR : 0u;
                    uint32_t l_out = 0u;
                    st = alloc_node(PRISM_AST_BIN_OP, 0u, ln.line, ln.end_line, PRISM_NONE_U32, PRISM_NONE_U32, l_ext, &l_out);
                    if (st != PRISM_OK) return st;
                    cur_py = l_py;
                    cur_out = l_out;
                } else {
                    cur_py = l_py;
                    break;
                }
            }
            uint32_t prev_left_out = PRISM_NONE_U32;
            if (cur_py != PRISM_NONE_U32) {
                st = emit_node(A, cur_py, in_ann, ann_depth, false, &prev_left_out, rec_depth + 1);
                if (st != PRISM_OK) return st;
            }
            for (size_t i = spine.len; i > 0; --i) {
                const BinFrame& bf = spine.data[i - 1u];
                PyEdge bch[2];
                size_t bcnt = 0;
                if (prev_left_out != PRISM_NONE_U32) bch[bcnt++] = PyEdge{prev_left_out, PRISM_ROLE_LEFT};
                if (bf.rhs_py != PRISM_NONE_U32) {
                    uint32_t r_out = 0u;
                    st = emit_node(A, bf.rhs_py, in_ann, ann_depth, false, &r_out, rec_depth + 1);
                    if (st != PRISM_OK) return st;
                    bch[bcnt++] = PyEdge{r_out, PRISM_ROLE_RIGHT};
                }
                st = commit_children_arr(bf.out_nid, bch, bcnt);
                if (st != PRISM_OK) return st;
                prev_left_out = bf.out_nid;
            }
            *out_id = out_nid;
            return PRISM_OK;
        } else if (n.kind == PRISM_AST_UNARY_OP ||
                   n.kind == PRISM_AST_ATTRIBUTE || n.kind == PRISM_AST_SUBSCRIPT ||
                   n.kind == PRISM_AST_SLICE || n.kind == PRISM_AST_LIST ||
                   n.kind == PRISM_AST_TUPLE || n.kind == PRISM_AST_SET) {
            for (uint32_t i = 0; i < n.edge_count; ++i) {
                PyEdge e = A.edges.data[n.first_edge + i];
                st = emit_child(e.child, e.role, in_ann, ann_depth, false);
                if (st != PRISM_OK) return st;
            }
        } else {
            for (uint32_t i = 0; i < n.edge_count; ++i) {
                PyEdge e = A.edges.data[n.first_edge + i];
                st = emit_child(e.child, e.role, false, 0, false);
                if (st != PRISM_OK) return st;
            }
        }

        st = commit_children_arr(out_nid, sc.edge_stack.data + ef.base, sc.edge_stack.len - ef.base);
        if (st != PRISM_OK) return st;
        *out_id = out_nid;
        return PRISM_OK;
    }

    PrismStatus emit_module(const PyAstArena& A, uint32_t root, uint32_t* out_root) noexcept {
        if (!sc.str_map.reset_gen(256u)) return PRISM_ERR_NOMEM;
        sc.edge_stack.clear();
        if (!sc.edge_stack.reserve(256u)) return PRISM_ERR_NOMEM;
        if (A.nodes.len > 0) {
            if (!ensure_node_cap(A.nodes.len)) return PRISM_ERR_NOMEM;
            if (!out.str_offsets.reserve(A.nodes.len / 4u + 16u)) return PRISM_ERR_NOMEM;
        }
        if (A.str_pool.len > 0) {
            if (!out.str_bytes.reserve(A.str_pool.len / 2u + 64u)) return PRISM_ERR_NOMEM;
        }
        if (A.edges.len > 0) {
            if (!out.edge_nodes.reserve(A.edges.len) || !out.edge_roles.reserve(A.edges.len)) {
                return PRISM_ERR_NOMEM;
            }
        }
        if (inc_defects) {
            if (!sc.elif_marks.resize_zero(A.nodes.len)) return PRISM_ERR_NOMEM;
            for (size_t i = 0; i < A.nodes.len; ++i) {
                const PyNode& nd = A.nodes.data[i];
                if (nd.kind != PRISM_AST_IF) continue;
                uint32_t oe_cnt = 0, oe_id = PRISM_NONE_U32;
                for (uint32_t k = 0; k < nd.edge_count; ++k) {
                    PyEdge e = A.edges.data[nd.first_edge + k];
                    if (e.role == PRISM_ROLE_ORELSE) { ++oe_cnt; oe_id = e.child; }
                }
                if (oe_cnt == 1u && A.nodes.data[oe_id].kind == PRISM_AST_IF) {
                    sc.elif_marks.data[i] = 1u;
                    sc.elif_marks.data[oe_id] = 1u;
                }
            }
        }
        PrismStatus st = emit_node(A, root, false, 0, false, out_root, 0);
        if (st != PRISM_OK) return st;

        // Module docstring metadata (`META_DOC_FIRST` on first body stmt when Expr(Constant(str)))
        if (inc_skeleton && A.nodes.data[root].edge_count > 0) {
            uint32_t b0 = A.edges.data[A.nodes.data[root].first_edge].child;
            if (A.nodes.data[b0].kind == PRISM_AST_EXPR) {
                uint32_t bv = first_role_child(A, b0, PRISM_ROLE_VALUE);
                if (bv != PRISM_NONE_U32 && A.nodes.data[bv].kind == PRISM_AST_CONSTANT &&
                    (A.nodes.data[bv].flags & PYF_CONST_STR)) {
                    uint32_t doc0_tape_id = out.edge_nodes.data[out.first_child.data[*out_root]];
                    sc.tmp_doc.clear();
                    st = extract_doc_first_line(A.str(A.nodes.data[bv].s1_off, A.nodes.data[bv].s1_len), true, sc.tmp_doc);
                    if (st != PRISM_OK) return st;
                    st = add_meta(doc0_tape_id, PRISM_META_DOC_FIRST, ByteSpan{sc.tmp_doc.data, sc.tmp_doc.len});
                    if (st != PRISM_OK) return st;
                }
            }
        }
        return PRISM_OK;
    }
};

// Emit OwnedPrismTape from an already-parsed PyAstArena.
// When borrow_views=true, caller guarantees path/src/code_no_comments/noqa_lines outlive `out`.
inline PrismStatus emit_arena_to_owned_tape_impl(
    ByteSpan path,
    ByteSpan src,
    const PyAstArena& arena,
    uint32_t py_root,
    bool has_code_no_comments,
    ByteSpan code_no_comments,
    const uint32_t* noqa_lines,
    size_t noqa_count,
    uint32_t parse_flags,
    uint32_t explicit_band_id,
    bool borrow_views,
    TapeEmitScratch& sc,
    OwnedPrismTape& out
) noexcept {
    const bool inc_defects = (parse_flags & PRISM_PARSE_F_DEFECTS) != 0u;
    const bool inc_skeleton = (parse_flags & PRISM_PARSE_F_SKELETON) != 0u;
    int max_py_minor = 15;
    if (parse_flags & PRISM_PARSE_F_MAX_PY310) max_py_minor = 10;
    else if (parse_flags & PRISM_PARSE_F_MAX_PY311) max_py_minor = 11;
    else if (parse_flags & PRISM_PARSE_F_MAX_PY312) max_py_minor = 12;

    if (!borrow_views) {
        if (path.len > 0) {
            if (!out.path_buf.reserve(path.len)) return PRISM_ERR_NOMEM;
            prism::rt::mem_copy(out.path_buf.data, path.ptr, path.len);
            out.path_buf.len = path.len;
        }
        if (src.len > 0) {
            if (!out.src_buf.reserve(src.len)) return PRISM_ERR_NOMEM;
            prism::rt::mem_copy(out.src_buf.data, src.ptr, src.len);
            out.src_buf.len = src.len;
        }
        if (has_code_no_comments && code_no_comments.len > 0) {
            if (!out.code_no_comments.reserve(code_no_comments.len)) return PRISM_ERR_NOMEM;
            prism::rt::mem_copy(out.code_no_comments.data, code_no_comments.ptr, code_no_comments.len);
            out.code_no_comments.len = code_no_comments.len;
        }
        if (noqa_count > 0) {
            if (!out.noqa_s506_lines.reserve(noqa_count)) return PRISM_ERR_NOMEM;
            prism::rt::mem_copy(out.noqa_s506_lines.data, noqa_lines, noqa_count * sizeof(uint32_t));
            out.noqa_s506_lines.len = noqa_count;
        }
    }

    const bool py310_unparse = (parse_flags & PRISM_PARSE_F_PY310_UNPARSE) != 0u;
    TapeEmitter em(out, sc, inc_defects, inc_skeleton, py310_unparse, max_py_minor);
    uint32_t tape_root = 0u;
    PrismStatus st = em.emit_module(arena, py_root, &tape_root);
    if (st != PRISM_OK) return st;

    uint32_t tflags = 0u;
    if (has_code_no_comments) tflags |= PRISM_TAPE_F_HAS_CODE_LINES;
    if (parse_flags & PRISM_PARSE_F_DISQ_DATA_FILTER) tflags |= PRISM_TAPE_F_DISQ_DATA_FILTER_GUARD;
    if (parse_flags & PRISM_PARSE_F_DISQ_HAND_TAR) tflags |= PRISM_TAPE_F_DISQ_HAND_TAR_GUARD;
    if (parse_flags & PRISM_PARSE_F_DISQ_RUAMEL_SAFE) tflags |= PRISM_TAPE_F_DISQ_RUAMEL_SAFE_GUARD;
    if (parse_flags & PRISM_PARSE_F_DISQ_NOQA_S506) tflags |= PRISM_TAPE_F_DISQ_NOQA_S506_GUARD;
    if (parse_flags & PRISM_PARSE_F_HAS_EXPLICIT_BAND) tflags |= PRISM_TAPE_F_HAS_EXPLICIT_BAND;
    if (parse_flags & PRISM_PARSE_F_NOT_IN_CORPUS) tflags |= PRISM_TAPE_F_NOT_IN_CORPUS;

    out.finalize_views(tflags, tape_root, explicit_band_id);
    if (borrow_views) {
        out.tape.path = PrismBytes{path.ptr, path.len};
        out.tape.src = PrismBytes{src.ptr, src.len};
        out.tape.code_no_comments = PrismBytes{
            has_code_no_comments ? code_no_comments.ptr : nullptr,
            has_code_no_comments ? code_no_comments.len : 0u
        };
        out.tape.noqa_s506_lines = noqa_lines;
        out.tape.noqa_s506_count = noqa_count;
    }
    return PRISM_OK;
}

inline PrismStatus emit_arena_to_owned_tape(
    ByteSpan path,
    ByteSpan src,
    const PyAstArena& arena,
    uint32_t py_root,
    bool has_code_no_comments,
    ByteSpan code_no_comments,
    const uint32_t* noqa_lines,
    size_t noqa_count,
    uint32_t parse_flags,
    uint32_t explicit_band_id,
    OwnedPrismTape& out
) noexcept {
    TapeEmitScratch sc;
    return emit_arena_to_owned_tape_impl(
        path, src, arena, py_root, has_code_no_comments, code_no_comments,
        noqa_lines, noqa_count, parse_flags, explicit_band_id, false, sc, out
    );
}

inline PrismStatus emit_arena_to_owned_tape_borrowed(
    ByteSpan path,
    ByteSpan src,
    const PyAstArena& arena,
    uint32_t py_root,
    bool has_code_no_comments,
    ByteSpan code_no_comments,
    const uint32_t* noqa_lines,
    size_t noqa_count,
    uint32_t parse_flags,
    uint32_t explicit_band_id,
    OwnedPrismTape& out
) noexcept {
    TapeEmitScratch sc;
    return emit_arena_to_owned_tape_impl(
        path, src, arena, py_root, has_code_no_comments, code_no_comments,
        noqa_lines, noqa_count, parse_flags, explicit_band_id, true, sc, out
    );
}

inline PrismStatus emit_arena_to_owned_tape_borrowed_scratch(
    ByteSpan path,
    ByteSpan src,
    const PyAstArena& arena,
    uint32_t py_root,
    bool has_code_no_comments,
    ByteSpan code_no_comments,
    const uint32_t* noqa_lines,
    size_t noqa_count,
    uint32_t parse_flags,
    uint32_t explicit_band_id,
    TapeEmitScratch& sc,
    OwnedPrismTape& out
) noexcept {
    return emit_arena_to_owned_tape_impl(
        path, src, arena, py_root, has_code_no_comments, code_no_comments,
        noqa_lines, noqa_count, parse_flags, explicit_band_id, true, sc, out
    );
}

// High-level one-shot: raw UTF-8 Python bytes -> OwnedPrismTape.
inline PrismStatus parse_py_to_owned_tape(
    ByteSpan path,
    ByteSpan src,
    uint32_t parse_flags,
    uint32_t explicit_band_id,
    OwnedPrismTape& out
) noexcept {
    if (path.len > 0 && !path.ptr) return PRISM_ERR_INVALID_ARG;
    if (src.len > 0 && !src.ptr) return PRISM_ERR_INVALID_ARG;

    const bool inc_defects = (parse_flags & PRISM_PARSE_F_DEFECTS) != 0u;
    const bool want_strip = inc_defects && (src.contains("tarfile", 7) || src.contains("extract", 7));
    const bool want_noqa = inc_defects && src.contains("506", 3);

    int max_py_minor = 15;
    if (parse_flags & PRISM_PARSE_F_MAX_PY310) max_py_minor = 10;
    else if (parse_flags & PRISM_PARSE_F_MAX_PY311) max_py_minor = 11;
    else if (parse_flags & PRISM_PARSE_F_MAX_PY312) max_py_minor = 12;

    LexResult lex_res;
    PyAstArena arena;
    uint32_t py_root = PRISM_NONE_U32;
    PrismStatus st = parse_py_source(src, false, want_noqa, want_strip, lex_res, arena, &py_root, max_py_minor);
    if (st != PRISM_OK) return st;
    if (inc_defects && lex_res.defects_lex_unsupported) return PRISM_ERR_UNSUPPORTED;

    return emit_arena_to_owned_tape(
        path,
        src,
        arena,
        py_root,
        lex_res.has_code_no_comments,
        ByteSpan{lex_res.code_no_comments.data, lex_res.code_no_comments.len},
        lex_res.noqa_s506_lines.data,
        lex_res.noqa_s506_lines.len,
        parse_flags,
        explicit_band_id,
        out
    );
}

} // namespace prism::py

#endif // PRISM_NATIVE_KERNELS_PY_EMIT_TAPE_HPP
