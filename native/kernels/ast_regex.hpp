// Stage 3: Exact zero-STL port of prism/_defects_regex.py + defect line regexes.
#ifndef PRISM_NATIVE_KERNELS_AST_REGEX_HPP
#define PRISM_NATIVE_KERNELS_AST_REGEX_HPP

#include "ast_tape_helpers.hpp"

namespace prism::ast_def {

using namespace prism::ast_ir;

inline bool is_re_func_name(ByteSpan s) noexcept {
    static const char* const kNames[] = {
        "compile", "search", "match", "fullmatch", "sub", "subn", "split", "findall", "finditer"
    };
    for (size_t i = 0; i < sizeof(kNames) / sizeof(kNames[0]); ++i) {
        if (span_eq_cstr(s, kNames[i])) return true;
    }
    return false;
}

inline bool is_unanchored_re_func(ByteSpan s) noexcept {
    static const char* const kNames[] = {
        "sub", "subn", "search", "match", "findall", "finditer", "split"
    };
    for (size_t i = 0; i < sizeof(kNames) / sizeof(kNames[0]); ++i) {
        if (span_eq_cstr(s, kNames[i])) return true;
    }
    return false;
}

inline bool is_re_flag_name(ByteSpan s) noexcept {
    static const char* const kFlags[] = {
        "IGNORECASE", "I", "MULTILINE", "M", "DOTALL", "S",
        "VERBOSE", "X", "ASCII", "A", "LOCALE", "L", "UNICODE", "U"
    };
    for (size_t i = 0; i < sizeof(kFlags) / sizeof(kFlags[0]); ++i) {
        if (span_eq_cstr(s, kFlags[i])) return true;
    }
    return false;
}

inline bool is_re_flag_expr(const TapeView& tv, uint32_t node, uint32_t depth = 0) noexcept {
    if (node == PRISM_NONE_U32 || depth > 128u) return false;
    uint8_t k = tv.kind(node);
    if (k == PRISM_AST_ATTRIBUTE && is_re_flag_name(tv.name(node))) {
        uint32_t v = tv.first_role(node, PRISM_ROLE_VALUE);
        if (v != PRISM_NONE_U32 && tv.kind(v) == PRISM_AST_NAME) {
            ByteSpan vn = tv.name(v);
            if (span_eq_cstr(vn, "re") || span_eq_cstr(vn, "regex")) return true;
        }
    }
    if (k == PRISM_AST_NAME && is_re_flag_name(tv.name(node))) return true;
    if (k == PRISM_AST_BIN_OP && tv.extra(node) == PRISM_BINOP_BITOR) {
        return is_re_flag_expr(tv, tv.first_role(node, PRISM_ROLE_LEFT), depth + 1u) ||
               is_re_flag_expr(tv, tv.first_role(node, PRISM_ROLE_RIGHT), depth + 1u);
    }
    return false;
}

inline bool is_exit_stmt(const TapeView& tv, uint32_t st) noexcept {
    uint8_t k = tv.kind(st);
    return k == PRISM_AST_BREAK || k == PRISM_AST_RETURN || k == PRISM_AST_RAISE;
}

inline uint32_t block_mutates_iter_without_exit(
    const TapeView& tv,
    const Buf<uint32_t>& stmts,
    ByteSpan iter_name,
    uint32_t depth = 0
) noexcept {
    if (depth > 256u || stmts.len == 0) return 0u;
    if (is_exit_stmt(tv, stmts.data[stmts.len - 1u])) return 0u;
    for (size_t idx = 0; idx < stmts.len; ++idx) {
        uint32_t st = stmts.data[idx];
        uint8_t k = tv.kind(st);
        if (is_exit_stmt(tv, st)) return 0u;
        bool next_exits = (idx + 1u < stmts.len) && is_exit_stmt(tv, stmts.data[idx + 1u]);
        if (k == PRISM_AST_DELETE) {
            uint32_t hit = 0u;
            tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t tgt) noexcept {
                if (hit || next_exits) return;
                if (tv.kind(tgt) == PRISM_AST_SUBSCRIPT) {
                    uint32_t val = tv.first_role(tgt, PRISM_ROLE_VALUE);
                    if (val != PRISM_NONE_U32 && tv.kind(val) == PRISM_AST_NAME && tv.name(val) == iter_name) {
                        hit = tv.line(st);
                    }
                }
            });
            if (hit) return hit;
        }
        if (k == PRISM_AST_EXPR && !next_exits) {
            uint32_t val = tv.first_role(st, PRISM_ROLE_VALUE);
            if (val != PRISM_NONE_U32 && tv.kind(val) == PRISM_AST_CALL) {
                uint32_t fn = tv.first_role(val, PRISM_ROLE_FUNC);
                if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(fn), "pop")) {
                    uint32_t recv = tv.first_role(fn, PRISM_ROLE_VALUE);
                    if (recv != PRISM_NONE_U32 && tv.kind(recv) == PRISM_AST_NAME && tv.name(recv) == iter_name) {
                        return tv.line(st);
                    }
                }
            }
        }
        if (k == PRISM_AST_IF) {
            Buf<uint32_t> b, o;
            if (!tv.role_children(st, PRISM_ROLE_BODY, b) || !tv.role_children(st, PRISM_ROLE_ORELSE, o)) return 0u;
            uint32_t h = block_mutates_iter_without_exit(tv, b, iter_name, depth + 1u);
            if (h) return h;
            h = block_mutates_iter_without_exit(tv, o, iter_name, depth + 1u);
            if (h) return h;
        }
    }
    return 0u;
}

