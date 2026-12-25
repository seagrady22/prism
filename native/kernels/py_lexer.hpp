// Stage 4: Libc-only C++20 Python 3.10-3.15 lexer (PEP 701 f-strings, comments, noqa:S506).
// Zero-STL, zero-exception, -fno-rtti, -ffp-contract=off, 0-import WASM compatible.
#ifndef PRISM_NATIVE_KERNELS_PY_LEXER_HPP
#define PRISM_NATIVE_KERNELS_PY_LEXER_HPP

#include "ast_tape.h"
#include "common_ds.hpp"

namespace prism::py {

using prism::ds::Buf;
using prism::ds::ByteSpan;

enum class TokKind : uint8_t {
    ENDMARKER = 0,
    NEWLINE,
    INDENT,
    DEDENT,
    NAME,
    NUMBER,
    STRING,
    BYTES,
    FSTRING_START,
    FSTRING_MIDDLE,
    FSTRING_END,

    // Single-char & multi-char delimiters/operators
    LPAR, RPAR, LSQB, RSQB, LBRACE, RBRACE,
    COMMA, COLON, SEMI, DOT, ELLIPSIS, ARROW,
    AT, EQ, COLONEQ,

    PLUS, MINUS, STAR, SLASH, DOUBLESLASH, PERCENT, DOUBLESTAR,
    TILDE, PIPE, AMP, CARET, LSHIFT, RSHIFT,

    EQEQ, NOTEQ, LT, LTE, GT, GTE,

    PLUSEQ, MINUSEQ, STAREQ, SLASHEQ, DOUBLESLASHEQ, PERCENTEQ,
    DOUBLESTAREQ, ATEQ, PIPEEQ, AMPEQ, CARETEQ, LSHIFTEQ, RSHIFTEQ,

    // Hard keywords
    KW_FALSE, KW_NONE, KW_TRUE,
    KW_AND, KW_AS, KW_ASSERT, KW_ASYNC, KW_AWAIT,
    KW_BREAK, KW_CLASS, KW_CONTINUE, KW_DEF, KW_DEL,
    KW_ELIF, KW_ELSE, KW_EXCEPT, KW_FINALLY, KW_FOR,
    KW_FROM, KW_GLOBAL, KW_IF, KW_IMPORT, KW_IN,
    KW_IS, KW_LAMBDA, KW_NONLOCAL, KW_NOT, KW_OR,
    KW_PASS, KW_RAISE, KW_RETURN, KW_TRY, KW_WHILE,
    KW_WITH, KW_YIELD,