// Match r"\{\d*(?:,\d*)?\}[?+]?" at s[pos..] and return match byte length (0 if no match).
inline size_t match_repeat_quant(ByteSpan s, size_t pos) noexcept {
    if (pos >= s.len || s.ptr[pos] != '{') return 0;
    size_t i = pos + 1u;
    while (i < s.len) {
        size_t nx = i;
        uint32_t cp = (s.ptr[i] < 0x80u) ? (nx = i + 1u, s.ptr[i]) : prism::ds::utf8_next(s.ptr, s.len, nx);
        if (!is_py_regex_digit_cp(cp)) break;
        i = nx;
    }
    if (i < s.len && s.ptr[i] == ',') {
        ++i;
        while (i < s.len) {
            size_t nx = i;
            uint32_t cp = (s.ptr[i] < 0x80u) ? (nx = i + 1u, s.ptr[i]) : prism::ds::utf8_next(s.ptr, s.len, nx);
            if (!is_py_regex_digit_cp(cp)) break;
            i = nx;
        }
    }
    if (i >= s.len || s.ptr[i] != '}') return 0;
    ++i;
    if (i < s.len && (s.ptr[i] == '?' || s.ptr[i] == '+')) ++i;
    return i - pos;
}

inline bool is_unbounded_backtracking_quant(ByteSpan q) noexcept {
    if (q.len == 0) return false;
    if (q.len >= 2u && q.ptr[q.len - 1u] == '+' &&
        (q.ptr[0] == '+' || q.ptr[0] == '*' || q.ptr[0] == '?')) {
        return false; // possessive
    }
    if (q.ptr[0] == '+' || q.ptr[0] == '*') return true;
    if (q.ptr[0] == '{' && q.contains_byte(',')) {
        size_t i = 1u;
        uint64_t lo = 0;
        while (i < q.len) {
            size_t nx = i;
            uint32_t cp = (q.ptr[i] < 0x80u) ? (nx = i + 1u, q.ptr[i]) : prism::ds::utf8_next(q.ptr, q.len, nx);
            int dv = py_regex_digit_value(cp);
            if (dv < 0) break;
            if (lo < 100000u) lo = lo * 10u + static_cast<uint64_t>(dv);
            i = nx;
        }
        if (i >= q.len || q.ptr[i] != ',') return false;
        ++i;
        bool has_hi = false;
        uint64_t hi = 0;
        while (i < q.len) {
            size_t nx = i;
            uint32_t cp = (q.ptr[i] < 0x80u) ? (nx = i + 1u, q.ptr[i]) : prism::ds::utf8_next(q.ptr, q.len, nx);
            int dv = py_regex_digit_value(cp);
            if (dv < 0) break;
            has_hi = true;
            if (hi < 100000u) hi = hi * 10u + static_cast<uint64_t>(dv);
            i = nx;
        }
        if (i >= q.len || q.ptr[i] != '}') return false;
        if (!has_hi) return true;
        return hi >= 10u || (hi > lo && (hi - lo) >= 10u);
    }
    return false;
}

struct RxAtom {
    ByteSpan atom;
    ByteSpan quant;
};

inline bool split_top_level_branches(ByteSpan body, Buf<ByteSpan>& out) noexcept {
    out.clear();
    size_t depth = 0;
    bool in_cc = false;
    size_t i = 0;
    size_t br_start = 0;
    while (i < body.len) {
        uint8_t ch = body.ptr[i];
        if (ch == '\\' && i + 1u < body.len) {
            i += 2u;
            continue;
        }
        if (in_cc) {
            if (ch == ']') in_cc = false;
            ++i;
            continue;
        }
        if (ch == '[') {
            in_cc = true;
            ++i;
            if (i < body.len && body.ptr[i] == '^') ++i;
            if (i < body.len && body.ptr[i] == ']') ++i;
            continue;
        }
        if (ch == '(') {
            ++depth;
            ++i;
        } else if (ch == ')') {
            if (depth > 0) --depth;
            ++i;
        } else if (ch == '|' && depth == 0) {
            if (!out.push(ByteSpan{body.ptr + br_start, i - br_start})) return false;
            br_start = i + 1u;
            ++i;
        } else {
            ++i;
        }
    }
    return out.push(ByteSpan{body.ptr + br_start, body.len - br_start});
}

inline bool tokenize_regex_branch(ByteSpan branch, Buf<RxAtom>& out) noexcept {
    out.clear();
    size_t i = 0;
    size_t n = branch.len;
    while (i < n) {
        uint8_t ch = branch.ptr[i];
        ByteSpan atom{};
        if (ch == '\\' && i + 1u < n) {
            size_t end = i + 1u;
            prism::ds::utf8_next(branch.ptr, n, end);
            atom = ByteSpan{branch.ptr + i, end - i};
            i = end;
        } else if (ch == '[') {
            size_t j = i + 1u;
            if (j < n && branch.ptr[j] == '^') ++j;
            if (j < n && branch.ptr[j] == ']') ++j;
            while (j < n && branch.ptr[j] != ']') {
                if (branch.ptr[j] == '\\' && j + 1u < n) j += 2u;
                else ++j;
            }
            size_t end = (j + 1u < n) ? (j + 1u) : n;
            atom = ByteSpan{branch.ptr + i, end - i};
            i = end;
        } else if (ch == '(') {
            size_t depth = 1u;
            size_t j = i + 1u;
            bool in_cc = false;
            while (j < n && depth > 0) {
                if (branch.ptr[j] == '\\' && j + 1u < n) { j += 2u; continue; }
                if (in_cc) {
                    if (branch.ptr[j] == ']') in_cc = false;
                    ++j;
                    continue;
                }
                if (branch.ptr[j] == '[') in_cc = true;
                else if (branch.ptr[j] == '(') ++depth;
                else if (branch.ptr[j] == ')') --depth;
                ++j;
            }
            atom = ByteSpan{branch.ptr + i, j - i};
            i = j;
        } else {
            size_t end = i;
            prism::ds::utf8_next(branch.ptr, n, end);
            atom = ByteSpan{branch.ptr + i, end - i};
            i = end;
        }

        ByteSpan quant{};
        if (i < n && (branch.ptr[i] == '+' || branch.ptr[i] == '*' || branch.ptr[i] == '?')) {
            size_t qs = i++;
            if (i < n && (branch.ptr[i] == '?' || branch.ptr[i] == '+')) ++i;
            quant = ByteSpan{branch.ptr + qs, i - qs};
        } else if (i < n && branch.ptr[i] == '{') {
            size_t qlen = match_repeat_quant(branch, i);
            if (qlen > 0) {
                quant = ByteSpan{branch.ptr + i, qlen};
                i += qlen;
            }
        }
        if (!out.push(RxAtom{atom, quant})) return false;
    }
    return true;
}

inline bool atom_is_optional(ByteSpan q) noexcept {
    return q.len > 0 && (q.ptr[0] == '?' || q.ptr[0] == '*');
}