    // Used internally for f-string `=` debug check
    EXCLAM,
};

enum NumFlags : uint8_t {
    NUM_INT = 0,
    NUM_FLOAT = 1,
    NUM_IMAG = 2,
};

struct Token {
    TokKind kind;
    uint8_t num_kind;     // NumFlags for NUMBER; 1=raw/bytes/misc for others
    uint16_t flags;       // bit 0: f-string debug/spec, bit 1: triple-quoted, bit 2: raw
    uint32_t line;        // 1-based start line
    uint32_t end_line;    // 1-based end line
    uint32_t src_start;   // byte offset in original src
    uint32_t src_end;     // byte offset in original src (exclusive)
    uint32_t val_off;     // decoded byte offset in lexer str_pool (STRING/BYTES/FSTRING_MIDDLE)
    uint32_t val_len;     // decoded byte len in lexer str_pool
};

inline bool is_ascii_ident_start(uint8_t c) noexcept {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
}

inline bool is_ascii_ident_cont(uint8_t c) noexcept {
    return is_ascii_ident_start(c) || (c >= '0' && c <= '9');
}

inline bool is_ascii_digit(uint8_t c) noexcept {
    return c >= '0' && c <= '9';
}

inline bool is_hex_digit(uint8_t c) noexcept {
    return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
}

inline int hex_val(uint8_t c) noexcept {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
    if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
    return -1;
}

inline bool is_oct_digit(uint8_t c) noexcept {
    return c >= '0' && c <= '7';
}

inline bool is_bin_digit(uint8_t c) noexcept {
    return c == '0' || c == '1';
}

inline bool is_ascii_ws(uint8_t c) noexcept {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v' ||
           c == 0x1Cu || c == 0x1Du || c == 0x1Eu || c == 0x1Fu;
}

inline TokKind lookup_keyword(ByteSpan s) noexcept {
    if (s.len < 2 || s.len > 8) return TokKind::NAME;
    switch (s.ptr[0]) {
        case 'F': if (s.len == 5 && prism::rt::mem_cmp(s.ptr, "False", 5) == 0) return TokKind::KW_FALSE; break;
        case 'N': if (s.len == 4 && prism::rt::mem_cmp(s.ptr, "None", 4) == 0) return TokKind::KW_NONE; break;
        case 'T': if (s.len == 4 && prism::rt::mem_cmp(s.ptr, "True", 4) == 0) return TokKind::KW_TRUE; break;
        case 'a':
            if (s.len == 2 && s.ptr[1] == 's') return TokKind::KW_AS;
            if (s.len == 3 && prism::rt::mem_cmp(s.ptr, "and", 3) == 0) return TokKind::KW_AND;
            if (s.len == 5 && prism::rt::mem_cmp(s.ptr, "async", 5) == 0) return TokKind::KW_ASYNC;
            if (s.len == 5 && prism::rt::mem_cmp(s.ptr, "await", 5) == 0) return TokKind::KW_AWAIT;
            if (s.len == 6 && prism::rt::mem_cmp(s.ptr, "assert", 6) == 0) return TokKind::KW_ASSERT;
            break;
        case 'b': if (s.len == 5 && prism::rt::mem_cmp(s.ptr, "break", 5) == 0) return TokKind::KW_BREAK; break;
        case 'c':
            if (s.len == 5 && prism::rt::mem_cmp(s.ptr, "class", 5) == 0) return TokKind::KW_CLASS;
            if (s.len == 8 && prism::rt::mem_cmp(s.ptr, "continue", 8) == 0) return TokKind::KW_CONTINUE;
            break;
        case 'd':
            if (s.len == 3 && prism::rt::mem_cmp(s.ptr, "def", 3) == 0) return TokKind::KW_DEF;
            if (s.len == 3 && prism::rt::mem_cmp(s.ptr, "del", 3) == 0) return TokKind::KW_DEL;
            break;
        case 'e':
            if (s.len == 4 && prism::rt::mem_cmp(s.ptr, "elif", 4) == 0) return TokKind::KW_ELIF;
            if (s.len == 4 && prism::rt::mem_cmp(s.ptr, "else", 4) == 0) return TokKind::KW_ELSE;
            if (s.len == 6 && prism::rt::mem_cmp(s.ptr, "except", 6) == 0) return TokKind::KW_EXCEPT;
            break;
        case 'f':
            if (s.len == 3 && prism::rt::mem_cmp(s.ptr, "for", 3) == 0) return TokKind::KW_FOR;
            if (s.len == 4 && prism::rt::mem_cmp(s.ptr, "from", 4) == 0) return TokKind::KW_FROM;
            if (s.len == 7 && prism::rt::mem_cmp(s.ptr, "finally", 7) == 0) return TokKind::KW_FINALLY;
            break;
        case 'g': if (s.len == 6 && prism::rt::mem_cmp(s.ptr, "global", 6) == 0) return TokKind::KW_GLOBAL; break;
        case 'i':
            if (s.len == 2 && s.ptr[1] == 'f') return TokKind::KW_IF;
            if (s.len == 2 && s.ptr[1] == 'n') return TokKind::KW_IN;
            if (s.len == 2 && s.ptr[1] == 's') return TokKind::KW_IS;
            if (s.len == 6 && prism::rt::mem_cmp(s.ptr, "import", 6) == 0) return TokKind::KW_IMPORT;
            break;
        case 'l': if (s.len == 6 && prism::rt::mem_cmp(s.ptr, "lambda", 6) == 0) return TokKind::KW_LAMBDA; break;
        case 'n':
            if (s.len == 3 && prism::rt::mem_cmp(s.ptr, "not", 3) == 0) return TokKind::KW_NOT;
            if (s.len == 8 && prism::rt::mem_cmp(s.ptr, "nonlocal", 8) == 0) return TokKind::KW_NONLOCAL;
            break;
        case 'o': if (s.len == 2 && s.ptr[1] == 'r') return TokKind::KW_OR; break;
        case 'p': if (s.len == 4 && prism::rt::mem_cmp(s.ptr, "pass", 4) == 0) return TokKind::KW_PASS; break;
        case 'r':
            if (s.len == 5 && prism::rt::mem_cmp(s.ptr, "raise", 5) == 0) return TokKind::KW_RAISE;
            if (s.len == 6 && prism::rt::mem_cmp(s.ptr, "return", 6) == 0) return TokKind::KW_RETURN;
            break;
        case 't': if (s.len == 3 && prism::rt::mem_cmp(s.ptr, "try", 3) == 0) return TokKind::KW_TRY; break;
        case 'w':
            if (s.len == 4 && prism::rt::mem_cmp(s.ptr, "with", 4) == 0) return TokKind::KW_WITH;
            if (s.len == 5 && prism::rt::mem_cmp(s.ptr, "while", 5) == 0) return TokKind::KW_WHILE;
            break;
        case 'y': if (s.len == 5 && prism::rt::mem_cmp(s.ptr, "yield", 5) == 0) return TokKind::KW_YIELD; break;
        default: break;
    }
    return TokKind::NAME;
}

// Validate UTF-8 and reject lone UTF-16 surrogates (0xD800..0xDFFF).
inline bool validate_utf8_no_surrogates(ByteSpan s) noexcept {
    size_t i = 0;
    while (i + 8u <= s.len) {
        uint64_t w = 0;
        prism::rt::mem_copy(&w, s.ptr + i, 8u);
        if ((w & 0x8080808080808080ULL) == 0ULL &&
            ((w - 0x0101010101010101ULL) & 0x8080808080808080ULL) == 0ULL) {
            i += 8u;
            continue;
        }
        break;
    }
    while (i < s.len) {
        uint8_t b0 = s.ptr[i];
        if (b0 < 0x80u) {
            if (b0 == 0x00u) return false; // CPython rejects literal NUL bytes everywhere
            ++i;
            while (i + 8u <= s.len) {
                uint64_t w = 0;
                prism::rt::mem_copy(&w, s.ptr + i, 8u);
                if ((w & 0x8080808080808080ULL) == 0ULL &&
                    ((w - 0x0101010101010101ULL) & 0x8080808080808080ULL) == 0ULL) {
                    i += 8u;
                    continue;
                }
                break;
            }
            continue;
        }
        if (b0 >= 0xC2u && b0 <= 0xDFu) {
            if (i + 1u >= s.len) return false;
            uint8_t b1 = s.ptr[i + 1u];
            if ((b1 & 0xC0u) != 0x80u) return false;
            i += 2u;
        } else if (b0 >= 0xE0u && b0 <= 0xEFu) {
            if (i + 2u >= s.len) return false;
            uint8_t b1 = s.ptr[i + 1u];
            uint8_t b2 = s.ptr[i + 2u];
            if ((b1 & 0xC0u) != 0x80u || (b2 & 0xC0u) != 0x80u) return false;
            if (b0 == 0xE0u && b1 < 0xA0u) return false;
            if (b0 == 0xEDu && b1 >= 0xA0u) return false; // surrogate
            i += 3u;
        } else if (b0 >= 0xF0u && b0 <= 0xF4u) {
            if (i + 3u >= s.len) return false;
            uint8_t b1 = s.ptr[i + 1u];
            uint8_t b2 = s.ptr[i + 2u];
            uint8_t b3 = s.ptr[i + 3u];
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

// Match Python `re.compile(r"#\s*noqa\s*:\s*[^#\n]*\bS506\b", re.IGNORECASE)` on a COMMENT token.
// Returns: 1 = match, 0 = no match, -1 = ambiguous non-ASCII edge (fail-closed fallback).
// Proof: across all 1,114,112 Unicode code points under Python re.IGNORECASE, '#', 'n', 'o', 'q', 'a',
// ':', '5', '0', '6' match ONLY their ASCII bytes; 's' matches 'S', 's', and U+017F (UTF-8 C5 BF).
inline int match_noqa_s506_comment(const uint8_t* p, size_t n) noexcept {
    if (n < 10 || p[0] != '#') return 0;
    bool has_non_ascii = false;
    bool has_506 = false;
    bool has_noqa = false;
    bool has_colon = false;
    for (size_t i = 0; i < n; ++i) {
        const uint8_t b = p[i];
        if (b >= 0x80u) {
            has_non_ascii = true;
        } else if (b == ':') {
            has_colon = true;
        } else if (b == '5' && i + 2u < n && p[i + 1u] == '0' && p[i + 2u] == '6') {
            has_506 = true;
        } else if ((b == 'n' || b == 'N') && i + 3u < n &&
                   prism::ds::ascii_lower(p[i + 1u]) == 'o' &&
                   prism::ds::ascii_lower(p[i + 2u]) == 'q' &&
                   prism::ds::ascii_lower(p[i + 3u]) == 'a') {
            has_noqa = true;
        }
    }
    if (!has_506 || !has_noqa || !has_colon) return 0;
    auto is_ascii_non_word = [](uint8_t c) noexcept -> bool {
        return c < 0x80u && !is_ascii_ident_cont(c);
    };
    // Python uses _NOQA_S506_RE.search() across the full comment, matching ANY `#` inside!
    for (size_t h = 0; h < n; ++h) {
        if (p[h] == '\n') break;
        if (p[h] != '#') continue;
        size_t i = h + 1u;
        while (i < n && is_ascii_ws(p[i])) ++i;
        if (i + 4u > n) continue;
        if (prism::ds::ascii_lower(p[i]) != 'n' || prism::ds::ascii_lower(p[i + 1u]) != 'o' ||
            prism::ds::ascii_lower(p[i + 2u]) != 'q' || prism::ds::ascii_lower(p[i + 3u]) != 'a') {
            continue;
        }
        i += 4u;
        while (i < n && is_ascii_ws(p[i])) ++i;
        if (i >= n || p[i] != ':') continue;
        ++i;
        for (size_t j = i; j < n; ++j) {
            if (p[j] == '#' || p[j] == '\n') break;
            if (j + 4u <= n && prism::ds::ascii_lower(p[j]) == 's' &&
                p[j + 1u] == '5' && p[j + 2u] == '0' && p[j + 3u] == '6') {
                bool left_ok = (j == 0) || is_ascii_non_word(p[j - 1u]);
                bool right_ok = (j + 4u == n) || is_ascii_non_word(p[j + 4u]);
                if (left_ok && right_ok) return 1;
            } else if (j + 5u <= n && p[j] == 0xC5u && p[j + 1u] == 0xBFu &&
                       p[j + 2u] == '5' && p[j + 3u] == '0' && p[j + 4u] == '6') {
                bool left_ok = (j == 0) || is_ascii_non_word(p[j - 1u]);
                bool right_ok = (j + 5u == n) || is_ascii_non_word(p[j + 5u]);
                if (left_ok && right_ok) return 1;
            }
        }
    }
    return has_non_ascii ? -1 : 0;
}

struct FStrState {
    uint8_t quote;
    uint8_t is_triple;
    uint8_t is_raw;
    uint8_t in_expr;        // 0 = scanning literal middle, 1 = inside {expr}
    uint8_t in_format_spec; // 1 = inside :spec after expr
    uint8_t pad[3];
    int32_t expr_brace_depth; // brace depth inside {expr} (0 = matching `}`)
    int32_t outer_paren_depth;
};

struct CommentSpan {
    uint32_t start;
    uint32_t end;
};

struct LexResult {
    Buf<Token> tokens;
    Buf<uint8_t> str_pool;
    Buf<uint32_t> noqa_s506_lines;
    Buf<uint8_t> code_no_comments;
    bool has_code_no_comments = false;
    bool defects_lex_unsupported = false;

    void clear_for_reuse() noexcept {
        tokens.clear();
        str_pool.clear();
        noqa_s506_lines.clear();
        code_no_comments.clear();
        has_code_no_comments = false;
        defects_lex_unsupported = false;
    }

    ByteSpan token_src(ByteSpan src, const Token& t) const noexcept {
        return ByteSpan{src.ptr + t.src_start, static_cast<size_t>(t.src_end - t.src_start)};
    }
    ByteSpan token_val(const Token& t) const noexcept {
        return ByteSpan{str_pool.data + t.val_off, t.val_len};
    }
};

struct Lexer {
    const uint8_t* src = nullptr;
    size_t len = 0;
    size_t pos = 0;
    uint32_t line = 1u;
    bool at_line_start = true;
    int32_t indent_mode = 0; // 0 = unset, 1 = spaces, 2 = tabs
    bool want_noqa = false;
    bool want_strip_comments = false;

    Buf<uint32_t> indent_stack;
    Buf<FStrState> fstr_stack;
    Buf<CommentSpan> comments;
    int32_t paren_depth = 0;
    bool saw_non_ws_on_logical_line = false;
    bool is_eval_mode = false;
    bool eval_seen_first_tok = false;
    bool allow_pep701 = true;
    bool has_bare_cr = false;
    bool skip_str_decode = false;
    LexResult& out;

    Lexer(ByteSpan s, bool eval_mode, bool w_noqa, bool w_strip, LexResult& r, bool pep701 = true, bool skip_decode = false) noexcept
        : src(s.ptr), len(s.len), want_noqa(w_noqa), want_strip_comments(w_strip),
          is_eval_mode(eval_mode), allow_pep701(pep701), skip_str_decode(skip_decode), out(r) {}

    bool append_pool(const uint8_t* p, size_t n, uint32_t* off, uint32_t* olen) noexcept {
        if (out.str_pool.len > 0xFFFFFFFFu || n > 0xFFFFFFFFu || out.str_pool.len + n > 0xFFFFFFFFu) {
            return false;
        }
        *off = static_cast<uint32_t>(out.str_pool.len);
        *olen = static_cast<uint32_t>(n);
        if (n == 0) return true;
        size_t old = out.str_pool.len;
        if (!out.str_pool.reserve(old + n)) return false;
        prism::rt::mem_copy(out.str_pool.data + old, p, n);
        out.str_pool.len = old + n;
        return true;
    }

    bool emit(TokKind k, uint32_t s0, uint32_t s1, uint32_t l0, uint32_t l1,
              uint8_t num_k = 0, uint16_t flags = 0, uint32_t voff = 0, uint32_t vlen = 0) noexcept {
        Token t{};
        t.kind = k;
        t.num_kind = num_k;
        t.flags = flags;
        t.line = l0;
        t.end_line = l1;
        t.src_start = s0;
        t.src_end = s1;
        t.val_off = voff;
        t.val_len = vlen;
        return out.tokens.push(t);
    }

    bool in_fstr_literal() const noexcept {
        return fstr_stack.len > 0 && fstr_stack.data[fstr_stack.len - 1u].in_expr == 0u;
    }

    bool append_utf8_cp(Buf<uint8_t>& dst, uint32_t cp) noexcept {
        return prism::ds::utf8_append(dst, cp);
    }

    PrismStatus record_comment(uint32_t cstart, uint32_t cend, uint32_t cline) noexcept {
        if (want_strip_comments) {
            if (!comments.push(CommentSpan{cstart, cend})) return PRISM_ERR_NOMEM;
        }
        if (want_noqa && !out.defects_lex_unsupported) {
            int m = match_noqa_s506_comment(src + cstart, cend - cstart);
            if (m < 0) {
                out.defects_lex_unsupported = true;
            } else if (m > 0) {
                if (out.noqa_s506_lines.len == 0 ||
                    out.noqa_s506_lines.data[out.noqa_s506_lines.len - 1u] != cline) {
                    if (!out.noqa_s506_lines.push(cline)) return PRISM_ERR_NOMEM;
                }
            }
        }
        return PRISM_OK;
    }

    void advance_newline() noexcept {
        if (pos < len && src[pos] == '\r') {
            ++pos;
            if (pos < len && src[pos] == '\n') ++pos;
            else has_bare_cr = true;
        } else if (pos < len && src[pos] == '\n') {
            ++pos;
        }
        ++line;
    }

    PrismStatus decode_escape(bool is_bytes, Buf<uint8_t>* dst, bool* emitted_any = nullptr) noexcept {
        if (pos >= len) return PRISM_ERR_UNSUPPORTED;
        uint8_t c = src[pos];
        if (c == '\r' || c == '\n') {
            advance_newline();
            return PRISM_OK;
        }
        ++pos;
        auto put1 = [&](uint8_t b) noexcept -> PrismStatus {
            if (emitted_any) *emitted_any = true;
            if (!dst) return PRISM_OK;
            return dst->push(b) ? PRISM_OK : PRISM_ERR_NOMEM;
        };
        auto put2 = [&](uint8_t b0, uint8_t b1) noexcept -> PrismStatus {
            if (emitted_any) *emitted_any = true;
            if (!dst) return PRISM_OK;
            return (dst->push(b0) && dst->push(b1)) ? PRISM_OK : PRISM_ERR_NOMEM;
        };
        auto put_cp = [&](uint32_t cp) noexcept -> PrismStatus {
            if (emitted_any) *emitted_any = true;
            if (!dst) return PRISM_OK;
            return append_utf8_cp(*dst, cp) ? PRISM_OK : PRISM_ERR_NOMEM;
        };
        switch (c) {
            case '\\': return put1('\\');
            case '\'': return put1('\'');
            case '"':  return put1('"');
            case 'a':  return put1('\a');
            case 'b':  return put1('\b');
            case 'f':  return put1('\f');
            case 'n':  return put1('\n');
            case 'r':  return put1('\r');
            case 't':  return put1('\t');
            case 'v':  return put1('\v');
            case 'x': {
                if (pos + 2u > len) return PRISM_ERR_UNSUPPORTED;
                int h1 = hex_val(src[pos]), h2 = hex_val(src[pos + 1u]);
                if (h1 < 0 || h2 < 0) return PRISM_ERR_UNSUPPORTED;
                pos += 2u;
                uint32_t v = static_cast<uint32_t>((h1 << 4) | h2);
                if (is_bytes) return put1(static_cast<uint8_t>(v));
                return put_cp(v);
            }
            case 'u': {
                if (is_bytes) return put2('\\', 'u');
                if (pos + 4u > len) return PRISM_ERR_UNSUPPORTED;
                uint32_t v = 0;
                for (int k = 0; k < 4; ++k) {
                    int h = hex_val(src[pos + k]);
                    if (h < 0) return PRISM_ERR_UNSUPPORTED;
                    v = (v << 4) | static_cast<uint32_t>(h);
                }
                if (v >= 0xD800u && v <= 0xDFFFu) return PRISM_ERR_UNSUPPORTED; // lone surrogate
                pos += 4u;
                return put_cp(v);
            }
            case 'U': {
                if (is_bytes) return put2('\\', 'U');
                if (pos + 8u > len) return PRISM_ERR_UNSUPPORTED;
                uint32_t v = 0;
                for (int k = 0; k < 8; ++k) {
                    int h = hex_val(src[pos + k]);
                    if (h < 0) return PRISM_ERR_UNSUPPORTED;
                    v = (v << 4) | static_cast<uint32_t>(h);
                }
                if (v > 0x10FFFFu || (v >= 0xD800u && v <= 0xDFFFu)) return PRISM_ERR_UNSUPPORTED;
                pos += 8u;
                return put_cp(v);
            }
            case 'N':
                if (!is_bytes) return PRISM_ERR_UNSUPPORTED; // \N{name} fallback
                return put2('\\', 'N');
            default:
                if (is_oct_digit(c)) {
                    uint32_t v = static_cast<uint32_t>(c - '0');
                    for (int k = 0; k < 2 && pos < len && is_oct_digit(src[pos]); ++k) {
                        v = (v << 3) | static_cast<uint32_t>(src[pos++] - '0');
                    }
                    if (is_bytes) return put1(static_cast<uint8_t>(v & 0xFFu));
                    return put_cp(v);
                }
                if (is_bytes && c >= 0x80u) return PRISM_ERR_UNSUPPORTED;
                return put2('\\', c);
        }
    }

    PrismStatus scan_normal_string(uint32_t s0, uint32_t l0, uint8_t q, bool is_triple, bool is_raw, bool is_bytes, bool is_lower_u = false) noexcept {
        Buf<uint8_t>* dst = skip_str_decode ? nullptr : &out.str_pool;
        const size_t start_off = out.str_pool.len;
        if (dst && start_off > 0xFFFFFFFFu) return PRISM_ERR_NOMEM;
        const uint16_t u_fl = is_lower_u ? 8u : 0u;
        while (pos < len) {
            uint8_t c = src[pos];
            if (is_triple) {
                if (c == q && pos + 2u < len && src[pos + 1u] == q && src[pos + 2u] == q) {
                    pos += 3u;
                    uint32_t voff = 0u, vlen = 0u;
                    if (dst) {
                        if (out.str_pool.len > 0xFFFFFFFFu) return PRISM_ERR_NOMEM;
                        voff = static_cast<uint32_t>(start_off);
                        vlen = static_cast<uint32_t>(out.str_pool.len - start_off);
                    }
                    uint16_t fl = static_cast<uint16_t>((is_triple ? 2u : 0u) | (is_raw ? 4u : 0u) | u_fl);
                    return emit(is_bytes ? TokKind::BYTES : TokKind::STRING, s0, static_cast<uint32_t>(pos), l0, line, 0, fl, voff, vlen)
                        ? PRISM_OK : PRISM_ERR_NOMEM;
                }
                if (c == '\r' || c == '\n') {
                    if (fstr_stack.len > 0 && !allow_pep701) return PRISM_ERR_UNSUPPORTED;
                    advance_newline();
                    if (dst && !dst->push('\n')) return PRISM_ERR_NOMEM;
                    continue;
                }
            } else {
                if (c == q) {
                    ++pos;
                    uint32_t voff = 0u, vlen = 0u;
                    if (dst) {
                        if (out.str_pool.len > 0xFFFFFFFFu) return PRISM_ERR_NOMEM;
                        voff = static_cast<uint32_t>(start_off);
                        vlen = static_cast<uint32_t>(out.str_pool.len - start_off);
                    }
                    uint16_t fl = static_cast<uint16_t>((is_raw ? 4u : 0u) | u_fl);
                    return emit(is_bytes ? TokKind::BYTES : TokKind::STRING, s0, static_cast<uint32_t>(pos), l0, line, 0, fl, voff, vlen)
                        ? PRISM_OK : PRISM_ERR_NOMEM;
                }
                if (c == '\r' || c == '\n') return PRISM_ERR_UNSUPPORTED;
            }
            if (c == '\\') {
                if (fstr_stack.len > 0 && !allow_pep701) return PRISM_ERR_UNSUPPORTED;
                ++pos;
                if (pos >= len) return PRISM_ERR_UNSUPPORTED;
                if (is_raw) {
                    if (src[pos] == '\r' || src[pos] == '\n') {
                        if (dst && !dst->push('\\')) return PRISM_ERR_NOMEM;
                        advance_newline();
                        if (dst && !dst->push('\n')) return PRISM_ERR_NOMEM;
                    } else {
                        if (is_bytes && src[pos] >= 0x80u) return PRISM_ERR_UNSUPPORTED;
                        if (dst && (!dst->push('\\') || !dst->push(src[pos]))) return PRISM_ERR_NOMEM;
                        ++pos;
                    }
                } else {
                    PrismStatus st = decode_escape(is_bytes, dst);
                    if (st != PRISM_OK) return st;
                }
            } else if (c == q) {
                // Single/double quote inside triple-quoted string (not closing triple)
                if (dst && !dst->push(c)) return PRISM_ERR_NOMEM;
                ++pos;
            } else {
                size_t run = pos;
                if (is_bytes) {
                    while (run < len) {
                        uint8_t rc = src[run];
                        if (rc == q || rc == '\\' || rc == '\r' || rc == '\n') break;
                        if (rc >= 0x80u) return PRISM_ERR_UNSUPPORTED;
                        ++run;
                    }
                } else {
                    while (run < len) {
                        uint8_t rc = src[run];
                        if (rc == q || rc == '\\' || rc == '\r' || rc == '\n') break;
                        ++run;
                    }
                }
                size_t rlen = run - pos;
                if (dst && rlen > 0u) {
                    if (dst->len > 0xFFFFFFFFu || rlen > 0xFFFFFFFFu || dst->len + rlen > 0xFFFFFFFFu) {
                        return PRISM_ERR_NOMEM;
                    }
                    size_t old = dst->len;
                    if (!dst->reserve(old + rlen)) return PRISM_ERR_NOMEM;
                    prism::rt::mem_copy(dst->data + old, src + pos, rlen);
                    dst->len = old + rlen;
                }
                pos = run;
            }
        }
        return PRISM_ERR_UNSUPPORTED; // unterminated string
    }

    PrismStatus scan_fstring_middle() noexcept {
        if (fstr_stack.len == 0) return PRISM_ERR_INTERNAL;
        FStrState& st = fstr_stack.data[fstr_stack.len - 1u];
        const uint8_t q = st.quote;
        const bool is_triple = st.is_triple != 0;
        const bool is_raw = st.is_raw != 0;
        const bool in_spec = st.in_format_spec != 0;

        uint32_t s0 = static_cast<uint32_t>(pos);
        uint32_t l0 = line;
        Buf<uint8_t>* dst = skip_str_decode ? nullptr : &out.str_pool;
        const size_t start_off = out.str_pool.len;
        if (dst && start_off > 0xFFFFFFFFu) return PRISM_ERR_NOMEM;
        bool has_content = false;

        auto flush_mid = [&](uint32_t end_pos) noexcept -> bool {
            if (!has_content) return true;
            uint32_t voff = 0u, vlen = 0u;
            if (dst) {
                if (out.str_pool.len > 0xFFFFFFFFu) return false;
                voff = static_cast<uint32_t>(start_off);
                vlen = static_cast<uint32_t>(out.str_pool.len - start_off);
            }
            return emit(TokKind::FSTRING_MIDDLE, s0, end_pos, l0, line, 0, 0, voff, vlen);
        };

        while (pos < len) {
            uint8_t c = src[pos];
            if (is_triple) {
                if (c == q && pos + 2u < len && src[pos + 1u] == q && src[pos + 2u] == q) {
                    if (!flush_mid(static_cast<uint32_t>(pos))) return PRISM_ERR_NOMEM;
                    uint32_t es = static_cast<uint32_t>(pos);
                    pos += 3u;
                    bool was_spec = in_spec;
                    if (was_spec) {
                        // Unterminated format spec before closing quote -> syntax error
                        return PRISM_ERR_UNSUPPORTED;
                    }
                    fstr_stack.len -= 1u;
                    return emit(TokKind::FSTRING_END, es, static_cast<uint32_t>(pos), line, line)
                        ? PRISM_OK : PRISM_ERR_NOMEM;
                }
                if (c == '\r' || c == '\n') {
                    if (fstr_stack.len > 1u && !allow_pep701) return PRISM_ERR_UNSUPPORTED;
                    advance_newline();
                    has_content = true;
                    if (dst && !dst->push('\n')) return PRISM_ERR_NOMEM;
                    continue;
                }
            } else {
                if (c == q) {
                    if (in_spec) return PRISM_ERR_UNSUPPORTED;
                    if (!flush_mid(static_cast<uint32_t>(pos))) return PRISM_ERR_NOMEM;
                    uint32_t es = static_cast<uint32_t>(pos);
                    ++pos;
                    fstr_stack.len -= 1u;
                    return emit(TokKind::FSTRING_END, es, static_cast<uint32_t>(pos), line, line)
                        ? PRISM_OK : PRISM_ERR_NOMEM;
                }
                if (c == '\r' || c == '\n') return PRISM_ERR_UNSUPPORTED;
            }
            if (c == '{') {
                if (!in_spec && pos + 1u < len && src[pos + 1u] == '{') {
                    has_content = true;
                    if (dst && !dst->push('{')) return PRISM_ERR_NOMEM;
                    pos += 2u;
                    continue;
                }
                if (!flush_mid(static_cast<uint32_t>(pos))) return PRISM_ERR_NOMEM;
                uint32_t bs = static_cast<uint32_t>(pos);
                ++pos;
                st.in_expr = 1u;
                st.expr_brace_depth = 0;
                st.outer_paren_depth = paren_depth;
                return emit(TokKind::LBRACE, bs, bs + 1u, line, line) ? PRISM_OK : PRISM_ERR_NOMEM;
            }
            if (c == '}') {
                if (in_spec) {
                    // Ends enclosing format spec!
                    if (!flush_mid(static_cast<uint32_t>(pos))) return PRISM_ERR_NOMEM;
                    uint32_t bs = static_cast<uint32_t>(pos);
                    ++pos;
                    st.in_format_spec = 0u;
                    st.in_expr = 0u;
                    return emit(TokKind::RBRACE, bs, bs + 1u, line, line) ? PRISM_OK : PRISM_ERR_NOMEM;
                }
                if (pos + 1u < len && src[pos + 1u] == '}') {
                    has_content = true;
                    if (dst && !dst->push('}')) return PRISM_ERR_NOMEM;
                    pos += 2u;
                    continue;
                }
                return PRISM_ERR_UNSUPPORTED;
            }
            if (c == '\\') {
                if (fstr_stack.len > 1u && !allow_pep701) return PRISM_ERR_UNSUPPORTED;
                ++pos;
                if (pos >= len) return PRISM_ERR_UNSUPPORTED;
                // In Python f-strings (raw & non-raw, Py3.10-3.15), `\` never escapes `{` or `}`:
                // emit literal `\` and leave `{` or `}` for the next iteration (`{{`/`}}`/`{expr}`).
                if (src[pos] == '{' || src[pos] == '}') {
                    has_content = true;
                    if (dst && !dst->push('\\')) return PRISM_ERR_NOMEM;
                    continue;
                }
                if (is_raw) {
                    has_content = true;
                    if (src[pos] == '\r' || src[pos] == '\n') {
                        if (dst && !dst->push('\\')) return PRISM_ERR_NOMEM;
                        advance_newline();
                        if (dst && !dst->push('\n')) return PRISM_ERR_NOMEM;
                    } else {
                        if (dst && (!dst->push('\\') || !dst->push(src[pos]))) return PRISM_ERR_NOMEM;
                        ++pos;
                    }
                } else {
                    PrismStatus dst_st = decode_escape(false, dst, &has_content);
                    if (dst_st != PRISM_OK) return dst_st;
                }
            } else {
                has_content = true;
                if (dst && !dst->push(c)) return PRISM_ERR_NOMEM;
                ++pos;
            }
        }
        return PRISM_ERR_UNSUPPORTED;
    }

    static bool check_underscores(const uint8_t* p, size_t lo, size_t hi) noexcept {
        if (lo >= hi) return true;
        if (p[lo] == '_' || p[hi - 1u] == '_') return false;
        for (size_t i = lo; i + 1u < hi; ++i) {
            if (p[i] == '_' && p[i + 1u] == '_') return false;
        }
        return true;
    }

    PrismStatus scan_number(uint32_t s0, uint32_t l0) noexcept {
        uint8_t nkind = NUM_INT;
        if (src[pos] == '0' && pos + 1u < len) {
            uint8_t nx = prism::ds::ascii_lower(src[pos + 1u]);
            if (nx == 'x') {
                pos += 2u;
                size_t ds0 = pos, digs = 0;
                while (pos < len && (is_hex_digit(src[pos]) || src[pos] == '_')) {
                    if (is_hex_digit(src[pos])) ++digs;
                    ++pos;
                }
                if (digs == 0 || src[pos - 1u] == '_') return PRISM_ERR_UNSUPPORTED;
                for (size_t i = ds0; i + 1u < pos; ++i) {
                    if (src[i] == '_' && src[i + 1u] == '_') return PRISM_ERR_UNSUPPORTED;
                }
                if (pos < len && (is_ascii_ident_start(src[pos]) || is_ascii_digit(src[pos]) || src[pos] >= 0x80u)) {
                    return PRISM_ERR_UNSUPPORTED;
                }
                return emit(TokKind::NUMBER, s0, static_cast<uint32_t>(pos), l0, line, NUM_INT) ? PRISM_OK : PRISM_ERR_NOMEM;
            } else if (nx == 'o') {
                pos += 2u;
                size_t ds0 = pos, digs = 0;
                while (pos < len && (is_oct_digit(src[pos]) || src[pos] == '_')) {
                    if (is_oct_digit(src[pos])) ++digs;
                    ++pos;
                }
                if (digs == 0 || src[pos - 1u] == '_') return PRISM_ERR_UNSUPPORTED;
                for (size_t i = ds0; i + 1u < pos; ++i) {
                    if (src[i] == '_' && src[i + 1u] == '_') return PRISM_ERR_UNSUPPORTED;
                }
                if (pos < len && (is_ascii_ident_start(src[pos]) || is_ascii_digit(src[pos]) || src[pos] >= 0x80u)) {
                    return PRISM_ERR_UNSUPPORTED;
                }
                return emit(TokKind::NUMBER, s0, static_cast<uint32_t>(pos), l0, line, NUM_INT) ? PRISM_OK : PRISM_ERR_NOMEM;
            } else if (nx == 'b') {
                pos += 2u;
                size_t ds0 = pos, digs = 0;
                while (pos < len && (is_bin_digit(src[pos]) || src[pos] == '_')) {
                    if (is_bin_digit(src[pos])) ++digs;
                    ++pos;
                }
                if (digs == 0 || src[pos - 1u] == '_') return PRISM_ERR_UNSUPPORTED;
                for (size_t i = ds0; i + 1u < pos; ++i) {
                    if (src[i] == '_' && src[i + 1u] == '_') return PRISM_ERR_UNSUPPORTED;
                }
                if (pos < len && (is_ascii_ident_start(src[pos]) || is_ascii_digit(src[pos]) || src[pos] >= 0x80u)) {
                    return PRISM_ERR_UNSUPPORTED;
                }
                return emit(TokKind::NUMBER, s0, static_cast<uint32_t>(pos), l0, line, NUM_INT) ? PRISM_OK : PRISM_ERR_NOMEM;
            }
        }
        size_t int_start = pos;
        while (pos < len && (is_ascii_digit(src[pos]) || src[pos] == '_')) ++pos;
        size_t int_end = pos;
        if (!check_underscores(src, int_start, int_end)) return PRISM_ERR_UNSUPPORTED;
        if (pos < len && src[pos] == '.') {
            nkind = NUM_FLOAT;
            ++pos;
            size_t frac_start = pos;
            while (pos < len && (is_ascii_digit(src[pos]) || src[pos] == '_')) ++pos;
            if (!check_underscores(src, frac_start, pos)) return PRISM_ERR_UNSUPPORTED;
        }
        if (pos < len && (src[pos] == 'e' || src[pos] == 'E')) {
            nkind = NUM_FLOAT;
            ++pos;
            if (pos < len && (src[pos] == '+' || src[pos] == '-')) ++pos;
            size_t exp_start = pos, digs = 0;
            while (pos < len && (is_ascii_digit(src[pos]) || src[pos] == '_')) {
                if (is_ascii_digit(src[pos])) ++digs;
                ++pos;
            }
            if (digs == 0 || !check_underscores(src, exp_start, pos)) return PRISM_ERR_UNSUPPORTED;
        }
        if (pos < len && (src[pos] == 'j' || src[pos] == 'J')) {
            nkind = NUM_IMAG;
            ++pos;
        }
        if (nkind == NUM_INT && int_end > int_start && src[int_start] == '0') {
            for (size_t i = int_start + 1u; i < int_end; ++i) {
                if (src[i] != '0' && src[i] != '_') return PRISM_ERR_UNSUPPORTED;
            }
        }
        if (pos < len && (is_ascii_ident_start(src[pos]) || src[pos] >= 0x80u)) return PRISM_ERR_UNSUPPORTED;
        return emit(TokKind::NUMBER, s0, static_cast<uint32_t>(pos), l0, line, nkind) ? PRISM_OK : PRISM_ERR_NOMEM;
    }

    PrismStatus lex() noexcept {
        if (!validate_utf8_no_surrogates(ByteSpan{src, len})) return PRISM_ERR_UNSUPPORTED;
        if (!indent_stack.push(0u)) return PRISM_ERR_NOMEM;

        // Reject leading UTF-8 BOM to match CPython ast.parse(str) (extract_skeleton strips BOM before entry).
        if (len >= 3u && src[0] == 0xEFu && src[1] == 0xBBu && src[2] == 0xBFu) {
            return PRISM_ERR_UNSUPPORTED;
        }
        if (len > 0xFFFFFFFFu) return PRISM_ERR_OVERFLOW;
        if (len >= 64u) {
            size_t est_toks = len / 5u + 16u;
            if (est_toks > 32768u) est_toks = 32768u;
            if (!out.tokens.reserve(est_toks)) return PRISM_ERR_NOMEM;
        }

        while (pos < len) {
            if (in_fstr_literal()) {
                PrismStatus st = scan_fstring_middle();
                if (st != PRISM_OK) return st;
                continue;
            }

            // Eval-mode line-start check matching CPython ast.parse(src, mode="eval"):
            // skip blank/comment lines; `\f` resets col to 0; reject col > 0 on token lines and
            // on trailing whitespace-only lines after the first token; fail closed on `\` at line start.
            if (is_eval_mode && at_line_start && paren_depth == 0 && fstr_stack.len == 0) {
                uint32_t col = 0u;
                while (pos < len) {
                    uint8_t ch = src[pos];
                    if (ch == ' ') { ++col; ++pos; }
                    else if (ch == '\t') { col = (col + 8u) & ~7u; ++pos; }
                    else if (ch == '\f') { col = 0u; ++pos; }
                    else break;
                }
                if (pos >= len) {
                    if (eval_seen_first_tok && col > 0u) return PRISM_ERR_UNSUPPORTED;
                    break;
                }
                uint8_t ch = src[pos];
                if (ch == '#') {
                    uint32_t cs = static_cast<uint32_t>(pos);
                    uint32_t cl = line;
                    while (pos < len && src[pos] != '\n' && src[pos] != '\r') ++pos;
                    PrismStatus st = record_comment(cs, static_cast<uint32_t>(pos), cl);
                    if (st != PRISM_OK) return st;
                    if (pos < len) advance_newline();
                    continue;
                }
                if (ch == '\r' || ch == '\n') {
                    advance_newline();
                    continue;
                }
                if (ch == '\\' || col > 0u) return PRISM_ERR_UNSUPPORTED;
                at_line_start = false;
                eval_seen_first_tok = true;
            }

            // Indentation handling at start of physical/logical line
            if (at_line_start && paren_depth == 0 && fstr_stack.len == 0 && !is_eval_mode) {
                uint32_t col = 0u;
                bool saw_sp = false, saw_tab = false;
                while (pos < len) {
                    uint8_t c = src[pos];
                    if (c == ' ') { ++col; ++pos; saw_sp = true; }
                    else if (c == '\t') { col = (col + 8u) & ~7u; ++pos; saw_tab = true; }
                    else if (c == '\f') { return PRISM_ERR_UNSUPPORTED; }
                    else break;
                }
                if (pos >= len) break;
                uint8_t c = src[pos];
                if (c == '#') {
                    uint32_t cs = static_cast<uint32_t>(pos);
                    uint32_t cl = line;
                    while (pos < len && src[pos] != '\n' && src[pos] != '\r') ++pos;
                    PrismStatus st = record_comment(cs, static_cast<uint32_t>(pos), cl);
                    if (st != PRISM_OK) return st;
                    if (pos < len) advance_newline();
                    continue;
                }
                if (c == '\r' || c == '\n') {
                    advance_newline();
                    continue;
                }
                if (c == '\\' && pos + 1u < len && (src[pos + 1u] == '\n' || src[pos + 1u] == '\r')) {
                    if (col > 0u) return PRISM_ERR_UNSUPPORTED;
                    ++pos;
                    advance_newline();
                    if (pos >= len) return PRISM_ERR_UNSUPPORTED;
                    continue;
                }
                if (saw_sp && saw_tab) return PRISM_ERR_UNSUPPORTED;
                if (col > 0) {
                    int32_t mode = saw_tab ? 2 : 1;
                    if (indent_mode == 0) indent_mode = mode;
                    else if (indent_mode != mode) return PRISM_ERR_UNSUPPORTED;
                }
                uint32_t top = indent_stack.data[indent_stack.len - 1u];
                if (col > top) {
                    if (!indent_stack.push(col)) return PRISM_ERR_NOMEM;
                    if (!emit(TokKind::INDENT, static_cast<uint32_t>(pos), static_cast<uint32_t>(pos), line, line)) {
                        return PRISM_ERR_NOMEM;
                    }
                } else if (col < top) {
                    while (indent_stack.len > 1u && indent_stack.data[indent_stack.len - 1u] > col) {
                        indent_stack.len -= 1u;
                        if (!emit(TokKind::DEDENT, static_cast<uint32_t>(pos), static_cast<uint32_t>(pos), line, line)) {
                            return PRISM_ERR_NOMEM;
                        }
                    }
                    if (indent_stack.data[indent_stack.len - 1u] != col) return PRISM_ERR_UNSUPPORTED;
                }
                at_line_start = false;
                saw_non_ws_on_logical_line = false;
            }

            // Skip horizontal whitespace
            while (pos < len && (src[pos] == ' ' || src[pos] == '\t' || src[pos] == '\f')) {
                ++pos;
            }
            if (pos >= len) break;

            uint8_t c = src[pos];
            uint32_t s0 = static_cast<uint32_t>(pos);
            uint32_t l0 = line;

            // Comment
            if (c == '#') {
                if (fstr_stack.len > 0 && !allow_pep701) return PRISM_ERR_UNSUPPORTED;
                while (pos < len && src[pos] != '\n' && src[pos] != '\r') ++pos;
                PrismStatus st = record_comment(s0, static_cast<uint32_t>(pos), l0);
                if (st != PRISM_OK) return st;
                continue;
            }

            // Backslash line continuation
            if (c == '\\') {
                if (fstr_stack.len > 0 && !allow_pep701) return PRISM_ERR_UNSUPPORTED;
                ++pos;
                if (pos >= len || (src[pos] != '\r' && src[pos] != '\n')) return PRISM_ERR_UNSUPPORTED;
                advance_newline();
                if (pos >= len) return PRISM_ERR_UNSUPPORTED;
                continue;
            }

            // Newline
            if (c == '\r' || c == '\n') {
                if (fstr_stack.len > 0 && !allow_pep701) return PRISM_ERR_UNSUPPORTED;
                advance_newline();
                if (paren_depth == 0 && (fstr_stack.len == 0)) {
                    if (saw_non_ws_on_logical_line) {
                        if (!emit(TokKind::NEWLINE, s0, static_cast<uint32_t>(pos), l0, l0)) return PRISM_ERR_NOMEM;
                    }
                    at_line_start = true;
                    saw_non_ws_on_logical_line = false;
                }
                continue;
            }

            // String / bytes / f-string prefix check
            if (c == '\'' || c == '"' ||
                ((c == 'r' || c == 'R' || c == 'b' || c == 'B' || c == 'u' || c == 'U' || c == 'f' || c == 'F' || c == 't' || c == 'T') &&
                 pos + 1u < len && (src[pos + 1u] == '\'' || src[pos + 1u] == '"' ||
                 ((pos + 2u < len) && (src[pos + 2u] == '\'' || src[pos + 2u] == '"'))))) {
                bool is_raw = false, is_bytes = false, is_f = false, is_t = false, is_u = false;
                size_t p = pos;
                int plen = 0;
                while (p < len && plen < 2) {
                    uint8_t lc = prism::ds::ascii_lower(src[p]);
                    if (lc == 'r' && !is_raw) { is_raw = true; ++p; ++plen; }
                    else if (lc == 'b' && !is_bytes) { is_bytes = true; ++p; ++plen; }
                    else if (lc == 'f' && !is_f) { is_f = true; ++p; ++plen; }
                    else if (lc == 'u' && !is_u) { is_u = true; ++p; ++plen; }
                    else if (lc == 't' && !is_t) { is_t = true; ++p; ++plen; }
                    else break;
                }
                if (p < len && (src[p] == '\'' || src[p] == '"')) {
                    if (is_t || (is_bytes && (is_f || is_u)) || (is_u && (is_raw || is_f))) {
                        return PRISM_ERR_UNSUPPORTED;
                    }
                    saw_non_ws_on_logical_line = true;
                    uint8_t q = src[p];
                    bool is_triple = (p + 2u < len && src[p + 1u] == q && src[p + 2u] == q);
                    if (!allow_pep701 && fstr_stack.len > 0) {
                        for (size_t fi = 0; fi < fstr_stack.len; ++fi) {
                            if (fstr_stack.data[fi].quote == q && (!fstr_stack.data[fi].is_triple || is_triple)) {
                                return PRISM_ERR_UNSUPPORTED;
                            }
                        }
                    }
                    pos = p + (is_triple ? 3u : 1u);
                    if (is_f) {
                        if (fstr_stack.len >= 32u) return PRISM_ERR_UNSUPPORTED;
                        FStrState fs{};
                        fs.quote = q;
                        fs.is_triple = is_triple ? 1u : 0u;
                        fs.is_raw = is_raw ? 1u : 0u;
                        fs.in_expr = 0u;
                        fs.in_format_spec = 0u;
                        fs.expr_brace_depth = 0;
                        fs.outer_paren_depth = paren_depth;
                        if (!fstr_stack.push(fs)) return PRISM_ERR_NOMEM;
                        uint16_t fl = static_cast<uint16_t>((is_triple ? 2u : 0u) | (is_raw ? 4u : 0u));
                        if (!emit(TokKind::FSTRING_START, s0, static_cast<uint32_t>(pos), l0, l0, 0, fl)) return PRISM_ERR_NOMEM;
                        continue;
                    }
                    PrismStatus st = scan_normal_string(s0, l0, q, is_triple, is_raw, is_bytes, is_u && src[s0] == 'u');
                    if (st != PRISM_OK) return st;
                    continue;
                }
            }

            // Identifier / keyword (strictly ASCII for NFKC parity)
            if (is_ascii_ident_start(c)) {
                ++pos;
                while (pos < len && is_ascii_ident_cont(src[pos])) ++pos;
                if (pos < len && src[pos] >= 0x80u) return PRISM_ERR_UNSUPPORTED;
                saw_non_ws_on_logical_line = true;
                TokKind kk = lookup_keyword(ByteSpan{src + s0, pos - s0});
                if (!emit(kk, s0, static_cast<uint32_t>(pos), l0, l0)) return PRISM_ERR_NOMEM;
                continue;
            }
            if (c >= 0x80u) return PRISM_ERR_UNSUPPORTED; // non-ASCII identifier

            // Number
            if (is_ascii_digit(c) || (c == '.' && pos + 1u < len && is_ascii_digit(src[pos + 1u]))) {
                saw_non_ws_on_logical_line = true;
                PrismStatus st = scan_number(s0, l0);
                if (st != PRISM_OK) return st;
                continue;
            }

            // Track f-string brace closing & format spec transitions (paren_depth handles nested {}, [], ())
            if (fstr_stack.len > 0 && fstr_stack.data[fstr_stack.len - 1u].in_expr != 0u) {
                FStrState& fs = fstr_stack.data[fstr_stack.len - 1u];
                if (paren_depth == fs.outer_paren_depth) {
                    if (c == ':') {
                        if (fs.in_format_spec != 0u) return PRISM_ERR_UNSUPPORTED; // nested format spec in format spec
                        ++pos;
                        fs.in_expr = 0u;
                        fs.in_format_spec = 1u;
                        if (!emit(TokKind::COLON, s0, s0 + 1u, l0, l0)) return PRISM_ERR_NOMEM;
                        continue;
                    }
                    if (c == '}') {
                        ++pos;
                        fs.in_expr = 0u;
                        // Keep fs.in_format_spec intact when closing a nested `{width}` inside `:spec`
                        if (!emit(TokKind::RBRACE, s0, s0 + 1u, l0, l0)) return PRISM_ERR_NOMEM;
                        continue;
                    }
                }
            }

            saw_non_ws_on_logical_line = true;
            uint8_t c1 = (pos + 1u < len) ? src[pos + 1u] : 0u;
            uint8_t c2 = (pos + 2u < len) ? src[pos + 2u] : 0u;

            // 3-char operators
            if (c == '.' && c1 == '.' && c2 == '.') { pos += 3u; if (!emit(TokKind::ELLIPSIS, s0, s0 + 3u, l0, l0)) return PRISM_ERR_NOMEM; continue; }
            if (c == '*' && c1 == '*' && c2 == '=') { pos += 3u; if (!emit(TokKind::DOUBLESTAREQ, s0, s0 + 3u, l0, l0)) return PRISM_ERR_NOMEM; continue; }
            if (c == '/' && c1 == '/' && c2 == '=') { pos += 3u; if (!emit(TokKind::DOUBLESLASHEQ, s0, s0 + 3u, l0, l0)) return PRISM_ERR_NOMEM; continue; }
            if (c == '<' && c1 == '<' && c2 == '=') { pos += 3u; if (!emit(TokKind::LSHIFTEQ, s0, s0 + 3u, l0, l0)) return PRISM_ERR_NOMEM; continue; }
            if (c == '>' && c1 == '>' && c2 == '=') { pos += 3u; if (!emit(TokKind::RSHIFTEQ, s0, s0 + 3u, l0, l0)) return PRISM_ERR_NOMEM; continue; }

            // 2-char operators
            TokKind k2 = TokKind::ENDMARKER;
            switch (c) {
                case '-': if (c1 == '>') k2 = TokKind::ARROW; else if (c1 == '=') k2 = TokKind::MINUSEQ; break;
                case ':': if (c1 == '=') k2 = TokKind::COLONEQ; break;
                case '+': if (c1 == '=') k2 = TokKind::PLUSEQ; break;
                case '*': if (c1 == '*') k2 = TokKind::DOUBLESTAR; else if (c1 == '=') k2 = TokKind::STAREQ; break;
                case '/': if (c1 == '/') k2 = TokKind::DOUBLESLASH; else if (c1 == '=') k2 = TokKind::SLASHEQ; break;
                case '%': if (c1 == '=') k2 = TokKind::PERCENTEQ; break;
                case '@': if (c1 == '=') k2 = TokKind::ATEQ; break;
                case '|': if (c1 == '=') k2 = TokKind::PIPEEQ; break;
                case '&': if (c1 == '=') k2 = TokKind::AMPEQ; break;
                case '^': if (c1 == '=') k2 = TokKind::CARETEQ; break;
                case '<': if (c1 == '<') k2 = TokKind::LSHIFT; else if (c1 == '=') k2 = TokKind::LTE; break;
                case '>': if (c1 == '>') k2 = TokKind::RSHIFT; else if (c1 == '=') k2 = TokKind::GTE; break;
                case '=': if (c1 == '=') k2 = TokKind::EQEQ; break;
                case '!': if (c1 == '=') k2 = TokKind::NOTEQ; break;
                default: break;
            }
            if (k2 != TokKind::ENDMARKER) {
                pos += 2u;
                if (!emit(k2, s0, s0 + 2u, l0, l0)) return PRISM_ERR_NOMEM;
                continue;
            }

            // 1-char operators/delimiters
            TokKind k1 = TokKind::ENDMARKER;
            switch (c) {
                case '(': k1 = TokKind::LPAR; ++paren_depth; break;
                case ')': k1 = TokKind::RPAR; if (paren_depth > 0) --paren_depth; break;
                case '[': k1 = TokKind::LSQB; ++paren_depth; break;
                case ']': k1 = TokKind::RSQB; if (paren_depth > 0) --paren_depth; break;
                case '{': k1 = TokKind::LBRACE; ++paren_depth; break;
                case '}': k1 = TokKind::RBRACE; if (paren_depth > 0) --paren_depth; break;
                case ',': k1 = TokKind::COMMA; break;
                case ':': k1 = TokKind::COLON; break;
                case ';': k1 = TokKind::SEMI; break;
                case '.': k1 = TokKind::DOT; break;
                case '@': k1 = TokKind::AT; break;
                case '=': k1 = TokKind::EQ; break;
                case '+': k1 = TokKind::PLUS; break;
                case '-': k1 = TokKind::MINUS; break;
                case '*': k1 = TokKind::STAR; break;
                case '/': k1 = TokKind::SLASH; break;
                case '%': k1 = TokKind::PERCENT; break;
                case '~': k1 = TokKind::TILDE; break;
                case '|': k1 = TokKind::PIPE; break;
                case '&': k1 = TokKind::AMP; break;
                case '^': k1 = TokKind::CARET; break;
                case '<': k1 = TokKind::LT; break;
                case '>': k1 = TokKind::GT; break;
                case '!': k1 = TokKind::EXCLAM; break;
                default: return PRISM_ERR_UNSUPPORTED;
            }
            ++pos;
            if (!emit(k1, s0, s0 + 1u, l0, l0)) return PRISM_ERR_NOMEM;
        }

        if (fstr_stack.len > 0 || paren_depth != 0) return PRISM_ERR_UNSUPPORTED;

        if (!is_eval_mode) {
            // Emit trailing NEWLINE if last token was not NEWLINE/DEDENT/INDENT
            if (out.tokens.len > 0) {
                TokKind lk = out.tokens.data[out.tokens.len - 1u].kind;
                if (lk != TokKind::NEWLINE && lk != TokKind::DEDENT && lk != TokKind::INDENT) {
                    if (!emit(TokKind::NEWLINE, static_cast<uint32_t>(len), static_cast<uint32_t>(len), line, line)) {
                        return PRISM_ERR_NOMEM;
                    }
                }
            }
            while (indent_stack.len > 1u) {
                indent_stack.len -= 1u;
                if (!emit(TokKind::DEDENT, static_cast<uint32_t>(len), static_cast<uint32_t>(len), line, line)) {
                    return PRISM_ERR_NOMEM;
                }
            }
        }
        if (!emit(TokKind::ENDMARKER, static_cast<uint32_t>(len), static_cast<uint32_t>(len), line, line)) {
            return PRISM_ERR_NOMEM;
        }

        // Pure-Python strip_py_comments / _comment_noqa_s506_lines use io.StringIO(src),
        // which does not split bare CR line endings; mark defect lex metadata unsupported
        // so standalone defect scans fail closed while fused batch keeps AST/skeleton/imports native.
        if (has_bare_cr && (want_strip_comments || want_noqa)) {
            out.defects_lex_unsupported = true;
            return PRISM_OK;
        }
        if (out.defects_lex_unsupported) {
            return PRISM_OK;
        }

        // Materialize comment-stripped source buffer (preserving exact Unicode column count with ASCII spaces)
        if (want_strip_comments) {
            out.has_code_no_comments = true;
            if (comments.len == 0) {
                if (len > 0) {
                    if (!out.code_no_comments.reserve(len)) return PRISM_ERR_NOMEM;
                    prism::rt::mem_copy(out.code_no_comments.data, src, len);
                    out.code_no_comments.len = len;
                }
            } else {
                if (!out.code_no_comments.reserve(len)) return PRISM_ERR_NOMEM;
                size_t cur = 0;
                for (size_t i = 0; i < comments.len; ++i) {
                    uint32_t cs = comments.data[i].start;
                    uint32_t ce = comments.data[i].end;
                    if (cs > cur) {
                        size_t chunk = cs - cur;
                        prism::rt::mem_copy(out.code_no_comments.data + out.code_no_comments.len, src + cur, chunk);
                        out.code_no_comments.len += chunk;
                    }
                    size_t cp_cnt = prism::ds::utf8_codepoint_len(src + cs, ce - cs);
                    for (size_t k = 0; k < cp_cnt; ++k) {
                        out.code_no_comments.data[out.code_no_comments.len++] = ' ';
                    }
                    cur = ce;
                }
                if (len > cur) {
                    size_t chunk = len - cur;
                    prism::rt::mem_copy(out.code_no_comments.data + out.code_no_comments.len, src + cur, chunk);
                    out.code_no_comments.len += chunk;
                }
            }
        }
        return PRISM_OK;
    }
};

} // namespace prism::py

#endif // PRISM_NATIVE_KERNELS_PY_LEXER_HPP