inline bool char_class_contains_literal(ByteSpan cc, ByteSpan lit_atom) noexcept {
    if (cc.len < 2u || cc.ptr[0] != '[' || cc.ptr[cc.len - 1u] != ']') return false;
    if (cc.starts_with("[^", 2)) return false;
    ByteSpan body{cc.ptr + 1u, cc.len - 2u};
    size_t cp_len = prism::ds::utf8_codepoint_len(lit_atom.ptr, lit_atom.len);
    if (cp_len == 2u && lit_atom.ptr[0] == '\\') {
        uint8_t ch = lit_atom.ptr[1];
        if (ch == 'd' || ch == 'D' || ch == 'w' || ch == 'W' || ch == 's' || ch == 'S') {
            return body.contains(reinterpret_cast<const char*>(lit_atom.ptr), lit_atom.len);
        }
        return body.contains(reinterpret_cast<const char*>(lit_atom.ptr + 1u), lit_atom.len - 1u) ||
               body.contains(reinterpret_cast<const char*>(lit_atom.ptr), lit_atom.len);
    }
    if (cp_len == 1u) {
        if (lit_atom.len == 1u && (lit_atom.ptr[0] == '.' || lit_atom.ptr[0] == '^' || lit_atom.ptr[0] == '$')) {
            return false;
        }
        if (lit_atom.len == 1u && lit_atom.ptr[0] == '-') {
            return body.starts_with("-", 1) || body.ends_with("-", 1) || body.contains("\\-", 2);
        }
        return body.contains(reinterpret_cast<const char*>(lit_atom.ptr), lit_atom.len);
    }
    return false;
}

inline bool branch_has_redos_inside_group(ByteSpan branch, uint32_t depth = 0) noexcept;

inline bool atom_contains_unbounded_quant(ByteSpan atom, ByteSpan quant, uint32_t depth) noexcept {
    if (depth > 32u) return false;
    if (is_unbounded_backtracking_quant(quant)) return true;
    if (atom.len >= 2u && atom.ptr[0] == '(' && !atom.starts_with("(?>", 3) && atom.ptr[atom.len - 1u] == ')') {
        ByteSpan inner{atom.ptr + 1u, atom.len - 2u};
        if (inner.starts_with("?:", 2)) inner = ByteSpan{inner.ptr + 2u, inner.len - 2u};
        Buf<ByteSpan> sub_brs;
        if (!split_top_level_branches(inner, sub_brs)) return false;
        for (size_t i = 0; i < sub_brs.len; ++i) {
            if (branch_has_redos_inside_group(sub_brs.data[i], depth + 1u)) return true;
        }
    }
    return false;
}

inline bool branch_has_redos_inside_group(ByteSpan branch, uint32_t depth) noexcept {
    if (depth > 32u) return false;
    Buf<RxAtom> atoms;
    if (!tokenize_regex_branch(branch, atoms) || atoms.len == 0) return false;
    Buf<RxAtom> eff;
    for (size_t i = 0; i < atoms.len; ++i) {
        ByteSpan a = atoms.data[i].atom;
        if (span_eq_cstr(a, "^") || span_eq_cstr(a, "$") ||
            a.starts_with("(?=", 3) || a.starts_with("(?!", 3) ||
            a.starts_with("(?<=", 4) || a.starts_with("(?<!", 4)) {
            continue;
        }
        if (!eff.push(atoms.data[i])) return false;
    }
    if (eff.len == 0) return false;
    Buf<RxAtom> mand;
    for (size_t i = 0; i < eff.len; ++i) {
        if (!atom_is_optional(eff.data[i].quant)) {
            if (!mand.push(eff.data[i])) return false;
        }
    }
    if (mand.len == 1u && atom_contains_unbounded_quant(mand.data[0].atom, mand.data[0].quant, depth)) {
        return true;
    }
    if (mand.len == 0) {
        for (size_t i = 0; i < eff.len; ++i) {
            if (atom_contains_unbounded_quant(eff.data[i].atom, eff.data[i].quant, depth)) return true;
        }
    }
    if (mand.len == 2u) {
        if (is_unbounded_backtracking_quant(mand.data[0].quant) && mand.data[1].quant.len == 0 &&
            char_class_contains_literal(mand.data[0].atom, mand.data[1].atom)) {
            return true;
        }
    }
    return false;
}

inline bool has_nested_quantifier_redos(ByteSpan pattern) noexcept {
    if (prism::ds::utf8_codepoint_len(pattern.ptr, pattern.len) > 500u) return false;
    if (!pattern.contains_byte('+') && !pattern.contains_byte('*') && !pattern.contains_byte('{')) {
        return false;
    }
    struct OpenPos { size_t pos; bool is_atomic; };
    Buf<OpenPos> opens;
    size_t i = 0;
    size_t n = pattern.len;
    bool in_cc = false;
    while (i < n) {
        uint8_t ch = pattern.ptr[i];
        if (ch == '\\' && i + 1u < n) { i += 2u; continue; }
        if (in_cc) {
            if (ch == ']') in_cc = false;
            ++i;
            continue;
        }
        if (ch == '[') {
            in_cc = true;
            ++i;
            if (i < n && pattern.ptr[i] == '^') ++i;
            if (i < n && pattern.ptr[i] == ']') ++i;
            continue;
        }
        if (ch == '(') {
            bool is_atomic = (i + 2u < n && pattern.ptr[i + 1u] == '?' && pattern.ptr[i + 2u] == '>');
            if (!opens.push(OpenPos{i, is_atomic})) return false;
            i += is_atomic ? 3u : 1u;
            continue;
        }
        if (ch == ')' && opens.len > 0) {
            OpenPos op = opens.data[--opens.len];
            size_t j = i + 1u;
            ByteSpan outer_q{};
            if (j < n && (pattern.ptr[j] == '+' || pattern.ptr[j] == '*' || pattern.ptr[j] == '?')) {
                size_t qs = j++;
                if (j < n && (pattern.ptr[j] == '?' || pattern.ptr[j] == '+')) ++j;
                outer_q = ByteSpan{pattern.ptr + qs, j - qs};
            } else if (j < n && pattern.ptr[j] == '{') {
                size_t qlen = match_repeat_quant(pattern, j);
                if (qlen > 0) outer_q = ByteSpan{pattern.ptr + j, qlen};
            }
            if (!op.is_atomic && is_unbounded_backtracking_quant(outer_q)) {
                ByteSpan body{pattern.ptr + op.pos + 1u, i - op.pos - 1u};
                if (body.starts_with("?:", 2)) {
                    body = ByteSpan{body.ptr + 2u, body.len - 2u};
                } else if (body.starts_with("?P<", 3)) {
                    for (size_t k = 3u; k < body.len; ++k) {
                        if (body.ptr[k] == '>') {
                            body = ByteSpan{body.ptr + k + 1u, body.len - k - 1u};
                            break;
                        }
                    }
                }
                Buf<ByteSpan> brs;
                if (!split_top_level_branches(body, brs)) return false;
                for (size_t bi = 0; bi < brs.len; ++bi) {
                    if (branch_has_redos_inside_group(brs.data[bi], 0u)) return true;
                }
            }
            ++i;
            continue;
        }
        ++i;
    }
    return false;
}

inline bool is_tailfree_single_atomic_group(ByteSpan pattern) noexcept {
    ByteSpan p = pattern;
    if (p.starts_with("\\A", 2)) p = ByteSpan{p.ptr + 2u, p.len - 2u};
    else if (p.starts_with("^", 1)) p = ByteSpan{p.ptr + 1u, p.len - 1u};
    if (p.len == 0 || p.ptr[0] != '(') return false;
    if (p.starts_with("(?", 2) && !p.starts_with("(?:", 3) && !p.starts_with("(?P<", 4)) return false;
    size_t depth = 0;
    bool in_cc = false;
    size_t close_idx = 0;
    bool found_close = false;
    size_t i = 0;
    while (i < p.len) {
        uint8_t ch = p.ptr[i];
        if (ch == '\\' && i + 1u < p.len) { i += 2u; continue; }
        if (in_cc) {
            if (ch == ']') in_cc = false;
            ++i;
            continue;
        }
        if (ch == '[') {
            in_cc = true;
            ++i;
            if (i < p.len && p.ptr[i] == '^') ++i;
            if (i < p.len && p.ptr[i] == ']') ++i;
            continue;
        }
        if (ch == '(') ++depth;
        else if (ch == ')') {
            --depth;
            if (depth == 0) { close_idx = i; found_close = true; break; }
        }
        ++i;
    }
    if (!found_close || close_idx == 0) return false;
    ByteSpan rest{p.ptr + close_idx + 1u, p.len - close_idx - 1u};
    if (rest.len == 0) return false;
    // Match fullmatch r"(?:[+*]|\{([01]?),(?:\d*)\})[?+]?"
    size_t rpos = 0;
    if (rest.ptr[rpos] == '+' || rest.ptr[rpos] == '*') {
        ++rpos;
    } else if (rest.ptr[rpos] == '{') {
        ++rpos;
        if (rpos < rest.len && (rest.ptr[rpos] == '0' || rest.ptr[rpos] == '1')) ++rpos;
        if (rpos >= rest.len || rest.ptr[rpos] != ',') return false;
        ++rpos;
        while (rpos < rest.len) {
            size_t nx = rpos;
            uint32_t cp = (rest.ptr[rpos] < 0x80u) ? (nx = rpos + 1u, rest.ptr[rpos]) : prism::ds::utf8_next(rest.ptr, rest.len, nx);
            if (!is_py_regex_digit_cp(cp)) break;
            rpos = nx;
        }
        if (rpos >= rest.len || rest.ptr[rpos] != '}') return false;
        ++rpos;
    } else {
        return false;
    }
    if (rpos < rest.len && (rest.ptr[rpos] == '?' || rest.ptr[rpos] == '+')) ++rpos;
    if (rpos != rest.len) return false;

    ByteSpan body{p.ptr + 1u, close_idx - 1u};
    if (body.starts_with("?:", 2)) {
        body = ByteSpan{body.ptr + 2u, body.len - 2u};
    } else if (body.starts_with("?P<", 3)) {
        for (size_t k = 3u; k < body.len; ++k) {
            if (body.ptr[k] == '>') {
                body = ByteSpan{body.ptr + k + 1u, body.len - k - 1u};
                break;
            }
        }
    }
    Buf<ByteSpan> brs;
    if (!split_top_level_branches(body, brs) || brs.len == 0) return false;
    for (size_t bi = 0; bi < brs.len; ++bi) {
        Buf<RxAtom> atoms;
        if (!tokenize_regex_branch(brs.data[bi], atoms) || atoms.len != 1u) return false;
        ByteSpan atom = atoms.data[0].atom;
        ByteSpan quant = atoms.data[0].quant;
        if (quant.len == 0) return false;
        if (atom.ptr[0] == '(' || span_eq_cstr(atom, "^") || span_eq_cstr(atom, "$")) return false;
        if (atom.ptr[0] == '\\' && atom.len >= 2u) {
            size_t np = 1u;
            uint32_t cp1 = prism::ds::utf8_next(atom.ptr, atom.len, np);
            if (prism::ds::is_py_isdigit_cp(cp1) ||
                cp1 == 'b' || cp1 == 'B' || cp1 == 'g' || cp1 == 'Z' || cp1 == 'z' || cp1 == 'A') {
                return false;
            }
        }
    }
    return true;
}

// Return 0=None, 1="safe", 2="unsafe"
inline uint8_t ruamel_yaml_ctor_safety(const TapeView& tv, uint32_t expr, bool has_ruamel_import) noexcept {
    if (expr == PRISM_NONE_U32 || tv.kind(expr) != PRISM_AST_CALL) return 0;
    uint32_t fn = tv.first_role(expr, PRISM_ROLE_FUNC);
    if (fn == PRISM_NONE_U32) return 0;
    bool is_ctor = (tv.kind(fn) == PRISM_AST_NAME && span_eq_cstr(tv.name(fn), "YAML")) ||
                   (tv.kind(fn) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(fn), "YAML"));
    if (!is_ctor) return 0;
    bool has_typ = false;
    ByteSpan typ_val{};
    uint32_t kw_val = PRISM_NONE_U32;
    if (tv.has_kw_name(expr, "typ", &kw_val) && kw_val != PRISM_NONE_U32 && tv.is_const_str(kw_val, &typ_val)) {
        has_typ = true;
    }
    if (!has_typ) {
        uint32_t a0 = tv.first_role(expr, PRISM_ROLE_ARGS);
        if (a0 != PRISM_NONE_U32 && tv.is_const_str(a0, &typ_val)) {
            has_typ = true;
        }
    }
    if (has_typ) {
        if (span_eq_cstr(typ_val, "unsafe")) return 2;
        if (span_eq_cstr(typ_val, "safe") || span_eq_cstr(typ_val, "rt")) return 1;
        return 0;
    }
    return has_ruamel_import ? 1 : 0;
}

// Exact match for r"\b(?:not\s+)?in\s*\(\s*['\"][^'\"]+['\"]\s*\)" with Unicode \b and \s.
inline bool match_in_parenthesized_str(ByteSpan lt) noexcept {
    auto is_word_at_prev = [&](size_t pos) -> bool {
        if (pos == 0) return false;
        size_t b = pos - 1u;
        while (b > 0 && (lt.ptr[b] & 0xC0u) == 0x80u) --b;
        size_t nx = b;
        uint32_t cp = prism::ds::utf8_next(lt.ptr, lt.len, nx);
        return prism::ds::is_py_word_cp(cp);
    };
    auto skip_ws = [&](size_t& p) -> size_t {
        size_t cnt = 0;
        while (p < lt.len) {
            size_t nx = p;
            uint32_t cp = prism::ds::utf8_next(lt.ptr, lt.len, nx);
            if (!prism::ds::is_py_space(cp)) break;
            p = nx;
            ++cnt;
        }
        return cnt;
    };
    for (size_t i = 0; i < lt.len; ++i) {
        if (lt.ptr[i] != 'n' && lt.ptr[i] != 'i') continue;
        if (is_word_at_prev(i)) continue;
        size_t p = i;
        if (p + 3u <= lt.len && prism::rt::mem_cmp(lt.ptr + p, "not", 3) == 0) {
            p += 3u;
            if (skip_ws(p) == 0) continue;
        }
        if (p + 2u > lt.len || prism::rt::mem_cmp(lt.ptr + p, "in", 2) != 0) continue;
        p += 2u;
        skip_ws(p);
        if (p >= lt.len || lt.ptr[p] != '(') continue;
        ++p;
        skip_ws(p);
        if (p >= lt.len || (lt.ptr[p] != '\'' && lt.ptr[p] != '"')) continue;
        ++p;
        size_t inner_start = p;
        while (p < lt.len && lt.ptr[p] != '\'' && lt.ptr[p] != '"') ++p;
        if (p == inner_start || p >= lt.len) continue;
        ++p; // closing quote (matches Python regex which allows mismatched quote!)
        skip_ws(p);
        if (p < lt.len && lt.ptr[p] == ')') return true;
    }
    return false;
}

// Exact match for r"#.*\b(?:misplaced-bare-raise|PLE0704|noqa)\b" with Unicode \b.
inline bool match_bare_raise_suppress_comment(ByteSpan lt) noexcept {
    static const char* const kToks[] = {"misplaced-bare-raise", "PLE0704", "noqa"};
    size_t hash_pos = lt.len;
    for (size_t i = 0; i < lt.len; ++i) {
        if (lt.ptr[i] == '#') { hash_pos = i; break; }
    }
    if (hash_pos == lt.len) return false;
    auto is_word_before = [&](size_t pos) -> bool {
        if (pos == 0) return false;
        size_t b = pos - 1u;
        while (b > 0 && (lt.ptr[b] & 0xC0u) == 0x80u) --b;
        size_t nx = b;
        return prism::ds::is_py_word_cp(prism::ds::utf8_next(lt.ptr, lt.len, nx));
    };
    auto is_word_after = [&](size_t pos) -> bool {
        if (pos >= lt.len) return false;
        size_t nx = pos;
        return prism::ds::is_py_word_cp(prism::ds::utf8_next(lt.ptr, lt.len, nx));
    };
    for (size_t i = hash_pos + 1u; i < lt.len && lt.ptr[i] != '\n'; ++i) {
        for (size_t ti = 0; ti < 3u; ++ti) {
            const char* tok = kToks[ti];
            size_t tlen = prism::rt::c_strlen(tok);
            if (i + tlen <= lt.len && prism::rt::mem_cmp(lt.ptr + i, tok, tlen) == 0) {
                if (!is_word_before(i) && !is_word_after(i + tlen)) return true;
            }
        }
    }
    return false;
}

} // namespace prism::ast_def

#endif // PRISM_NATIVE_KERNELS_AST_REGEX_HPP
