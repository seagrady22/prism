// Stage 4: Libc-only C++20 Python 3.10-3.15 recursive-descent/Pratt parser -> Flat PyAstArena.
// Zero-STL, zero-exception, -fno-rtti, -ffp-contract=off, 0-import WASM compatible.
// Fails closed with PRISM_ERR_UNSUPPORTED on syntax errors or rare/ambiguous grammar edges.
#ifndef PRISM_NATIVE_KERNELS_PY_PARSER_HPP
#define PRISM_NATIVE_KERNELS_PY_PARSER_HPP

#include "py_lexer.hpp"

namespace prism::py {

// Internal operator codes (match ast_tape.h where shared, extend for exact unparse/dump)
enum PyBinOp : uint32_t {
    PY_BOP_ADD = 1, PY_BOP_SUB = 2, PY_BOP_MULT = 3, PY_BOP_MATMULT = 4,
    PY_BOP_DIV = 5, PY_BOP_MOD = 6, PY_BOP_POW = 7, PY_BOP_LSHIFT = 8,
    PY_BOP_RSHIFT = 9, PY_BOP_BITOR = 10, PY_BOP_BITXOR = 11, PY_BOP_BITAND = 12,
    PY_BOP_FLOORDIV = 13,
};

enum PyUnaryOp : uint8_t {
    PY_UOP_INVERT = 1, PY_UOP_NOT = 2, PY_UOP_UADD = 3, PY_UOP_USUB = 4,
};

enum PyBoolOp : uint8_t {
    PY_BOOL_AND = 1, PY_BOOL_OR = 2,
};

enum PyCtx : uint8_t {
    PY_CTX_NONE = 0, PY_CTX_LOAD = 1, PY_CTX_STORE = 2, PY_CTX_DEL = 3,
};

enum PyNodeFlags : uint16_t {
    PYF_CONST_NONE = 1u << 0,
    PYF_CONST_TRUE = 1u << 1,
    PYF_CONST_FALSE = 1u << 2,
    PYF_CONST_INT = 1u << 3,
    PYF_CONST_FLOAT = 1u << 4,
    PYF_CONST_COMPLEX = 1u << 5,
    PYF_CONST_STR = 1u << 6,
    PYF_CONST_BYTES = 1u << 7,
    PYF_CONST_ELLIPSIS = 1u << 8,
    PYF_COMP_ASYNC = 1u << 9,
    PYF_ANN_SIMPLE = 1u << 10,
    PYF_TUPLE_PAREN = 1u << 11,
    PYF_EVAL_ANN_ERR = 1u << 12,
    PYF_IS_DOCSTRING = 1u << 13,
    PYF_RAW_STR_QUOTED = 1u << 14,
    PYF_CONST_U_PREFIX = 1u << 15,
};

struct PyEdge {
    uint32_t child;
    uint8_t role;
};

struct PyNode {
    uint8_t kind;        // PrismAstNodeKind
    uint8_t ctx;         // PyCtx
    uint8_t op;          // PyBoolOp / PyUnaryOp / FormattedValue conversion ('s','r','a')
    uint8_t pad;
    uint16_t flags;      // PyNodeFlags
    uint16_t ann_depth;  // for recursive eval-mode annotations
    uint32_t line;
    uint32_t end_line;
    uint32_t s1_off;
    uint32_t s1_len;
    uint32_t s2_off;
    uint32_t s2_len;
    uint32_t extra;      // PyBinOp / ImportFrom.level / CmpOp / augassign PyBinOp
    uint32_t first_edge;
    uint32_t edge_count;
};

struct PyAstArena {
    Buf<PyNode> nodes;
    Buf<PyEdge> edges;
    Buf<uint8_t> str_pool;

    void clear_for_reuse() noexcept {
        nodes.clear();
        edges.clear();
        str_pool.clear();
    }

    uint32_t add_str(ByteSpan s) noexcept {
        if (s.len == 0) return 0u;
        if (str_pool.len > 0xFFFFFFFFu || s.len > 0xFFFFFFFFu || str_pool.len + s.len > 0xFFFFFFFFu) {
            return PRISM_NONE_U32;
        }
        uint32_t off = static_cast<uint32_t>(str_pool.len);
        size_t old = str_pool.len;
        if (!str_pool.reserve(old + s.len)) return PRISM_NONE_U32;
        prism::rt::mem_copy(str_pool.data + old, s.ptr, s.len);
        str_pool.len = old + s.len;
        return off;
    }

    ByteSpan str(uint32_t off, uint32_t len) const noexcept {
        return (len > 0) ? ByteSpan{str_pool.data + off, len} : ByteSpan{nullptr, 0};
    }

    uint32_t alloc(uint8_t kind, uint32_t ln, uint32_t eln) noexcept {
        if (nodes.len >= 0xFFFFFFFEu) return PRISM_NONE_U32;
        PyNode n{};
        n.kind = kind;
        n.line = ln;
        n.end_line = eln ? eln : ln;
        uint32_t id = static_cast<uint32_t>(nodes.len);
        if (!nodes.push(n)) return PRISM_NONE_U32;
        return id;
    }

    bool set_edges(uint32_t nid, const Buf<PyEdge>& list) noexcept {
        if (edges.len > 0xFFFFFFFFu || list.len > 0xFFFFFFFFu || edges.len + list.len > 0xFFFFFFFFu) {
            return false;
        }
        uint32_t fc = static_cast<uint32_t>(edges.len);
        if (list.len > 0) {
            size_t old = edges.len;
            if (!edges.reserve(old + list.len)) return false;
            prism::rt::mem_copy(edges.data + old, list.data, list.len * sizeof(PyEdge));
            edges.len = old + list.len;
        }
        nodes.data[nid].first_edge = fc;
        nodes.data[nid].edge_count = static_cast<uint32_t>(list.len);
        return true;
    }

    bool set_edges_arr(uint32_t nid, const PyEdge* arr, size_t cnt) noexcept {
        if (edges.len > 0xFFFFFFFFu || cnt > 0xFFFFFFFFu || edges.len + cnt > 0xFFFFFFFFu) return false;
        uint32_t fc = static_cast<uint32_t>(edges.len);
        if (cnt > 0) {
            size_t old = edges.len;
            if (!edges.reserve(old + cnt)) return false;
            prism::rt::mem_copy(edges.data + old, arr, cnt * sizeof(PyEdge));
            edges.len = old + cnt;
        }
        nodes.data[nid].first_edge = fc;
        nodes.data[nid].edge_count = static_cast<uint32_t>(cnt);
        return true;
    }

    bool set_s1(uint32_t nid, ByteSpan s) noexcept {
        if (s.len == 0) { nodes.data[nid].s1_off = 0; nodes.data[nid].s1_len = 0; return true; }
        uint32_t off = add_str(s);
        if (off == PRISM_NONE_U32) return false;
        nodes.data[nid].s1_off = off;
        nodes.data[nid].s1_len = static_cast<uint32_t>(s.len);
        return true;
    }

    bool set_s2(uint32_t nid, ByteSpan s) noexcept {
        if (s.len == 0) { nodes.data[nid].s2_off = 0; nodes.data[nid].s2_len = 0; return true; }
        uint32_t off = add_str(s);
        if (off == PRISM_NONE_U32) return false;
        nodes.data[nid].s2_off = off;
        nodes.data[nid].s2_len = static_cast<uint32_t>(s.len);
        return true;
    }
};

struct Parser {
    const LexResult& lex;
    ByteSpan src;
    PyAstArena& A;
    size_t pos = 0;
    PrismStatus err = PRISM_OK;
    int depth = 0;
    int block_depth = 0;
    int func_depth = 0;
    int max_py_minor = 15;
    bool imports_only = false;
    Buf<PyEdge> edge_stack;
    static constexpr int kMaxDepth = 180;
    static constexpr int kMaxBlockDepth = 95;

    struct EdgeFrame {
        Buf<PyEdge>& s;
        size_t base;
        explicit EdgeFrame(Buf<PyEdge>& st) noexcept : s(st), base(st.len) {}
        ~EdgeFrame() noexcept { s.len = base; }
        size_t count() const noexcept { return s.len - base; }
        const PyEdge* ptr() const noexcept { return s.data + base; }
    };

    Parser(const LexResult& l, ByteSpan s, PyAstArena& a, int py_minor = 15, bool imp_only = false) noexcept
        : lex(l), src(s), A(a), max_py_minor(py_minor), imports_only(imp_only) {}

    bool ok() const noexcept { return err == PRISM_OK; }
    PrismStatus fail(PrismStatus s = PRISM_ERR_UNSUPPORTED) noexcept {
        if (err == PRISM_OK) err = s;
        return err;
    }

    const Token& cur() const noexcept {
        size_t i = pos < lex.tokens.len ? pos : lex.tokens.len - 1u;
        return lex.tokens.data[i];
    }
    const Token& peek(size_t k = 1u) const noexcept {
        size_t i = (pos + k < lex.tokens.len) ? (pos + k) : (lex.tokens.len - 1u);
        return lex.tokens.data[i];
    }
    const Token& prev() const noexcept {
        size_t i = pos > 0 ? pos - 1u : 0;
        return lex.tokens.data[i];
    }
    const Token& advance() noexcept {
        const Token& t = cur();
        if (pos + 1u < lex.tokens.len) ++pos;
        return t;
    }
    bool at(TokKind k) const noexcept { return cur().kind == k; }
    bool accept(TokKind k) noexcept {
        if (at(k)) { advance(); return true; }
        return false;
    }
    bool expect(TokKind k) noexcept {
        if (at(k)) { advance(); return true; }
        fail(PRISM_ERR_UNSUPPORTED);
        return false;
    }
    ByteSpan tok_src(const Token& t) const noexcept { return lex.token_src(src, t); }
    ByteSpan tok_val(const Token& t) const noexcept { return lex.token_val(t); }

    bool is_soft_kw(const char* kw) const noexcept {
        if (!at(TokKind::NAME)) return false;
        ByteSpan s = tok_src(cur());
        size_t kl = prism::rt::c_strlen(kw);
        return s.len == kl && prism::rt::mem_cmp(s.ptr, kw, kl) == 0;
    }

    uint32_t new_node(uint8_t kind, uint32_t ln, uint32_t eln) noexcept {
        uint32_t id = A.alloc(kind, ln, eln);
        if (id == PRISM_NONE_U32) fail(PRISM_ERR_NOMEM);
        return id;
    }

    bool push_edge(Buf<PyEdge>& es, uint32_t ch, uint8_t role) noexcept {
        if (!es.push(PyEdge{ch, role})) { fail(PRISM_ERR_NOMEM); return false; }
        return true;
    }

    bool enter() noexcept {
        if (++depth > kMaxDepth) { fail(PRISM_ERR_UNSUPPORTED); return false; }
        return true;
    }
    void leave() noexcept { --depth; }

    // Recursive Load/Store/Del context setter (bounded by kMaxDepth + valid tree)
    bool set_target_ctx(uint32_t nid, uint8_t ctx) noexcept {
        if (nid == PRISM_NONE_U32) return false;
        PyNode& n0 = A.nodes.data[nid];
        if (n0.kind == PRISM_AST_NAME || n0.kind == PRISM_AST_ATTRIBUTE || n0.kind == PRISM_AST_SUBSCRIPT) {
            n0.ctx = ctx;
            return true;
        }
        Buf<uint32_t> stk;
        if (!stk.push(nid)) { fail(PRISM_ERR_NOMEM); return false; }
        while (stk.len > 0) {
            uint32_t id = stk.data[--stk.len];
            PyNode& n = A.nodes.data[id];
            switch (n.kind) {
                case PRISM_AST_NAME:
                    n.ctx = ctx;
                    break;
                case PRISM_AST_ATTRIBUTE:
                case PRISM_AST_SUBSCRIPT:
                    n.ctx = ctx;
                    break;
                case PRISM_AST_STARRED:
                    if (ctx == PY_CTX_DEL) { fail(PRISM_ERR_UNSUPPORTED); return false; }
                    n.ctx = ctx;
                    if (n.edge_count > 0) {
                        if (!stk.push(A.edges.data[n.first_edge].child)) { fail(PRISM_ERR_NOMEM); return false; }
                    }
                    break;
                case PRISM_AST_LIST:
                case PRISM_AST_TUPLE:
                    n.ctx = ctx;
                    for (uint32_t i = 0; i < n.edge_count; ++i) {
                        if (!stk.push(A.edges.data[n.first_edge + i].child)) { fail(PRISM_ERR_NOMEM); return false; }
                    }
                    break;
                default:
                    fail(PRISM_ERR_UNSUPPORTED);
                    return false;
            }
        }
        return true;
    }

    static bool is_valid_store_target(const PyNode& n) noexcept {
        return n.kind == PRISM_AST_NAME || n.kind == PRISM_AST_ATTRIBUTE ||
               n.kind == PRISM_AST_SUBSCRIPT || n.kind == PRISM_AST_STARRED ||
               n.kind == PRISM_AST_LIST || n.kind == PRISM_AST_TUPLE;
    }

    // ---------------- Entry points ----------------

    uint32_t parse_module() noexcept {
        uint32_t mod = new_node(PRISM_AST_MODULE, 1u, 1u);
        if (!ok()) return PRISM_NONE_U32;
        Buf<PyEdge> body;
        while (!at(TokKind::ENDMARKER) && ok()) {
            if (accept(TokKind::NEWLINE)) continue;
            if (!parse_stmt(body)) return PRISM_NONE_U32;
        }
        if (!ok()) return PRISM_NONE_U32;
        if (!A.set_edges(mod, body)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        if (body.len > 0) {
            A.nodes.data[mod].end_line = A.nodes.data[body.data[body.len - 1u].child].end_line;
        }
        return mod;
    }

    uint32_t parse_eval() noexcept {
        while (accept(TokKind::NEWLINE)) {}
        uint32_t expr = parse_testlist_star_expr(true);
        if (!ok()) return PRISM_NONE_U32;
        while (accept(TokKind::NEWLINE)) {}
        if (!at(TokKind::ENDMARKER)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
        return expr;
    }

    // ---------------- Statements ----------------

    bool parse_stmt(Buf<PyEdge>& out_body) noexcept {
        if (!enter()) return false;
        bool r = false;
        TokKind k = cur().kind;
        if (k == TokKind::AT) r = parse_decorated(out_body);
        else if (k == TokKind::KW_DEF) r = parse_funcdef(false, Buf<uint32_t>{}, 0u, out_body);
        else if (k == TokKind::KW_CLASS) r = parse_classdef(Buf<uint32_t>{}, 0u, out_body);
        else if (k == TokKind::KW_ASYNC) r = parse_async_stmt(Buf<uint32_t>{}, 0u, out_body);
        else if (k == TokKind::KW_IF) r = parse_if(out_body, false);
        else if (k == TokKind::KW_FOR) r = parse_for(false, out_body);
        else if (k == TokKind::KW_WHILE) r = parse_while(out_body);
        else if (k == TokKind::KW_WITH) r = parse_with(false, out_body);
        else if (k == TokKind::KW_TRY) r = parse_try(out_body);
        else if (is_soft_kw("match") && is_match_stmt_lookahead()) r = parse_match(out_body);
        else r = parse_simple_stmts(out_body);
        leave();
        return r && ok();
    }

    bool is_match_stmt_lookahead() const noexcept {
        // Heuristic matching Python soft-keyword grammar: `match <expr> : NEWLINE`
        size_t i = pos + 1u;
        int pd = 0;
        if (i >= lex.tokens.len) return false;
        TokKind first = lex.tokens.data[i].kind;
        // Reject obvious non-match patterns (`match =`, `match(`, wait: `match (a):` IS valid!).
        if (first == TokKind::EQ || first == TokKind::COMMA || first == TokKind::COLON ||
            first == TokKind::SEMI || first == TokKind::NEWLINE || first == TokKind::DOT ||
            first == TokKind::PLUSEQ || first == TokKind::MINUSEQ) {
            return false;
        }
        while (i < lex.tokens.len) {
            TokKind tk = lex.tokens.data[i].kind;
            if (tk == TokKind::LPAR || tk == TokKind::LSQB || tk == TokKind::LBRACE) ++pd;
            else if (tk == TokKind::RPAR || tk == TokKind::RSQB || tk == TokKind::RBRACE) {
                if (pd == 0) return false;
                --pd;
            } else if (pd == 0 && tk == TokKind::COLON) {
                return (i + 1u < lex.tokens.len) && lex.tokens.data[i + 1u].kind == TokKind::NEWLINE;
            } else if (pd == 0 && (tk == TokKind::NEWLINE || tk == TokKind::ENDMARKER || tk == TokKind::SEMI || tk == TokKind::EQ)) {
                return false;
            }
            ++i;
        }
        return false;
    }

    bool is_type_alias_lookahead() const noexcept {
        if (max_py_minor < 12) return false;
        // Soft keyword `type <NAME> [type_params] = <expr>`
        size_t i = pos + 1u;
        if (i >= lex.tokens.len || lex.tokens.data[i].kind != TokKind::NAME) return false;
        ++i;
        if (i < lex.tokens.len && lex.tokens.data[i].kind == TokKind::LSQB) {
            int pd = 0;
            while (i < lex.tokens.len) {
                TokKind tk = lex.tokens.data[i].kind;
                if (tk == TokKind::LSQB) ++pd;
                else if (tk == TokKind::RSQB) { --pd; if (pd == 0) { ++i; break; } }
                else if (tk == TokKind::ENDMARKER || tk == TokKind::NEWLINE) return false;
                ++i;
            }
        }
        return i < lex.tokens.len && lex.tokens.data[i].kind == TokKind::EQ;
    }

    bool parse_suite(Buf<PyEdge>& out_body) noexcept {
        if (accept(TokKind::NEWLINE)) {
            if (++block_depth > kMaxBlockDepth) { --block_depth; fail(PRISM_ERR_UNSUPPORTED); return false; }
            bool ok_suite = false;
            do {
                if (!expect(TokKind::INDENT)) break;
                while (!at(TokKind::DEDENT) && !at(TokKind::ENDMARKER) && ok()) {
                    if (accept(TokKind::NEWLINE)) continue;
                    if (!parse_stmt(out_body)) break;
                }
                if (!ok() || !expect(TokKind::DEDENT)) break;
                if (out_body.len == 0) { fail(PRISM_ERR_UNSUPPORTED); break; }
                ok_suite = true;
            } while (false);
            --block_depth;
            return ok_suite;
        }
        return parse_simple_stmts(out_body);
    }

    bool parse_simple_stmts(Buf<PyEdge>& out_body) noexcept {
        while (ok()) {
            uint32_t st = parse_small_stmt();
            if (!ok() || st == PRISM_NONE_U32) return false;
            if (!push_edge(out_body, st, PRISM_ROLE_BODY)) return false;
            if (accept(TokKind::SEMI)) {
                if (at(TokKind::NEWLINE) || at(TokKind::ENDMARKER)) break;
                continue;
            }
            break;
        }
        if (!at(TokKind::ENDMARKER)) expect(TokKind::NEWLINE);
        return ok();
    }

    uint32_t parse_small_stmt() noexcept {
        const Token& t = cur();
        switch (t.kind) {
            case TokKind::KW_PASS: advance(); return new_node(PRISM_AST_PASS, t.line, t.end_line);
            case TokKind::KW_BREAK: advance(); return new_node(PRISM_AST_BREAK, t.line, t.end_line);
            case TokKind::KW_CONTINUE: advance(); return new_node(PRISM_AST_CONTINUE, t.line, t.end_line);
            case TokKind::KW_RETURN: return parse_return();
            case TokKind::KW_DEL: return parse_del();
            case TokKind::KW_RAISE: return parse_raise();
            case TokKind::KW_ASSERT: return parse_assert();
            case TokKind::KW_IMPORT: return parse_import();
            case TokKind::KW_FROM: return parse_import_from();
            case TokKind::KW_GLOBAL: return parse_global_or_nonlocal(PRISM_AST_GLOBAL);
            case TokKind::KW_NONLOCAL: return parse_global_or_nonlocal(PRISM_AST_NONLOCAL);
            default:
                if (is_soft_kw("type") && is_type_alias_lookahead()) return parse_type_alias();
                return parse_expr_or_assign_stmt();
        }
    }

    uint32_t parse_return() noexcept {
        const Token& t = advance();
        uint32_t nid = new_node(PRISM_AST_RETURN, t.line, t.end_line);
        if (!ok()) return PRISM_NONE_U32;
        if (!at(TokKind::NEWLINE) && !at(TokKind::SEMI) && !at(TokKind::ENDMARKER)) {
            uint32_t v = parse_testlist_star_expr(true);
            if (!ok()) return PRISM_NONE_U32;
            PyEdge e{v, PRISM_ROLE_VALUE};
            if (!A.set_edges_arr(nid, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            A.nodes.data[nid].end_line = prev().end_line;
        }
        return nid;
    }

    uint32_t parse_del() noexcept {
        const Token& t = advance();
        uint32_t nid = new_node(PRISM_AST_DELETE, t.line, t.end_line);
        if (!ok()) return PRISM_NONE_U32;
        Buf<PyEdge> tgts;
        uint32_t first = parse_expr_no_walrus();
        if (!ok()) return PRISM_NONE_U32;
        if (!set_target_ctx(first, PY_CTX_DEL)) return PRISM_NONE_U32;
        if (!push_edge(tgts, first, PRISM_ROLE_TARGETS)) return PRISM_NONE_U32;
        while (accept(TokKind::COMMA)) {
            if (at(TokKind::NEWLINE) || at(TokKind::SEMI) || at(TokKind::ENDMARKER)) break;
            uint32_t nx = parse_expr_no_walrus();
            if (!ok()) return PRISM_NONE_U32;
            if (!set_target_ctx(nx, PY_CTX_DEL)) return PRISM_NONE_U32;
            if (!push_edge(tgts, nx, PRISM_ROLE_TARGETS)) return PRISM_NONE_U32;
        }
        if (!A.set_edges(nid, tgts)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        A.nodes.data[nid].end_line = prev().end_line;
        return nid;
    }

    uint32_t parse_raise() noexcept {
        const Token& t = advance();
        uint32_t nid = new_node(PRISM_AST_RAISE, t.line, t.end_line);
        if (!ok()) return PRISM_NONE_U32;
        Buf<PyEdge> es;
        if (!at(TokKind::NEWLINE) && !at(TokKind::SEMI) && !at(TokKind::ENDMARKER)) {
            uint32_t exc = parse_expr_no_walrus();
            if (!ok()) return PRISM_NONE_U32;
            if (!push_edge(es, exc, PRISM_ROLE_EXC)) return PRISM_NONE_U32;
            if (accept(TokKind::KW_FROM)) {
                uint32_t cause = parse_expr_no_walrus();
                if (!ok()) return PRISM_NONE_U32;
                if (!push_edge(es, cause, PRISM_ROLE_CAUSE)) return PRISM_NONE_U32;
            }
            A.nodes.data[nid].end_line = prev().end_line;
        }
        if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        return nid;
    }

    uint32_t parse_assert() noexcept {
        const Token& t = advance();
        uint32_t nid = new_node(PRISM_AST_ASSERT, t.line, t.end_line);
        if (!ok()) return PRISM_NONE_U32;
        Buf<PyEdge> es;
        uint32_t tst = parse_expr_no_walrus();
        if (!ok()) return PRISM_NONE_U32;
        if (!push_edge(es, tst, PRISM_ROLE_TEST)) return PRISM_NONE_U32;
        if (accept(TokKind::COMMA)) {
            uint32_t msg = parse_expr_no_walrus();
            if (!ok()) return PRISM_NONE_U32;
            if (!push_edge(es, msg, PRISM_ROLE_MSG)) return PRISM_NONE_U32;
        }
        if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        A.nodes.data[nid].end_line = prev().end_line;
        return nid;
    }

    bool parse_dotted_name(Buf<uint8_t>& out_name, uint32_t* out_end_line) noexcept {
        if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return false; }
        const Token& first = advance();
        ByteSpan fs = tok_src(first);
        if (!out_name.reserve(fs.len)) { fail(PRISM_ERR_NOMEM); return false; }
        prism::rt::mem_copy(out_name.data, fs.ptr, fs.len);
        out_name.len = fs.len;
        *out_end_line = first.end_line;
        while (accept(TokKind::DOT)) {
            if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return false; }
            const Token& nxt = advance();
            ByteSpan ns = tok_src(nxt);
            size_t old = out_name.len;
            if (!out_name.reserve(old + 1u + ns.len)) { fail(PRISM_ERR_NOMEM); return false; }
            out_name.data[old] = '.';
            prism::rt::mem_copy(out_name.data + old + 1u, ns.ptr, ns.len);
            out_name.len = old + 1u + ns.len;
            *out_end_line = nxt.end_line;
        }
        return true;
    }

    uint32_t parse_import() noexcept {
        const Token& t = advance();
        uint32_t nid = new_node(PRISM_AST_IMPORT, t.line, t.end_line);
        if (!ok()) return PRISM_NONE_U32;
        Buf<PyEdge> names;
        while (ok()) {
            uint32_t al_ln = cur().line, al_eln = cur().end_line;
            Buf<uint8_t> mod;
            if (!parse_dotted_name(mod, &al_eln)) return PRISM_NONE_U32;
            uint32_t al = new_node(PRISM_AST_ALIAS, al_ln, al_eln);
            if (!ok()) return PRISM_NONE_U32;
            if (!A.set_s1(al, ByteSpan{mod.data, mod.len})) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            if (accept(TokKind::KW_AS)) {
                if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                const Token& as_t = advance();
                if (!A.set_s2(al, tok_src(as_t))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                A.nodes.data[al].end_line = as_t.end_line;
            }
            if (!push_edge(names, al, PRISM_ROLE_NAMES)) return PRISM_NONE_U32;
            if (!accept(TokKind::COMMA)) break;
        }
        if (!A.set_edges(nid, names)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        A.nodes.data[nid].end_line = prev().end_line;
        return nid;
    }

    uint32_t parse_import_from() noexcept {
        const Token& t = advance();
        uint32_t nid = new_node(PRISM_AST_IMPORT_FROM, t.line, t.end_line);
        if (!ok()) return PRISM_NONE_U32;
        uint32_t level = 0u;
        while (true) {
            if (accept(TokKind::DOT)) level += 1u;
            else if (accept(TokKind::ELLIPSIS)) level += 3u;
            else break;
        }
        A.nodes.data[nid].extra = level;
        if (at(TokKind::NAME)) {
            Buf<uint8_t> mod;
            uint32_t meln = 0;
            if (!parse_dotted_name(mod, &meln)) return PRISM_NONE_U32;
            if (!A.set_s1(nid, ByteSpan{mod.data, mod.len})) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        } else if (level == 0u) {
            fail(PRISM_ERR_UNSUPPORTED);
            return PRISM_NONE_U32;
        }
        if (!expect(TokKind::KW_IMPORT)) return PRISM_NONE_U32;
        Buf<PyEdge> names;
        if (accept(TokKind::STAR)) {
            uint32_t al = new_node(PRISM_AST_ALIAS, prev().line, prev().end_line);
            if (!ok()) return PRISM_NONE_U32;
            if (!A.set_s1(al, prism::ds::cspan("*"))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            if (!push_edge(names, al, PRISM_ROLE_NAMES)) return PRISM_NONE_U32;
        } else {
            bool parens = accept(TokKind::LPAR);
            while (ok()) {
                if (parens && at(TokKind::RPAR)) break;
                if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                const Token& nm = advance();
                uint32_t al = new_node(PRISM_AST_ALIAS, nm.line, nm.end_line);
                if (!ok()) return PRISM_NONE_U32;
                if (!A.set_s1(al, tok_src(nm))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                if (accept(TokKind::KW_AS)) {
                    if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                    const Token& as_t = advance();
                    if (!A.set_s2(al, tok_src(as_t))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                    A.nodes.data[al].end_line = as_t.end_line;
                }
                if (!push_edge(names, al, PRISM_ROLE_NAMES)) return PRISM_NONE_U32;
                if (!accept(TokKind::COMMA)) break;
            }
            if (parens && !expect(TokKind::RPAR)) return PRISM_NONE_U32;
            if (names.len == 0) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
        }
        if (!A.set_edges(nid, names)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        A.nodes.data[nid].end_line = prev().end_line;
        return nid;
    }

    uint32_t parse_global_or_nonlocal(uint8_t kind) noexcept {
        const Token& t = advance();
        uint32_t nid = new_node(kind, t.line, t.end_line);
        if (!ok()) return PRISM_NONE_U32;
        Buf<PyEdge> names;
        while (ok()) {
            if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
            const Token& nm = advance();
            uint32_t idn = new_node(PRISM_AST_IDENT_STR, nm.line, nm.end_line);
            if (!ok()) return PRISM_NONE_U32;
            if (!A.set_s1(idn, tok_src(nm))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            if (!push_edge(names, idn, PRISM_ROLE_NAMES)) return PRISM_NONE_U32;
            if (!accept(TokKind::COMMA)) break;
        }
        if (!A.set_edges(nid, names)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        A.nodes.data[nid].end_line = prev().end_line;
        return nid;
    }

    uint32_t parse_type_params(Buf<PyEdge>& out_edges) noexcept {
        // PEP 695: `[T, U: B = D, *Ts = D, **P = D]`
        if (!accept(TokKind::LSQB)) return 0u;
        if (max_py_minor < 12) { fail(PRISM_ERR_UNSUPPORTED); return 0u; }
        uint32_t tp_cnt = 0u;
        while (!at(TokKind::RSQB) && ok()) {
            uint32_t ln = cur().line;
            uint8_t kind = PRISM_AST_TYPE_VAR;
            if (accept(TokKind::DOUBLESTAR)) kind = PRISM_AST_PARAM_SPEC;
            else if (accept(TokKind::STAR)) kind = PRISM_AST_TYPE_VAR_TUPLE;
            if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return 0u; }
            const Token& nm = advance();
            uint32_t tp = new_node(kind, ln, nm.end_line);
            if (!ok()) return 0u;
            if (!A.set_s1(tp, tok_src(nm))) { fail(PRISM_ERR_NOMEM); return 0u; }
            Buf<PyEdge> tes;
            if (kind == PRISM_AST_TYPE_VAR && accept(TokKind::COLON)) {
                uint32_t b = parse_named_expr();
                if (!ok()) return 0u;
                if (!push_edge(tes, b, PRISM_ROLE_OTHER)) return 0u;
            }
            if (accept(TokKind::EQ)) {
                if (max_py_minor < 13) { fail(PRISM_ERR_UNSUPPORTED); return 0u; }
                uint32_t d = parse_named_expr();
                if (!ok()) return 0u;
                if (!push_edge(tes, d, PRISM_ROLE_OTHER)) return 0u;
            }
            if (!A.set_edges(tp, tes)) { fail(PRISM_ERR_NOMEM); return 0u; }
            A.nodes.data[tp].end_line = prev().end_line;
            if (!push_edge(out_edges, tp, PRISM_ROLE_TYPE_PARAMS)) return 0u;
            ++tp_cnt;
            if (!accept(TokKind::COMMA)) break;
        }
        if (tp_cnt == 0u) { fail(PRISM_ERR_UNSUPPORTED); return 0u; }
        expect(TokKind::RSQB);
        return 1u;
    }

    uint32_t parse_type_alias() noexcept {
        const Token& t = advance(); // `type`
        if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
        const Token& nm = advance();
        uint32_t nid = new_node(PRISM_AST_TYPE_ALIAS, t.line, nm.end_line);
        uint32_t name_nd = new_node(PRISM_AST_NAME, nm.line, nm.end_line);
        if (!ok()) return PRISM_NONE_U32;
        A.nodes.data[name_nd].ctx = PY_CTX_STORE;
        if (!A.set_s1(name_nd, tok_src(nm))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        Buf<PyEdge> es;
        if (!push_edge(es, name_nd, PRISM_ROLE_TARGET)) return PRISM_NONE_U32;
        parse_type_params(es);
        if (!ok() || !expect(TokKind::EQ)) return PRISM_NONE_U32;
        uint32_t val = parse_named_expr();
        if (!ok()) return PRISM_NONE_U32;
        uint32_t val_eln = prev().end_line;
        if (!push_edge(es, val, PRISM_ROLE_VALUE)) return PRISM_NONE_U32;
        if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        A.nodes.data[nid].end_line = val_eln;
        return nid;
    }

    static uint32_t augassign_tok_to_op(TokKind k) noexcept {
        switch (k) {
            case TokKind::PLUSEQ: return PY_BOP_ADD;
            case TokKind::MINUSEQ: return PY_BOP_SUB;
            case TokKind::STAREQ: return PY_BOP_MULT;
            case TokKind::ATEQ: return PY_BOP_MATMULT;
            case TokKind::SLASHEQ: return PY_BOP_DIV;
            case TokKind::PERCENTEQ: return PY_BOP_MOD;
            case TokKind::AMPEQ: return PY_BOP_BITAND;
            case TokKind::PIPEEQ: return PY_BOP_BITOR;
            case TokKind::CARETEQ: return PY_BOP_BITXOR;
            case TokKind::LSHIFTEQ: return PY_BOP_LSHIFT;
            case TokKind::RSHIFTEQ: return PY_BOP_RSHIFT;
            case TokKind::DOUBLESTAREQ: return PY_BOP_POW;
            case TokKind::DOUBLESLASHEQ: return PY_BOP_FLOORDIV;
            default: return 0u;
        }
    }

    uint32_t parse_expr_or_assign_stmt() noexcept {
        uint32_t ln = cur().line;
        bool starts_lpar = at(TokKind::LPAR);
        uint32_t first = parse_testlist_star_expr(true);
        if (!ok()) return PRISM_NONE_U32;

        // Annotated assignment `x: T [= val]`
        if (accept(TokKind::COLON)) {
            uint8_t fk = A.nodes.data[first].kind;
            if (fk != PRISM_AST_NAME && fk != PRISM_AST_ATTRIBUTE && fk != PRISM_AST_SUBSCRIPT) {
                fail(PRISM_ERR_UNSUPPORTED);
                return PRISM_NONE_U32;
            }
            uint32_t ann = parse_expr_no_walrus();
            if (!ok()) return PRISM_NONE_U32;
            uint32_t ann_eln = prev().end_line;
            uint32_t nid = new_node(PRISM_AST_ANN_ASSIGN, ln, ann_eln);
            if (!ok()) return PRISM_NONE_U32;
            if (!set_target_ctx(first, PY_CTX_STORE)) return PRISM_NONE_U32;
            if (fk == PRISM_AST_NAME && !starts_lpar) {
                A.nodes.data[nid].flags |= PYF_ANN_SIMPLE;
            }
            Buf<PyEdge> es;
            if (!push_edge(es, first, PRISM_ROLE_TARGET) || !push_edge(es, ann, PRISM_ROLE_ANNOTATION)) return PRISM_NONE_U32;
            if (accept(TokKind::EQ)) {
                uint32_t val = parse_testlist_star_expr(true);
                if (!ok()) return PRISM_NONE_U32;
                uint32_t val_eln = prev().end_line;
                if (!push_edge(es, val, PRISM_ROLE_VALUE)) return PRISM_NONE_U32;
                A.nodes.data[nid].end_line = val_eln;
            }
            if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            return nid;
        }

        // Augmented assignment `x += val`
        uint32_t aop = augassign_tok_to_op(cur().kind);
        if (aop != 0u) {
            advance();
            uint32_t val = parse_testlist_star_expr(true);
            if (!ok()) return PRISM_NONE_U32;
            uint32_t val_eln = prev().end_line;
            if (A.nodes.data[first].kind != PRISM_AST_NAME &&
                A.nodes.data[first].kind != PRISM_AST_ATTRIBUTE &&
                A.nodes.data[first].kind != PRISM_AST_SUBSCRIPT) {
                fail(PRISM_ERR_UNSUPPORTED);
                return PRISM_NONE_U32;
            }
            A.nodes.data[first].ctx = PY_CTX_STORE;
            uint32_t nid = new_node(PRISM_AST_AUG_ASSIGN, ln, val_eln);
            if (!ok()) return PRISM_NONE_U32;
            A.nodes.data[nid].extra = aop;
            PyEdge es[2] = {{first, PRISM_ROLE_TARGET}, {val, PRISM_ROLE_VALUE}};
            if (!A.set_edges_arr(nid, es, 2u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            return nid;
        }

        // Chained assignment `a = b = val`
        if (accept(TokKind::EQ)) {
            Buf<uint32_t> chain;
            if (!chain.push(first)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            uint32_t val_eln = prev().end_line;
            do {
                uint32_t rhs = parse_testlist_star_expr(true);
                if (!ok()) return PRISM_NONE_U32;
                val_eln = prev().end_line;
                if (!chain.push(rhs)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            } while (accept(TokKind::EQ));
            uint32_t val = chain.data[chain.len - 1u];
            uint32_t nid = new_node(PRISM_AST_ASSIGN, ln, val_eln);
            if (!ok()) return PRISM_NONE_U32;
            Buf<PyEdge> es;
            for (size_t i = 0; i + 1u < chain.len; ++i) {
                uint32_t tgt = chain.data[i];
                if (!set_target_ctx(tgt, PY_CTX_STORE)) return PRISM_NONE_U32;
                if (!push_edge(es, tgt, PRISM_ROLE_TARGETS)) return PRISM_NONE_U32;
            }
            if (!push_edge(es, val, PRISM_ROLE_VALUE)) return PRISM_NONE_U32;
            if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            return nid;
        }

        uint32_t nid = new_node(PRISM_AST_EXPR, A.nodes.data[first].line, prev().end_line);
        if (!ok()) return PRISM_NONE_U32;
        PyEdge e{first, PRISM_ROLE_VALUE};
        if (!A.set_edges_arr(nid, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        return nid;
    }

    // ---------------- Compound statements ----------------

    bool parse_decorated(Buf<PyEdge>& out_body) noexcept {
        Buf<uint32_t> decs;
        uint32_t first_at_line = cur().line;
        while (accept(TokKind::AT)) {
            uint32_t d = parse_named_expr();
            if (!ok()) return false;
            if (!decs.push(d)) { fail(PRISM_ERR_NOMEM); return false; }
            if (!expect(TokKind::NEWLINE)) return false;
        }
        if (at(TokKind::KW_DEF)) return parse_funcdef(false, decs, first_at_line, out_body);
        if (at(TokKind::KW_CLASS)) return parse_classdef(decs, first_at_line, out_body);
        if (at(TokKind::KW_ASYNC)) return parse_async_stmt(decs, first_at_line, out_body);
        fail(PRISM_ERR_UNSUPPORTED);
        return false;
    }

    bool parse_async_stmt(const Buf<uint32_t>& decs, uint32_t first_at_line, Buf<PyEdge>& out_body) noexcept {
        uint32_t async_ln = cur().line;
        advance(); // async
        if (at(TokKind::KW_DEF)) return parse_funcdef(true, decs, first_at_line ? first_at_line : async_ln, out_body);
        if (decs.len > 0) { fail(PRISM_ERR_UNSUPPORTED); return false; }
        if (at(TokKind::KW_FOR)) return parse_for(true, out_body, async_ln);
        if (at(TokKind::KW_WITH)) return parse_with(true, out_body, async_ln);
        fail(PRISM_ERR_UNSUPPORTED);
        return false;
    }

    bool parse_funcdef(bool is_async, const Buf<uint32_t>& decs, uint32_t /*at_ln*/, Buf<PyEdge>& out_body) noexcept {
        const Token& dt = advance(); // def
        if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return false; }
        const Token& nm = advance();
        uint32_t nid = new_node(is_async ? PRISM_AST_ASYNC_FUNCTION_DEF : PRISM_AST_FUNCTION_DEF, dt.line, nm.end_line);
        if (!ok()) return false;
        if (!A.set_s1(nid, tok_src(nm))) { fail(PRISM_ERR_NOMEM); return false; }
        Buf<PyEdge> es;
        for (size_t i = 0; i < decs.len; ++i) {
            if (!push_edge(es, decs.data[i], PRISM_ROLE_DECORATORS)) return false;
        }
        parse_type_params(es);
        if (!ok() || !expect(TokKind::LPAR)) return false;
        uint32_t args_nd = parse_arguments(TokKind::RPAR, true);
        if (!ok() || !expect(TokKind::RPAR)) return false;
        if (!push_edge(es, args_nd, PRISM_ROLE_PARAM_ARGS)) return false;
        if (accept(TokKind::ARROW)) {
            uint32_t ret = parse_expr_no_walrus();
            if (!ok()) return false;
            if (!push_edge(es, ret, PRISM_ROLE_RETURNS)) return false;
        }
        if (!expect(TokKind::COLON)) return false;
        ++func_depth;
        Buf<PyEdge> fbody;
        bool sb = parse_suite(fbody);
        --func_depth;
        if (!sb) return false;
        for (size_t i = 0; i < fbody.len; ++i) {
            if (!push_edge(es, fbody.data[i].child, PRISM_ROLE_BODY)) return false;
        }
        if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return false; }
        A.nodes.data[nid].end_line = A.nodes.data[fbody.data[fbody.len - 1u].child].end_line;
        return push_edge(out_body, nid, PRISM_ROLE_BODY);
    }

    uint32_t parse_arguments(TokKind stop_tok, bool allow_ann) noexcept {
        uint32_t ln = cur().line;
        uint32_t args_nd = new_node(PRISM_AST_ARGUMENTS, ln, ln);
        if (!ok()) return PRISM_NONE_U32;
        Buf<uint32_t> posonly, reg, kwonly, defs, kwdefs;
        uint32_t vararg = PRISM_NONE_U32, kwarg = PRISM_NONE_U32;
        bool seen_star = false, seen_slash = false;
        bool seen_def = false;

        auto parse_one_arg = [&](bool is_kwonly) noexcept -> uint32_t {
            if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
            const Token& nm = advance();
            uint32_t a = new_node(PRISM_AST_ARG, nm.line, nm.end_line);
            if (!ok()) return PRISM_NONE_U32;
            if (!A.set_s1(a, tok_src(nm))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            if (allow_ann && accept(TokKind::COLON)) {
                uint32_t an = parse_expr_no_walrus();
                if (!ok()) return PRISM_NONE_U32;
                PyEdge e{an, PRISM_ROLE_ANNOTATION};
                if (!A.set_edges_arr(a, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                A.nodes.data[a].end_line = A.nodes.data[an].end_line;
            }
            if (accept(TokKind::EQ)) {
                uint32_t d = parse_expr_no_walrus();
                if (!ok()) return PRISM_NONE_U32;
                if (is_kwonly) {
                    if (!kwdefs.push(d)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                } else {
                    seen_def = true;
                    if (!defs.push(d)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                }
            } else {
                if (is_kwonly) {
                    uint32_t ns = new_node(PRISM_AST_NONE_SLOT, nm.line, nm.end_line);
                    if (!ok() || !kwdefs.push(ns)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                } else if (seen_def) {
                    fail(PRISM_ERR_UNSUPPORTED);
                    return PRISM_NONE_U32;
                }
            }
            return a;
        };

        while (!at(stop_tok) && ok()) {
            if (accept(TokKind::SLASH)) {
                if (seen_slash || seen_star || reg.len == 0) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                seen_slash = true;
                for (size_t i = 0; i < reg.len; ++i) {
                    if (!posonly.push(reg.data[i])) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                }
                reg.len = 0;
            } else if (accept(TokKind::DOUBLESTAR)) {
                if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                const Token& nm = advance();
                kwarg = new_node(PRISM_AST_ARG, nm.line, nm.end_line);
                if (!ok()) return PRISM_NONE_U32;
                if (!A.set_s1(kwarg, tok_src(nm))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                if (allow_ann && accept(TokKind::COLON)) {
                    uint32_t an = parse_expr_no_walrus();
                    if (!ok()) return PRISM_NONE_U32;
                    PyEdge e{an, PRISM_ROLE_ANNOTATION};
                    if (!A.set_edges_arr(kwarg, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                    A.nodes.data[kwarg].end_line = A.nodes.data[an].end_line;
                }
                accept(TokKind::COMMA);
                break;
            } else if (accept(TokKind::STAR)) {
                if (seen_star) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                seen_star = true;
                if (at(TokKind::NAME)) {
                    const Token& nm = advance();
                    vararg = new_node(PRISM_AST_ARG, nm.line, nm.end_line);
                    if (!ok()) return PRISM_NONE_U32;
                    if (!A.set_s1(vararg, tok_src(nm))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                    if (allow_ann && accept(TokKind::COLON)) {
                        uint32_t an = parse_expr_no_walrus();
                        if (!ok()) return PRISM_NONE_U32;
                        PyEdge e{an, PRISM_ROLE_ANNOTATION};
                        if (!A.set_edges_arr(vararg, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                        A.nodes.data[vararg].end_line = A.nodes.data[an].end_line;
                    }
                }
            } else {
                uint32_t a = parse_one_arg(seen_star);
                if (!ok()) return PRISM_NONE_U32;
                if (seen_star) {
                    if (!kwonly.push(a)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                } else {
                    if (!reg.push(a)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                }
            }
            if (!accept(TokKind::COMMA)) break;
        }
        if (seen_star && vararg == PRISM_NONE_U32 && kwonly.len == 0) {
            fail(PRISM_ERR_UNSUPPORTED);
            return PRISM_NONE_U32;
        }
        Buf<PyEdge> es;
        for (size_t i = 0; i < posonly.len; ++i) if (!push_edge(es, posonly.data[i], PRISM_ROLE_POSONLYARGS)) return PRISM_NONE_U32;
        for (size_t i = 0; i < reg.len; ++i) if (!push_edge(es, reg.data[i], PRISM_ROLE_ARG_ARGS)) return PRISM_NONE_U32;
        if (vararg != PRISM_NONE_U32 && !push_edge(es, vararg, PRISM_ROLE_VARARG)) return PRISM_NONE_U32;
        for (size_t i = 0; i < kwonly.len; ++i) if (!push_edge(es, kwonly.data[i], PRISM_ROLE_KWONLYARGS)) return PRISM_NONE_U32;
        for (size_t i = 0; i < kwdefs.len; ++i) if (!push_edge(es, kwdefs.data[i], PRISM_ROLE_KW_DEFAULTS)) return PRISM_NONE_U32;
        if (kwarg != PRISM_NONE_U32 && !push_edge(es, kwarg, PRISM_ROLE_KWARG)) return PRISM_NONE_U32;
        for (size_t i = 0; i < defs.len; ++i) if (!push_edge(es, defs.data[i], PRISM_ROLE_DEFAULTS)) return PRISM_NONE_U32;
        if (!A.set_edges(args_nd, es)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        A.nodes.data[args_nd].end_line = prev().end_line;
        return args_nd;
    }

    bool parse_classdef(const Buf<uint32_t>& decs, uint32_t /*at_ln*/, Buf<PyEdge>& out_body) noexcept {
        const Token& ct = advance(); // class
        if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return false; }
        const Token& nm = advance();
        uint32_t nid = new_node(PRISM_AST_CLASS_DEF, ct.line, nm.end_line);
        if (!ok()) return false;
        if (!A.set_s1(nid, tok_src(nm))) { fail(PRISM_ERR_NOMEM); return false; }
        Buf<PyEdge> es;
        for (size_t i = 0; i < decs.len; ++i) {
            if (!push_edge(es, decs.data[i], PRISM_ROLE_DECORATORS)) return false;
        }
        parse_type_params(es);
        if (!ok()) return false;
        if (accept(TokKind::LPAR)) {
            if (!parse_call_args_into(es, PRISM_ROLE_BASES, PRISM_ROLE_KEYWORDS, false)) return false;
            if (!expect(TokKind::RPAR)) return false;
        }
        if (!expect(TokKind::COLON)) return false;
        Buf<PyEdge> cbody;
        if (!parse_suite(cbody)) return false;
        for (size_t i = 0; i < cbody.len; ++i) {
            if (!push_edge(es, cbody.data[i].child, PRISM_ROLE_BODY)) return false;
        }
        if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return false; }
        A.nodes.data[nid].end_line = A.nodes.data[cbody.data[cbody.len - 1u].child].end_line;
        return push_edge(out_body, nid, PRISM_ROLE_BODY);
    }

    bool parse_if(Buf<PyEdge>& out_body, bool is_elif) noexcept {
        const Token& t = advance(); // if or elif
        uint32_t nid = new_node(PRISM_AST_IF, t.line, t.end_line);
        if (!ok()) return false;
        uint32_t tst = parse_named_expr();
        if (!ok() || !expect(TokKind::COLON)) return false;
        Buf<PyEdge> body, orelse;
        if (!parse_suite(body)) return false;

        // Iterative elif chain parsing (avoids deep recursion on 100+ elif ladders!)
        struct IfFrame { uint32_t nid; uint32_t test; size_t body_off; size_t body_len; };
        Buf<uint32_t> all_body_ids;
        Buf<IfFrame> chain;
        {
            size_t bo = all_body_ids.len;
            for (size_t i = 0; i < body.len; ++i) {
                if (!all_body_ids.push(body.data[i].child)) { fail(PRISM_ERR_NOMEM); return false; }
            }
            if (!chain.push(IfFrame{nid, tst, bo, body.len})) { fail(PRISM_ERR_NOMEM); return false; }
        }
        (void)is_elif;
        while (at(TokKind::KW_ELIF) && ok()) {
            const Token& et = advance();
            uint32_t enid = new_node(PRISM_AST_IF, et.line, et.end_line);
            uint32_t etst = parse_named_expr();
            if (!ok() || !expect(TokKind::COLON)) return false;
            Buf<PyEdge> ebody;
            if (!parse_suite(ebody)) return false;
            size_t bo = all_body_ids.len;
            for (size_t i = 0; i < ebody.len; ++i) {
                if (!all_body_ids.push(ebody.data[i].child)) { fail(PRISM_ERR_NOMEM); return false; }
            }
            if (!chain.push(IfFrame{enid, etst, bo, ebody.len})) { fail(PRISM_ERR_NOMEM); return false; }
        }
        if (accept(TokKind::KW_ELSE)) {
            if (!expect(TokKind::COLON) || !parse_suite(orelse)) return false;
        }
        // Attach from bottom of elif chain upward
        const IfFrame& last_fr = chain.data[chain.len - 1u];
        uint32_t last_end = orelse.len > 0
            ? A.nodes.data[orelse.data[orelse.len - 1u].child].end_line
            : A.nodes.data[all_body_ids.data[last_fr.body_off + last_fr.body_len - 1u]].end_line;
        for (size_t idx = chain.len; idx > 0; --idx) {
            const IfFrame& fr = chain.data[idx - 1u];
            Buf<PyEdge> es;
            if (!push_edge(es, fr.test, PRISM_ROLE_TEST)) return false;
            for (size_t i = 0; i < fr.body_len; ++i) {
                if (!push_edge(es, all_body_ids.data[fr.body_off + i], PRISM_ROLE_BODY)) return false;
            }
            if (idx == chain.len) {
                for (size_t i = 0; i < orelse.len; ++i) {
                    if (!push_edge(es, orelse.data[i].child, PRISM_ROLE_ORELSE)) return false;
                }
            } else {
                if (!push_edge(es, chain.data[idx].nid, PRISM_ROLE_ORELSE)) return false;
            }
            if (!A.set_edges(fr.nid, es)) { fail(PRISM_ERR_NOMEM); return false; }
            A.nodes.data[fr.nid].end_line = last_end;
        }
        return push_edge(out_body, chain.data[0].nid, PRISM_ROLE_BODY);
    }

    bool parse_for(bool is_async, Buf<PyEdge>& out_body, uint32_t async_ln = 0u) noexcept {
        const Token& t = advance(); // for
        uint32_t nid = new_node(is_async ? PRISM_AST_ASYNC_FOR : PRISM_AST_FOR, async_ln ? async_ln : t.line, t.end_line);
        if (!ok()) return false;
        uint32_t tgt = parse_target_list(true);
        if (!ok()) return false;
        if (!set_target_ctx(tgt, PY_CTX_STORE)) return false;
        if (!expect(TokKind::KW_IN)) return false;
        uint32_t it = parse_testlist_star_expr(false);
        if (!ok() || !expect(TokKind::COLON)) return false;
        Buf<PyEdge> body, orelse;
        if (!parse_suite(body)) return false;
        if (accept(TokKind::KW_ELSE)) {
            if (!expect(TokKind::COLON) || !parse_suite(orelse)) return false;
        }
        Buf<PyEdge> es;
        if (!push_edge(es, tgt, PRISM_ROLE_TARGET) || !push_edge(es, it, PRISM_ROLE_ITER)) return false;
        for (size_t i = 0; i < body.len; ++i) if (!push_edge(es, body.data[i].child, PRISM_ROLE_BODY)) return false;
        for (size_t i = 0; i < orelse.len; ++i) if (!push_edge(es, orelse.data[i].child, PRISM_ROLE_ORELSE)) return false;
        if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return false; }
        A.nodes.data[nid].end_line = orelse.len > 0
            ? A.nodes.data[orelse.data[orelse.len - 1u].child].end_line
            : A.nodes.data[body.data[body.len - 1u].child].end_line;
        return push_edge(out_body, nid, PRISM_ROLE_BODY);
    }

    bool parse_while(Buf<PyEdge>& out_body) noexcept {
        const Token& t = advance(); // while
        uint32_t nid = new_node(PRISM_AST_WHILE, t.line, t.end_line);
        if (!ok()) return false;
        uint32_t tst = parse_named_expr();
        if (!ok() || !expect(TokKind::COLON)) return false;
        Buf<PyEdge> body, orelse;
        if (!parse_suite(body)) return false;
        if (accept(TokKind::KW_ELSE)) {
            if (!expect(TokKind::COLON) || !parse_suite(orelse)) return false;
        }
        Buf<PyEdge> es;
        if (!push_edge(es, tst, PRISM_ROLE_TEST)) return false;
        for (size_t i = 0; i < body.len; ++i) if (!push_edge(es, body.data[i].child, PRISM_ROLE_BODY)) return false;
        for (size_t i = 0; i < orelse.len; ++i) if (!push_edge(es, orelse.data[i].child, PRISM_ROLE_ORELSE)) return false;
        if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return false; }
        A.nodes.data[nid].end_line = orelse.len > 0
            ? A.nodes.data[orelse.data[orelse.len - 1u].child].end_line
            : A.nodes.data[body.data[body.len - 1u].child].end_line;
        return push_edge(out_body, nid, PRISM_ROLE_BODY);
    }

    bool parse_with(bool is_async, Buf<PyEdge>& out_body, uint32_t async_ln = 0u) noexcept {
        const Token& t = advance(); // with
        uint32_t nid = new_node(is_async ? PRISM_AST_ASYNC_WITH : PRISM_AST_WITH, async_ln ? async_ln : t.line, t.end_line);
        if (!ok()) return false;
        Buf<PyEdge> items;

        // Handle parenthesized multiline `with (a as b, c as d):` cleanly by checking lookahead
        bool parens = false;
        if (at(TokKind::LPAR)) {
            size_t i = pos + 1u;
            int pd = 1;
            while (i < lex.tokens.len && pd > 0) {
                TokKind tk = lex.tokens.data[i].kind;
                if (tk == TokKind::LPAR || tk == TokKind::LSQB || tk == TokKind::LBRACE) ++pd;
                else if (tk == TokKind::RPAR || tk == TokKind::RSQB || tk == TokKind::RBRACE) --pd;
                else if (pd == 1 && (tk == TokKind::KW_AS || tk == TokKind::COMMA)) { parens = true; break; }
                ++i;
            }
            if (!parens && i < lex.tokens.len && lex.tokens.data[i].kind == TokKind::COLON) {
                parens = true; // `(a):` also works identically
            }
        }
        if (parens) advance();
        while (ok()) {
            if (parens && at(TokKind::RPAR)) break;
            uint32_t wln = cur().line;
            uint32_t ctx = parse_named_expr();
            if (!ok()) return false;
            uint32_t wi = new_node(PRISM_AST_WITHITEM, wln, A.nodes.data[ctx].end_line);
            if (!ok()) return false;
            Buf<PyEdge> wes;
            if (!push_edge(wes, ctx, PRISM_ROLE_CONTEXT_EXPR)) return false;
            if (accept(TokKind::KW_AS)) {
                uint32_t ov = parse_expr_no_walrus();
                if (!ok() || !set_target_ctx(ov, PY_CTX_STORE)) return false;
                if (!push_edge(wes, ov, PRISM_ROLE_OPTIONAL_VARS)) return false;
                A.nodes.data[wi].end_line = A.nodes.data[ov].end_line;
            }
            if (!A.set_edges(wi, wes)) { fail(PRISM_ERR_NOMEM); return false; }
            if (!push_edge(items, wi, PRISM_ROLE_ITEMS)) return false;
            if (!accept(TokKind::COMMA)) break;
        }
        if (parens && !expect(TokKind::RPAR)) return false;
        if (!expect(TokKind::COLON)) return false;
        Buf<PyEdge> body;
        if (!parse_suite(body)) return false;
        Buf<PyEdge> es;
        for (size_t i = 0; i < items.len; ++i) if (!push_edge(es, items.data[i].child, PRISM_ROLE_ITEMS)) return false;
        for (size_t i = 0; i < body.len; ++i) if (!push_edge(es, body.data[i].child, PRISM_ROLE_BODY)) return false;
        if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return false; }
        A.nodes.data[nid].end_line = A.nodes.data[body.data[body.len - 1u].child].end_line;
        return push_edge(out_body, nid, PRISM_ROLE_BODY);
    }

    bool parse_try(Buf<PyEdge>& out_body) noexcept {
        const Token& t = advance(); // try
        if (!expect(TokKind::COLON)) return false;
        Buf<PyEdge> body, handlers, orelse, finalb;
        if (!parse_suite(body)) return false;
        bool is_star = false;
        bool seen_handler = false;
        while (at(TokKind::KW_EXCEPT) && ok()) {
            const Token& et = advance();
            bool this_star = accept(TokKind::STAR);
            if (this_star && max_py_minor < 11) { fail(PRISM_ERR_UNSUPPORTED); return false; }
            if (!seen_handler) is_star = this_star;
            else if (is_star != this_star) { fail(PRISM_ERR_UNSUPPORTED); return false; }
            seen_handler = true;
            uint32_t h = new_node(PRISM_AST_EXCEPT_HANDLER, et.line, et.end_line);
            if (!ok()) return false;
            Buf<PyEdge> hes;
            if (!at(TokKind::COLON)) {
                uint32_t ty = parse_expr_no_walrus();
                if (!ok()) return false;
                if (!push_edge(hes, ty, PRISM_ROLE_EXC_TYPE)) return false;
                if (accept(TokKind::KW_AS)) {
                    if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return false; }
                    const Token& as_t = advance();
                    if (!A.set_s1(h, tok_src(as_t))) { fail(PRISM_ERR_NOMEM); return false; }
                }
            } else if (this_star) {
                fail(PRISM_ERR_UNSUPPORTED);
                return false;
            }
            if (!expect(TokKind::COLON)) return false;
            Buf<PyEdge> hb;
            if (!parse_suite(hb)) return false;
            for (size_t i = 0; i < hb.len; ++i) if (!push_edge(hes, hb.data[i].child, PRISM_ROLE_BODY)) return false;
            if (!A.set_edges(h, hes)) { fail(PRISM_ERR_NOMEM); return false; }
            A.nodes.data[h].end_line = A.nodes.data[hb.data[hb.len - 1u].child].end_line;
            if (!push_edge(handlers, h, PRISM_ROLE_HANDLERS)) return false;
        }
        if (accept(TokKind::KW_ELSE)) {
            if (!seen_handler || !expect(TokKind::COLON) || !parse_suite(orelse)) return false;
        }
        if (accept(TokKind::KW_FINALLY)) {
            if (!expect(TokKind::COLON) || !parse_suite(finalb)) return false;
        }
        if (!seen_handler && finalb.len == 0) { fail(PRISM_ERR_UNSUPPORTED); return false; }
        uint32_t nid = new_node(is_star ? PRISM_AST_TRY_STAR : PRISM_AST_TRY, t.line, t.end_line);
        if (!ok()) return false;
        Buf<PyEdge> es;
        for (size_t i = 0; i < body.len; ++i) if (!push_edge(es, body.data[i].child, PRISM_ROLE_BODY)) return false;
        for (size_t i = 0; i < handlers.len; ++i) if (!push_edge(es, handlers.data[i].child, PRISM_ROLE_HANDLERS)) return false;
        for (size_t i = 0; i < orelse.len; ++i) if (!push_edge(es, orelse.data[i].child, PRISM_ROLE_ORELSE)) return false;
        for (size_t i = 0; i < finalb.len; ++i) if (!push_edge(es, finalb.data[i].child, PRISM_ROLE_FINALBODY)) return false;
        if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return false; }
        uint32_t eln = A.nodes.data[body.data[body.len - 1u].child].end_line;
        if (finalb.len > 0) eln = A.nodes.data[finalb.data[finalb.len - 1u].child].end_line;
        else if (orelse.len > 0) eln = A.nodes.data[orelse.data[orelse.len - 1u].child].end_line;
        else if (handlers.len > 0) eln = A.nodes.data[handlers.data[handlers.len - 1u].child].end_line;
        A.nodes.data[nid].end_line = eln;
        return push_edge(out_body, nid, PRISM_ROLE_BODY);
    }

    // ---------------- Match / Case ----------------

    bool parse_match(Buf<PyEdge>& out_body) noexcept {
        const Token& t = advance(); // match
        uint32_t nid = new_node(PRISM_AST_MATCH, t.line, t.end_line);
        if (!ok()) return false;
        uint32_t subj = parse_testlist_star_expr(false);
        if (!ok() || !expect(TokKind::COLON) || !expect(TokKind::NEWLINE) || !expect(TokKind::INDENT)) return false;
        Buf<PyEdge> es;
        if (!push_edge(es, subj, PRISM_ROLE_SUBJECT)) return false;
        uint32_t last_end = t.end_line;
        uint32_t case_cnt = 0u;
        while (!at(TokKind::DEDENT) && !at(TokKind::ENDMARKER) && ok()) {
            if (accept(TokKind::NEWLINE)) continue;
            if (!is_soft_kw("case")) { fail(PRISM_ERR_UNSUPPORTED); return false; }
            ++case_cnt;
            const Token& ct = advance();
            uint32_t mc = new_node(PRISM_AST_MATCH_CASE, ct.line, ct.end_line);
            uint32_t pat = parse_pattern(true);
            if (!ok()) return false;
            Buf<PyEdge> ces;
            if (!push_edge(ces, pat, PRISM_ROLE_PATTERN)) return false;
            if (accept(TokKind::KW_IF)) {
                uint32_t g = parse_named_expr();
                if (!ok()) return false;
                if (!push_edge(ces, g, PRISM_ROLE_GUARD)) return false;
            }
            if (!expect(TokKind::COLON)) return false;
            Buf<PyEdge> cbody;
            if (!parse_suite(cbody)) return false;
            for (size_t i = 0; i < cbody.len; ++i) if (!push_edge(ces, cbody.data[i].child, PRISM_ROLE_BODY)) return false;
            if (!A.set_edges(mc, ces)) { fail(PRISM_ERR_NOMEM); return false; }
            last_end = A.nodes.data[cbody.data[cbody.len - 1u].child].end_line;
            A.nodes.data[mc].end_line = last_end;
            if (!push_edge(es, mc, PRISM_ROLE_CASES)) return false;
        }
        if (!expect(TokKind::DEDENT)) return false;
        if (case_cnt == 0u) { fail(PRISM_ERR_UNSUPPORTED); return false; }
        if (!A.set_edges(nid, es)) { fail(PRISM_ERR_NOMEM); return false; }
        A.nodes.data[nid].end_line = last_end;
        return push_edge(out_body, nid, PRISM_ROLE_BODY);
    }

    uint32_t parse_pattern(bool in_seq = false) noexcept {
        if (!enter()) return PRISM_NONE_U32;
        uint32_t ln = cur().line;
        uint32_t p = parse_or_pattern(in_seq);
        if (!ok()) { leave(); return PRISM_NONE_U32; }
        if (accept(TokKind::COMMA)) {
            Buf<PyEdge> seq;
            if (!push_edge(seq, p, PRISM_ROLE_PATTERN)) { leave(); return PRISM_NONE_U32; }
            while (!at(TokKind::COLON) && !at(TokKind::KW_IF) && !at(TokKind::RPAR) && !at(TokKind::RSQB) && ok()) {
                uint32_t nx = parse_or_pattern(true);
                if (!ok() || !push_edge(seq, nx, PRISM_ROLE_PATTERN)) { leave(); return PRISM_NONE_U32; }
                if (!accept(TokKind::COMMA)) break;
            }
            uint32_t ms = new_node(PRISM_AST_MATCH_SEQUENCE, ln, prev().end_line);
            if (!ok() || !A.set_edges(ms, seq)) { fail(PRISM_ERR_NOMEM); leave(); return PRISM_NONE_U32; }
            p = ms;
        } else if (A.nodes.data[p].kind == PRISM_AST_MATCH_STAR) {
            fail(PRISM_ERR_UNSUPPORTED);
            leave();
            return PRISM_NONE_U32;
        }
        leave();
        return p;
    }

    uint32_t parse_or_pattern(bool allow_star = false) noexcept {
        uint32_t ln = cur().line;
        uint32_t p = parse_closed_pattern(allow_star);
        if (!ok()) return PRISM_NONE_U32;
        if (at(TokKind::PIPE)) {
            if (A.nodes.data[p].kind == PRISM_AST_MATCH_STAR) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
            Buf<PyEdge> pats;
            if (!push_edge(pats, p, PRISM_ROLE_PATTERN)) return PRISM_NONE_U32;
            while (accept(TokKind::PIPE)) {
                uint32_t nx = parse_closed_pattern(false);
                if (!ok() || !push_edge(pats, nx, PRISM_ROLE_PATTERN)) return PRISM_NONE_U32;
            }
            uint32_t mo = new_node(PRISM_AST_MATCH_OR, ln, prev().end_line);
            if (!ok() || !A.set_edges(mo, pats)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            p = mo;
        }
        if (accept(TokKind::KW_AS)) {
            if (A.nodes.data[p].kind == PRISM_AST_MATCH_STAR) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
            if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
            const Token& nm = advance();
            ByteSpan nms = tok_src(nm);
            if (nms.len == 1u && nms.ptr[0] == '_') { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
            uint32_t ma = new_node(PRISM_AST_MATCH_AS, ln, nm.end_line);
            if (!ok() || !A.set_s1(ma, nms)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            PyEdge e{p, PRISM_ROLE_PATTERN};
            if (!A.set_edges_arr(ma, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            p = ma;
        }
        return p;
    }

    uint32_t parse_closed_pattern(bool allow_star = false) noexcept {
        if (!enter()) return PRISM_NONE_U32;
        const Token& t = cur();
        uint32_t res = PRISM_NONE_U32;
        if (t.kind == TokKind::KW_NONE || t.kind == TokKind::KW_TRUE || t.kind == TokKind::KW_FALSE) {
            advance();
            res = new_node(PRISM_AST_MATCH_SINGLETON, t.line, t.end_line);
            if (ok()) {
                A.nodes.data[res].flags = (t.kind == TokKind::KW_NONE) ? PYF_CONST_NONE
                    : (t.kind == TokKind::KW_TRUE ? PYF_CONST_TRUE : PYF_CONST_FALSE);
            }
        } else if (t.kind == TokKind::STAR) {
            if (!allow_star) { fail(PRISM_ERR_UNSUPPORTED); leave(); return PRISM_NONE_U32; }
            advance();
            uint32_t eln = cur().end_line;
            ByteSpan nm{};
            if (at(TokKind::NAME)) {
                const Token& nt = advance();
                nm = tok_src(nt);
                eln = nt.end_line;
                if (nm.len == 1 && nm.ptr[0] == '_') nm = ByteSpan{nullptr, 0};
            } else { fail(PRISM_ERR_UNSUPPORTED); leave(); return PRISM_NONE_U32; }
            res = new_node(PRISM_AST_MATCH_STAR, t.line, eln);
            if (ok() && nm.len > 0 && !A.set_s1(res, nm)) fail(PRISM_ERR_NOMEM);
        } else if (t.kind == TokKind::LPAR) {
            advance();
            if (accept(TokKind::RPAR)) {
                res = new_node(PRISM_AST_MATCH_SEQUENCE, t.line, prev().end_line);
            } else {
                res = parse_pattern(true);
                if (ok()) expect(TokKind::RPAR);
            }
        } else if (t.kind == TokKind::LSQB) {
            advance();
            Buf<PyEdge> pats;
            while (!at(TokKind::RSQB) && ok()) {
                uint32_t el = parse_or_pattern(true);
                if (!ok() || !push_edge(pats, el, PRISM_ROLE_PATTERN)) { leave(); return PRISM_NONE_U32; }
                if (!accept(TokKind::COMMA)) break;
            }
            if (ok() && expect(TokKind::RSQB)) {
                res = new_node(PRISM_AST_MATCH_SEQUENCE, t.line, prev().end_line);
                if (ok() && !A.set_edges(res, pats)) fail(PRISM_ERR_NOMEM);
            }
        } else if (t.kind == TokKind::LBRACE) {
            advance();
            Buf<PyEdge> es;
            ByteSpan rest{};
            while (!at(TokKind::RBRACE) && ok()) {
                if (accept(TokKind::DOUBLESTAR)) {
                    if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); leave(); return PRISM_NONE_U32; }
                    rest = tok_src(advance());
                    if (rest.len == 1u && rest.ptr[0] == '_') { fail(PRISM_ERR_UNSUPPORTED); leave(); return PRISM_NONE_U32; }
                    accept(TokKind::COMMA);
                    break;
                }
                uint32_t k = parse_literal_or_dotted_value();
                if (!ok() || !expect(TokKind::COLON)) { leave(); return PRISM_NONE_U32; }
                uint32_t v = parse_or_pattern();
                if (!ok() || !push_edge(es, k, PRISM_ROLE_KEYS) || !push_edge(es, v, PRISM_ROLE_PATTERN)) { leave(); return PRISM_NONE_U32; }
                if (!accept(TokKind::COMMA)) break;
            }
            if (ok() && expect(TokKind::RBRACE)) {
                res = new_node(PRISM_AST_MATCH_MAPPING, t.line, prev().end_line);
                if (ok()) {
                    if (rest.len > 0 && !A.set_s1(res, rest)) fail(PRISM_ERR_NOMEM);
                    if (!A.set_edges(res, es)) fail(PRISM_ERR_NOMEM);
                }
            }
        } else if (t.kind == TokKind::NUMBER || t.kind == TokKind::MINUS || t.kind == TokKind::STRING || t.kind == TokKind::BYTES) {
            uint32_t val = parse_literal_or_dotted_value();
            if (ok()) {
                res = new_node(PRISM_AST_MATCH_VALUE, t.line, A.nodes.data[val].end_line);
                PyEdge e{val, PRISM_ROLE_VALUE};
                if (ok() && !A.set_edges_arr(res, &e, 1u)) fail(PRISM_ERR_NOMEM);
            }
        } else if (t.kind == TokKind::NAME) {
            ByteSpan ns = tok_src(t);
            if (ns.len == 1 && ns.ptr[0] == '_' && peek().kind != TokKind::DOT && peek().kind != TokKind::LPAR) {
                advance();
                res = new_node(PRISM_AST_MATCH_AS, t.line, t.end_line);
            } else if (peek().kind != TokKind::DOT && peek().kind != TokKind::LPAR) {
                advance();
                res = new_node(PRISM_AST_MATCH_AS, t.line, t.end_line);
                if (ok() && !A.set_s1(res, ns)) fail(PRISM_ERR_NOMEM);
            } else {
                uint32_t cls = parse_dotted_name_expr();
                if (!ok()) { leave(); return PRISM_NONE_U32; }
                if (accept(TokKind::LPAR)) {
                    Buf<PyEdge> es;
                    if (!push_edge(es, cls, PRISM_ROLE_OTHER)) { leave(); return PRISM_NONE_U32; }
                    bool seen_kw = false;
                    while (!at(TokKind::RPAR) && ok()) {
                        if (at(TokKind::NAME) && peek().kind == TokKind::EQ) {
                            seen_kw = true;
                            const Token& ka = advance();
                            advance(); // =
                            uint32_t idn = new_node(PRISM_AST_IDENT_STR, ka.line, ka.end_line);
                            if (!ok() || !A.set_s1(idn, tok_src(ka))) { fail(PRISM_ERR_NOMEM); leave(); return PRISM_NONE_U32; }
                            uint32_t kp = parse_or_pattern();
                            if (!ok() || !push_edge(es, idn, PRISM_ROLE_KWD_ATTRS) || !push_edge(es, kp, PRISM_ROLE_PATTERN)) {
                                leave(); return PRISM_NONE_U32;
                            }
                        } else {
                            if (seen_kw) { fail(PRISM_ERR_UNSUPPORTED); leave(); return PRISM_NONE_U32; }
                            uint32_t pp = parse_or_pattern();
                            if (!ok() || !push_edge(es, pp, PRISM_ROLE_PATTERN)) { leave(); return PRISM_NONE_U32; }
                        }
                        if (!accept(TokKind::COMMA)) break;
                    }
                    if (ok() && expect(TokKind::RPAR)) {
                        res = new_node(PRISM_AST_MATCH_CLASS, t.line, prev().end_line);
                        if (ok() && !A.set_edges(res, es)) fail(PRISM_ERR_NOMEM);
                    }
                } else {
                    res = new_node(PRISM_AST_MATCH_VALUE, t.line, A.nodes.data[cls].end_line);
                    PyEdge e{cls, PRISM_ROLE_VALUE};
                    if (ok() && !A.set_edges_arr(res, &e, 1u)) fail(PRISM_ERR_NOMEM);
                }
            }
        } else {
            fail(PRISM_ERR_UNSUPPORTED);
        }
        leave();
        return res;
    }

    uint32_t parse_dotted_name_expr() noexcept {
        if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
        const Token& first = advance();
        uint32_t nid = new_node(PRISM_AST_NAME, first.line, first.end_line);
        if (!ok()) return PRISM_NONE_U32;
        A.nodes.data[nid].ctx = PY_CTX_LOAD;
        if (!A.set_s1(nid, tok_src(first))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        while (accept(TokKind::DOT)) {
            if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
            const Token& at_t = advance();
            uint32_t attr = new_node(PRISM_AST_ATTRIBUTE, first.line, at_t.end_line);
            if (!ok()) return PRISM_NONE_U32;
            A.nodes.data[attr].ctx = PY_CTX_LOAD;
            if (!A.set_s1(attr, tok_src(at_t))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            PyEdge e{nid, PRISM_ROLE_VALUE};
            if (!A.set_edges_arr(attr, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            nid = attr;
        }
        return nid;
    }

    uint32_t parse_literal_or_dotted_value() noexcept {
        if (at(TokKind::NAME)) return parse_dotted_name_expr();
        if (at(TokKind::STRING) || at(TokKind::BYTES)) return parse_concat_strings();
        if (accept(TokKind::MINUS)) {
            const Token& m = prev();
            if (!at(TokKind::NUMBER)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
            uint8_t lhs_nk = cur().num_kind;
            uint32_t num = parse_number_const();
            if (!ok()) return PRISM_NONE_U32;
            uint32_t u = new_node(PRISM_AST_UNARY_OP, m.line, A.nodes.data[num].end_line);
            if (!ok()) return PRISM_NONE_U32;
            A.nodes.data[u].op = PY_UOP_USUB;
            PyEdge e{num, PRISM_ROLE_OPERAND};
            if (!A.set_edges_arr(u, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            if (accept(TokKind::PLUS) || accept(TokKind::MINUS)) {
                TokKind opk = prev().kind;
                if (!at(TokKind::NUMBER) || lhs_nk == NUM_IMAG || cur().num_kind != NUM_IMAG) {
                    fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32;
                }
                uint32_t im = parse_number_const();
                if (!ok()) return PRISM_NONE_U32;
                uint32_t b = new_node(PRISM_AST_BIN_OP, m.line, A.nodes.data[im].end_line);
                if (!ok()) return PRISM_NONE_U32;
                A.nodes.data[b].extra = (opk == TokKind::PLUS) ? PY_BOP_ADD : PY_BOP_SUB;
                PyEdge es[2] = {{u, PRISM_ROLE_LEFT}, {im, PRISM_ROLE_RIGHT}};
                if (!A.set_edges_arr(b, es, 2u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                return b;
            }
            return u;
        }
        if (at(TokKind::NUMBER)) {
            uint8_t lhs_nk = cur().num_kind;
            uint32_t num = parse_number_const();
            if (!ok()) return PRISM_NONE_U32;
            if (at(TokKind::PLUS) || at(TokKind::MINUS)) {
                TokKind opk = advance().kind;
                if (!at(TokKind::NUMBER) || lhs_nk == NUM_IMAG || cur().num_kind != NUM_IMAG) {
                    fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32;
                }
                uint32_t im = parse_number_const();
                if (!ok()) return PRISM_NONE_U32;
                uint32_t b = new_node(PRISM_AST_BIN_OP, A.nodes.data[num].line, A.nodes.data[im].end_line);
                if (!ok()) return PRISM_NONE_U32;
                A.nodes.data[b].extra = (opk == TokKind::PLUS) ? PY_BOP_ADD : PY_BOP_SUB;
                PyEdge es[2] = {{num, PRISM_ROLE_LEFT}, {im, PRISM_ROLE_RIGHT}};
                if (!A.set_edges_arr(b, es, 2u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                return b;
            }
            return num;
        }
        fail(PRISM_ERR_UNSUPPORTED);
        return PRISM_NONE_U32;
    }

    // ---------------- Expressions (exact precedence, iterative bin/bool/cmp) ----------------

    uint32_t parse_testlist_star_expr(bool allow_yield) noexcept {
        if (allow_yield && at(TokKind::KW_YIELD)) return parse_yield();
        uint32_t ln = cur().line;
        uint32_t first = parse_star_or_named_expr();
        if (!ok()) return PRISM_NONE_U32;
        if (!at(TokKind::COMMA)) {
            if (A.nodes.data[first].kind == PRISM_AST_STARRED) {
                fail(PRISM_ERR_UNSUPPORTED);
                return PRISM_NONE_U32;
            }
            return first;
        }
        EdgeFrame ef(edge_stack);
        if (!push_edge(edge_stack, first, PRISM_ROLE_ELTS)) return PRISM_NONE_U32;
        while (accept(TokKind::COMMA)) {
            if (at(TokKind::NEWLINE) || at(TokKind::SEMI) || at(TokKind::ENDMARKER) ||
                at(TokKind::EQ) || at(TokKind::COLON) || at(TokKind::RPAR) ||
                at(TokKind::RSQB) || at(TokKind::RBRACE)) {
                break;
            }
            uint32_t nx = parse_star_or_named_expr();
            if (!ok() || !push_edge(edge_stack, nx, PRISM_ROLE_ELTS)) return PRISM_NONE_U32;
        }
        uint32_t tup = new_node(PRISM_AST_TUPLE, ln, prev().end_line);
        if (!ok() || !A.set_edges_arr(tup, ef.ptr(), ef.count())) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        A.nodes.data[tup].ctx = PY_CTX_LOAD;
        return tup;
    }

    uint32_t parse_target_list(bool allow_star) noexcept {
        uint32_t ln = cur().line;
        auto one = [&]() noexcept -> uint32_t {
            if (allow_star && accept(TokKind::STAR)) {
                uint32_t sln = prev().line;
                uint32_t v = parse_bitor();
                if (!ok()) return PRISM_NONE_U32;
                uint32_t st = new_node(PRISM_AST_STARRED, sln, A.nodes.data[v].end_line);
                if (!ok()) return PRISM_NONE_U32;
                PyEdge e{v, PRISM_ROLE_VALUE};
                if (!A.set_edges_arr(st, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                return st;
            }
            return parse_bitor();
        };
        uint32_t first = one();
        if (!ok()) return PRISM_NONE_U32;
        if (!at(TokKind::COMMA)) {
            if (A.nodes.data[first].kind == PRISM_AST_STARRED) {
                fail(PRISM_ERR_UNSUPPORTED);
                return PRISM_NONE_U32;
            }
            return first;
        }
        EdgeFrame ef(edge_stack);
        if (!push_edge(edge_stack, first, PRISM_ROLE_ELTS)) return PRISM_NONE_U32;
        while (accept(TokKind::COMMA)) {
            if (at(TokKind::KW_IN)) break;
            uint32_t nx = one();
            if (!ok() || !push_edge(edge_stack, nx, PRISM_ROLE_ELTS)) return PRISM_NONE_U32;
        }
        uint32_t tup = new_node(PRISM_AST_TUPLE, ln, prev().end_line);
        if (!ok() || !A.set_edges_arr(tup, ef.ptr(), ef.count())) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        return tup;
    }

    uint32_t parse_star_or_named_expr() noexcept {
        if (accept(TokKind::STAR)) {
            uint32_t sln = prev().line;
            uint32_t v = parse_bitor();
            if (!ok()) return PRISM_NONE_U32;
            uint32_t st = new_node(PRISM_AST_STARRED, sln, A.nodes.data[v].end_line);
            if (!ok()) return PRISM_NONE_U32;
            A.nodes.data[st].ctx = PY_CTX_LOAD;
            PyEdge e{v, PRISM_ROLE_VALUE};
            if (!A.set_edges_arr(st, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            return st;
        }
        return parse_named_expr();
    }

    uint32_t parse_yield() noexcept {
        const Token& yt = advance(); // yield
        if (accept(TokKind::KW_FROM)) {
            uint32_t v = parse_expr_no_walrus();
            if (!ok()) return PRISM_NONE_U32;
            uint32_t nid = new_node(PRISM_AST_YIELD_FROM, yt.line, prev().end_line);
            if (!ok()) return PRISM_NONE_U32;
            PyEdge e{v, PRISM_ROLE_VALUE};
            if (!A.set_edges_arr(nid, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            return nid;
        }
        uint32_t nid = new_node(PRISM_AST_YIELD, yt.line, yt.end_line);
        if (!ok()) return PRISM_NONE_U32;
        if (!at(TokKind::NEWLINE) && !at(TokKind::SEMI) && !at(TokKind::ENDMARKER) &&
            !at(TokKind::RPAR) && !at(TokKind::RSQB) && !at(TokKind::RBRACE) && !at(TokKind::EQ)) {
            uint32_t v = parse_testlist_star_expr(false);
            if (!ok()) return PRISM_NONE_U32;
            PyEdge e{v, PRISM_ROLE_VALUE};
            if (!A.set_edges_arr(nid, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            A.nodes.data[nid].end_line = prev().end_line;
        }
        return nid;
    }

    static bool is_expr_terminator(TokKind k) noexcept {
        return k == TokKind::COMMA || k == TokKind::RPAR || k == TokKind::RSQB ||
               k == TokKind::RBRACE || k == TokKind::COLON || k == TokKind::NEWLINE ||
               k == TokKind::SEMI || k == TokKind::ENDMARKER;
    }

    uint32_t try_fast_leaf_expr() noexcept {
        if (depth + 3 > kMaxDepth) return PRISM_NONE_U32;
        const Token& t = cur();
        TokKind k = t.kind;
        if (k != TokKind::STRING && k != TokKind::NAME && k != TokKind::NUMBER &&
            k != TokKind::BYTES && k != TokKind::KW_NONE && k != TokKind::KW_TRUE &&
            k != TokKind::KW_FALSE) {
            return PRISM_NONE_U32;
        }
        if (!is_expr_terminator(peek().kind)) return PRISM_NONE_U32;
        if (k == TokKind::NUMBER) return parse_number_const();
        advance();
        if (k == TokKind::NAME) {
            uint32_t r = new_node(PRISM_AST_NAME, t.line, t.end_line);
            if (ok()) {
                A.nodes.data[r].ctx = PY_CTX_LOAD;
                if (!imports_only && !A.set_s1(r, tok_src(t))) fail(PRISM_ERR_NOMEM);
            }
            return r;
        }
        uint32_t c = new_node(PRISM_AST_CONSTANT, t.line, t.end_line);
        if (!ok()) return PRISM_NONE_U32;
        if (k == TokKind::STRING || k == TokKind::BYTES) {
            if (!imports_only && !A.set_s1(c, tok_val(t))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            bool first_is_u = (k == TokKind::STRING && (t.flags & 8u) != 0u);
            if (k == TokKind::BYTES) {
                A.nodes.data[c].flags |= static_cast<uint16_t>(PYF_CONST_BYTES);
            } else {
                A.nodes.data[c].flags |= static_cast<uint16_t>(PYF_CONST_STR);
                if (first_is_u) A.nodes.data[c].flags |= static_cast<uint16_t>(PYF_CONST_U_PREFIX);
            }
        } else if (k == TokKind::KW_NONE) {
            A.nodes.data[c].flags |= PYF_CONST_NONE;
        } else if (k == TokKind::KW_TRUE) {
            A.nodes.data[c].flags |= PYF_CONST_TRUE;
        } else {
            A.nodes.data[c].flags |= PYF_CONST_FALSE;
        }
        return c;
    }

    uint32_t parse_named_expr() noexcept {
        uint32_t fast = try_fast_leaf_expr();
        if (fast != PRISM_NONE_U32 || !ok()) return fast;
        if (!enter()) return PRISM_NONE_U32;
        bool bare_name = (cur().kind == TokKind::NAME && peek().kind == TokKind::COLONEQ);
        uint32_t e = parse_expr_no_walrus();
        if (ok() && accept(TokKind::COLONEQ)) {
            if (!bare_name || A.nodes.data[e].kind != PRISM_AST_NAME) {
                fail(PRISM_ERR_UNSUPPORTED);
                leave();
                return PRISM_NONE_U32;
            }
            A.nodes.data[e].ctx = PY_CTX_STORE;
            uint32_t val = parse_expr_no_walrus();
            if (!ok()) { leave(); return PRISM_NONE_U32; }
            uint32_t ne = new_node(PRISM_AST_NAMED_EXPR, A.nodes.data[e].line, A.nodes.data[val].end_line);
            if (!ok()) { leave(); return PRISM_NONE_U32; }
            PyEdge es[2] = {{e, PRISM_ROLE_TARGET}, {val, PRISM_ROLE_VALUE}};
            if (!A.set_edges_arr(ne, es, 2u)) fail(PRISM_ERR_NOMEM);
            e = ne;
        }
        leave();
        return e;
    }

    uint32_t parse_expr_no_walrus() noexcept {
        uint32_t fast = try_fast_leaf_expr();
        if (fast != PRISM_NONE_U32 || !ok()) return fast;
        if (!enter()) return PRISM_NONE_U32;
        uint32_t r = PRISM_NONE_U32;
        if (at(TokKind::KW_LAMBDA)) {
            r = parse_lambda();
        } else {
            uint32_t body = parse_or();
            if (ok() && accept(TokKind::KW_IF)) {
                uint32_t tst = parse_or();
                if (!ok() || !expect(TokKind::KW_ELSE)) { leave(); return PRISM_NONE_U32; }
                uint32_t orelse = parse_expr_no_walrus();
                if (!ok()) { leave(); return PRISM_NONE_U32; }
                r = new_node(PRISM_AST_IF_EXP, A.nodes.data[body].line, A.nodes.data[orelse].end_line);
                if (ok()) {
                    PyEdge es[3] = {{tst, PRISM_ROLE_TEST}, {body, PRISM_ROLE_BODY}, {orelse, PRISM_ROLE_ORELSE}};
                    if (!A.set_edges_arr(r, es, 3u)) fail(PRISM_ERR_NOMEM);
                }
            } else {
                r = body;
            }
        }
        leave();
        return r;
    }

    uint32_t parse_lambda() noexcept {
        const Token& lt = advance(); // lambda
        uint32_t args_nd = parse_arguments(TokKind::COLON, false);
        if (!ok() || !expect(TokKind::COLON)) return PRISM_NONE_U32;
        uint32_t body = parse_expr_no_walrus();
        if (!ok()) return PRISM_NONE_U32;
        uint32_t nid = new_node(PRISM_AST_LAMBDA, lt.line, A.nodes.data[body].end_line);
        if (!ok()) return PRISM_NONE_U32;
        PyEdge es[2] = {{args_nd, PRISM_ROLE_PARAM_ARGS}, {body, PRISM_ROLE_BODY}};
        if (!A.set_edges_arr(nid, es, 2u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        return nid;
    }

    uint32_t parse_or() noexcept {
        uint32_t first = parse_and();
        if (!ok() || !at(TokKind::KW_OR)) return first;
        EdgeFrame ef(edge_stack);
        if (!push_edge(edge_stack, first, PRISM_ROLE_VALUES)) return PRISM_NONE_U32;
        while (accept(TokKind::KW_OR)) {
            uint32_t nx = parse_and();
            if (!ok() || !push_edge(edge_stack, nx, PRISM_ROLE_VALUES)) return PRISM_NONE_U32;
        }
        uint32_t b = new_node(PRISM_AST_BOOL_OP, A.nodes.data[first].line, A.nodes.data[edge_stack.data[edge_stack.len - 1u].child].end_line);
        if (!ok() || !A.set_edges_arr(b, ef.ptr(), ef.count())) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        A.nodes.data[b].op = PY_BOOL_OR;
        return b;
    }

    uint32_t parse_and() noexcept {
        uint32_t first = parse_not();
        if (!ok() || !at(TokKind::KW_AND)) return first;
        EdgeFrame ef(edge_stack);
        if (!push_edge(edge_stack, first, PRISM_ROLE_VALUES)) return PRISM_NONE_U32;
        while (accept(TokKind::KW_AND)) {
            uint32_t nx = parse_not();
            if (!ok() || !push_edge(edge_stack, nx, PRISM_ROLE_VALUES)) return PRISM_NONE_U32;
        }
        uint32_t b = new_node(PRISM_AST_BOOL_OP, A.nodes.data[first].line, A.nodes.data[edge_stack.data[edge_stack.len - 1u].child].end_line);
        if (!ok() || !A.set_edges_arr(b, ef.ptr(), ef.count())) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        A.nodes.data[b].op = PY_BOOL_AND;
        return b;
    }

    uint32_t parse_not() noexcept {
        if (accept(TokKind::KW_NOT)) {
            if (!enter()) return PRISM_NONE_U32;
            const Token& nt = prev();
            uint32_t op = parse_not();
            leave();
            if (!ok()) return PRISM_NONE_U32;
            uint32_t u = new_node(PRISM_AST_UNARY_OP, nt.line, A.nodes.data[op].end_line);
            if (!ok()) return PRISM_NONE_U32;
            A.nodes.data[u].op = PY_UOP_NOT;
            PyEdge e{op, PRISM_ROLE_OPERAND};
            if (!A.set_edges_arr(u, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            return u;
        }
        return parse_compare();
    }

    uint32_t parse_compare() noexcept {
        uint32_t left = parse_bitor();
        if (!ok()) return PRISM_NONE_U32;
        EdgeFrame ef(edge_stack);
        uint32_t last_eln = A.nodes.data[left].end_line;
        while (ok()) {
            uint32_t cmp = 0u;
            uint32_t op_ln = cur().line;
            if (accept(TokKind::EQEQ)) cmp = PRISM_CMPOP_EQ;
            else if (accept(TokKind::NOTEQ)) cmp = PRISM_CMPOP_NOTEQ;
            else if (accept(TokKind::LT)) cmp = PRISM_CMPOP_LT;
            else if (accept(TokKind::LTE)) cmp = PRISM_CMPOP_LTE;
            else if (accept(TokKind::GT)) cmp = PRISM_CMPOP_GT;
            else if (accept(TokKind::GTE)) cmp = PRISM_CMPOP_GTE;
            else if (accept(TokKind::KW_IN)) cmp = PRISM_CMPOP_IN;
            else if (at(TokKind::KW_NOT) && peek().kind == TokKind::KW_IN) { advance(); advance(); cmp = PRISM_CMPOP_NOTIN; }
            else if (accept(TokKind::KW_IS)) cmp = accept(TokKind::KW_NOT) ? PRISM_CMPOP_ISNOT : PRISM_CMPOP_IS;
            else break;

            if (ef.count() == 0 && !push_edge(edge_stack, left, PRISM_ROLE_LEFT)) return PRISM_NONE_U32;
            uint32_t op_nd = new_node(PRISM_AST_CMP_OP, op_ln, op_ln);
            if (!ok()) return PRISM_NONE_U32;
            A.nodes.data[op_nd].extra = cmp;
            uint32_t r = parse_bitor();
            if (!ok()) return PRISM_NONE_U32;
            if (!push_edge(edge_stack, op_nd, PRISM_ROLE_OPS) || !push_edge(edge_stack, r, PRISM_ROLE_COMPARATORS)) return PRISM_NONE_U32;
            last_eln = A.nodes.data[r].end_line;
        }
        if (ef.count() == 0) return left;
        uint32_t c = new_node(PRISM_AST_COMPARE, A.nodes.data[left].line, last_eln);
        if (!ok() || !A.set_edges_arr(c, ef.ptr(), ef.count())) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        return c;
    }

    uint32_t make_binop(uint32_t l, uint32_t r, uint32_t bop) noexcept {
        uint32_t b = new_node(PRISM_AST_BIN_OP, A.nodes.data[l].line, A.nodes.data[r].end_line);
        if (!ok()) return PRISM_NONE_U32;
        A.nodes.data[b].extra = bop;
        PyEdge es[2] = {{l, PRISM_ROLE_LEFT}, {r, PRISM_ROLE_RIGHT}};
        if (!A.set_edges_arr(b, es, 2u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        return b;
    }

    uint32_t parse_bitor() noexcept {
        uint32_t l = parse_bitxor();
        while (ok() && accept(TokKind::PIPE)) { uint32_t r = parse_bitxor(); if (!ok()) return PRISM_NONE_U32; l = make_binop(l, r, PY_BOP_BITOR); }
        return l;
    }
    uint32_t parse_bitxor() noexcept {
        uint32_t l = parse_bitand();
        while (ok() && accept(TokKind::CARET)) { uint32_t r = parse_bitand(); if (!ok()) return PRISM_NONE_U32; l = make_binop(l, r, PY_BOP_BITXOR); }
        return l;
    }
    uint32_t parse_bitand() noexcept {
        uint32_t l = parse_shift();
        while (ok() && accept(TokKind::AMP)) { uint32_t r = parse_shift(); if (!ok()) return PRISM_NONE_U32; l = make_binop(l, r, PY_BOP_BITAND); }
        return l;
    }
    uint32_t parse_shift() noexcept {
        uint32_t l = parse_arith();
        while (ok()) {
            uint32_t op = 0;
            if (accept(TokKind::LSHIFT)) op = PY_BOP_LSHIFT;
            else if (accept(TokKind::RSHIFT)) op = PY_BOP_RSHIFT;
            else break;
            uint32_t r = parse_arith();
            if (!ok()) return PRISM_NONE_U32;
            l = make_binop(l, r, op);
        }
        return l;
    }
    uint32_t parse_arith() noexcept {
        uint32_t l = parse_term();
        while (ok()) {
            uint32_t op = 0;
            if (accept(TokKind::PLUS)) op = PY_BOP_ADD;
            else if (accept(TokKind::MINUS)) op = PY_BOP_SUB;
            else break;
            uint32_t r = parse_term();
            if (!ok()) return PRISM_NONE_U32;
            l = make_binop(l, r, op);
        }
        return l;
    }
    uint32_t parse_term() noexcept {
        uint32_t l = parse_factor();
        while (ok()) {
            uint32_t op = 0;
            if (accept(TokKind::STAR)) op = PY_BOP_MULT;
            else if (accept(TokKind::AT)) op = PY_BOP_MATMULT;
            else if (accept(TokKind::SLASH)) op = PY_BOP_DIV;
            else if (accept(TokKind::DOUBLESLASH)) op = PY_BOP_FLOORDIV;
            else if (accept(TokKind::PERCENT)) op = PY_BOP_MOD;
            else break;
            uint32_t r = parse_factor();
            if (!ok()) return PRISM_NONE_U32;
            l = make_binop(l, r, op);
        }
        return l;
    }
    uint32_t parse_factor() noexcept {
        uint8_t uop = 0;
        if (accept(TokKind::PLUS)) uop = PY_UOP_UADD;
        else if (accept(TokKind::MINUS)) uop = PY_UOP_USUB;
        else if (accept(TokKind::TILDE)) uop = PY_UOP_INVERT;
        if (uop != 0) {
            if (!enter()) return PRISM_NONE_U32;
            const Token& ut = prev();
            uint32_t operand = parse_factor();
            leave();
            if (!ok()) return PRISM_NONE_U32;
            uint32_t u = new_node(PRISM_AST_UNARY_OP, ut.line, A.nodes.data[operand].end_line);
            if (!ok()) return PRISM_NONE_U32;
            A.nodes.data[u].op = uop;
            PyEdge e{operand, PRISM_ROLE_OPERAND};
            if (!A.set_edges_arr(u, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            return u;
        }
        return parse_power();
    }
    uint32_t parse_power() noexcept {
        uint32_t base = parse_await_primary();
        if (ok() && accept(TokKind::DOUBLESTAR)) {
            if (!enter()) return PRISM_NONE_U32;
            uint32_t exp = parse_factor(); // Python grammar: `-2**2 == -(2**2)`, `2**-2 == 2**(-2)`
            leave();
            if (!ok()) return PRISM_NONE_U32;
            return make_binop(base, exp, PY_BOP_POW);
        }
        return base;
    }
    uint32_t parse_await_primary() noexcept {
        if (accept(TokKind::KW_AWAIT)) {
            const Token& at_t = prev();
            uint32_t v = parse_primary();
            if (!ok()) return PRISM_NONE_U32;
            uint32_t aw = new_node(PRISM_AST_AWAIT, at_t.line, A.nodes.data[v].end_line);
            if (!ok()) return PRISM_NONE_U32;
            PyEdge e{v, PRISM_ROLE_VALUE};
            if (!A.set_edges_arr(aw, &e, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            return aw;
        }
        return parse_primary();
    }

    bool parse_call_args_into(Buf<PyEdge>& es, uint8_t pos_role, uint8_t kw_role, bool allow_genexp = true) noexcept {
        bool seen_kw = false;
        bool seen_kw_unpack = false;
        uint32_t arg_cnt = 0;
        while (!at(TokKind::RPAR) && ok()) {
            if (accept(TokKind::DOUBLESTAR)) {
                const Token& st = prev();
                seen_kw = true;
                seen_kw_unpack = true;
                uint32_t val = parse_expr_no_walrus();
                if (!ok()) return false;
                uint32_t kw = new_node(PRISM_AST_KEYWORD, st.line, A.nodes.data[val].end_line);
                if (!ok()) return false;
                PyEdge e{val, PRISM_ROLE_VALUE};
                if (!A.set_edges_arr(kw, &e, 1u)) { fail(PRISM_ERR_NOMEM); return false; }
                if (!push_edge(es, kw, kw_role)) return false;
                ++arg_cnt;
            } else if (accept(TokKind::STAR)) {
                if (seen_kw_unpack) { fail(PRISM_ERR_UNSUPPORTED); return false; }
                const Token& st = prev();
                uint32_t val = parse_expr_no_walrus();
                if (!ok()) return false;
                uint32_t sn = new_node(PRISM_AST_STARRED, st.line, A.nodes.data[val].end_line);
                if (!ok()) return false;
                A.nodes.data[sn].ctx = PY_CTX_LOAD;
                PyEdge e{val, PRISM_ROLE_VALUE};
                if (!A.set_edges_arr(sn, &e, 1u)) { fail(PRISM_ERR_NOMEM); return false; }
                if (!push_edge(es, sn, pos_role)) return false;
                ++arg_cnt;
            } else if (at(TokKind::NAME) && peek().kind == TokKind::EQ) {
                seen_kw = true;
                const Token& kn = advance();
                advance(); // =
                uint32_t val = parse_expr_no_walrus();
                if (!ok()) return false;
                uint32_t kw = new_node(PRISM_AST_KEYWORD, kn.line, A.nodes.data[val].end_line);
                if (!ok() || !A.set_s1(kw, tok_src(kn))) { fail(PRISM_ERR_NOMEM); return false; }
                PyEdge e{val, PRISM_ROLE_VALUE};
                if (!A.set_edges_arr(kw, &e, 1u)) { fail(PRISM_ERR_NOMEM); return false; }
                if (!push_edge(es, kw, kw_role)) return false;
                ++arg_cnt;
            } else {
                if (seen_kw) { fail(PRISM_ERR_UNSUPPORTED); return false; }
                uint32_t e0 = parse_named_expr();
                if (!ok()) return false;
                if (at(TokKind::KW_FOR) || (at(TokKind::KW_ASYNC) && peek().kind == TokKind::KW_FOR)) {
                    // CPython requires parens around generator expr if not the sole call arg or in class bases
                    if (!allow_genexp || arg_cnt > 0) { fail(PRISM_ERR_UNSUPPORTED); return false; }
                    uint32_t gen = parse_comp_tail(PRISM_AST_GENERATOR_EXP, e0, A.nodes.data[e0].line, false);
                    if (!ok() || !push_edge(es, gen, pos_role)) return false;
                    if (!at(TokKind::RPAR)) { fail(PRISM_ERR_UNSUPPORTED); return false; }
                    break;
                }
                if (!push_edge(es, e0, pos_role)) return false;
                ++arg_cnt;
            }
            if (!accept(TokKind::COMMA)) break;
        }
        return ok();
    }

    uint32_t parse_slice_item() noexcept {
        uint32_t ln = cur().line;
        bool has_lower = false, has_upper = false, has_step = false;
        uint32_t lower = PRISM_NONE_U32, upper = PRISM_NONE_U32, step = PRISM_NONE_U32;
        bool lower_had_lpar = false;
        if (!at(TokKind::COLON)) {
            lower_had_lpar = at(TokKind::LPAR);
            lower = parse_named_expr();
            if (!ok()) return PRISM_NONE_U32;
            has_lower = true;
        }
        if (!accept(TokKind::COLON)) return lower;
        if (has_lower && !lower_had_lpar && A.nodes.data[lower].kind == PRISM_AST_NAMED_EXPR) {
            fail(PRISM_ERR_UNSUPPORTED);
            return PRISM_NONE_U32;
        }
        if (!at(TokKind::COLON) && !at(TokKind::COMMA) && !at(TokKind::RSQB)) {
            upper = parse_expr_no_walrus();
            if (!ok()) return PRISM_NONE_U32;
            has_upper = true;
        }
        if (accept(TokKind::COLON)) {
            if (!at(TokKind::COMMA) && !at(TokKind::RSQB)) {
                step = parse_expr_no_walrus();
                if (!ok()) return PRISM_NONE_U32;
                has_step = true;
            }
        }
        // Encode lower/upper/step presence in node.extra bits 0,1,2 so unparse emits exact `a:b:c`!
        uint32_t sl = new_node(PRISM_AST_SLICE, ln, prev().end_line);
        if (!ok()) return PRISM_NONE_U32;
        uint32_t mask = (has_lower ? 1u : 0u) | (has_upper ? 2u : 0u) | (has_step ? 4u : 0u);
        A.nodes.data[sl].extra = mask;
        PyEdge es[3];
        size_t ecnt = 0;
        if (has_lower) es[ecnt++] = PyEdge{lower, PRISM_ROLE_OTHER};
        if (has_upper) es[ecnt++] = PyEdge{upper, PRISM_ROLE_OTHER};
        if (has_step) es[ecnt++] = PyEdge{step, PRISM_ROLE_OTHER};
        if (!A.set_edges_arr(sl, es, ecnt)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        return sl;
    }

    uint32_t parse_primary() noexcept {
        uint32_t e = parse_atom();
        while (ok()) {
            if (accept(TokKind::DOT)) {
                if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                const Token& attr = advance();
                uint32_t an = new_node(PRISM_AST_ATTRIBUTE, A.nodes.data[e].line, attr.end_line);
                if (!ok()) return PRISM_NONE_U32;
                A.nodes.data[an].ctx = PY_CTX_LOAD;
                if (!A.set_s1(an, tok_src(attr))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                PyEdge ed{e, PRISM_ROLE_VALUE};
                if (!A.set_edges_arr(an, &ed, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                e = an;
            } else if (accept(TokKind::LPAR)) {
                EdgeFrame ef(edge_stack);
                if (!push_edge(edge_stack, e, PRISM_ROLE_FUNC)) return PRISM_NONE_U32;
                if (!parse_call_args_into(edge_stack, PRISM_ROLE_ARGS, PRISM_ROLE_KEYWORDS)) return PRISM_NONE_U32;
                if (!expect(TokKind::RPAR)) return PRISM_NONE_U32;
                uint32_t call = new_node(PRISM_AST_CALL, A.nodes.data[e].line, prev().end_line);
                if (!ok() || !A.set_edges_arr(call, ef.ptr(), ef.count())) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                e = call;
            } else if (accept(TokKind::LSQB)) {
                uint32_t sl_ln = cur().line;
                uint32_t first = parse_slice_item();
                if (!ok()) return PRISM_NONE_U32;
                uint32_t sl = first;
                if (at(TokKind::COMMA)) {
                    EdgeFrame ef(edge_stack);
                    if (!push_edge(edge_stack, first, PRISM_ROLE_ELTS)) return PRISM_NONE_U32;
                    while (accept(TokKind::COMMA)) {
                        if (at(TokKind::RSQB)) break;
                        uint32_t nx = parse_slice_item();
                        if (!ok() || !push_edge(edge_stack, nx, PRISM_ROLE_ELTS)) return PRISM_NONE_U32;
                    }
                    sl = new_node(PRISM_AST_TUPLE, sl_ln, prev().end_line);
                    if (!ok() || !A.set_edges_arr(sl, ef.ptr(), ef.count())) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                    A.nodes.data[sl].ctx = PY_CTX_LOAD;
                }
                if (!expect(TokKind::RSQB)) return PRISM_NONE_U32;
                uint32_t sub = new_node(PRISM_AST_SUBSCRIPT, A.nodes.data[e].line, prev().end_line);
                if (!ok()) return PRISM_NONE_U32;
                A.nodes.data[sub].ctx = PY_CTX_LOAD;
                PyEdge es[2] = {{e, PRISM_ROLE_VALUE}, {sl, PRISM_ROLE_SLICE}};
                if (!A.set_edges_arr(sub, es, 2u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                e = sub;
            } else {
                break;
            }
        }
        return e;
    }

    uint32_t parse_comp_tail(uint8_t comp_kind, uint32_t elt_or_key, uint32_t ln, bool is_dict, uint32_t dval = PRISM_NONE_U32) noexcept {
        Buf<PyEdge> es;
        if (is_dict) {
            if (!push_edge(es, elt_or_key, PRISM_ROLE_KEY) || !push_edge(es, dval, PRISM_ROLE_VALUE)) return PRISM_NONE_U32;
        } else {
            if (!push_edge(es, elt_or_key, PRISM_ROLE_ELT)) return PRISM_NONE_U32;
        }
        while (ok()) {
            bool is_async = accept(TokKind::KW_ASYNC);
            if (!at(TokKind::KW_FOR)) {
                if (is_async) fail(PRISM_ERR_UNSUPPORTED);
                break;
            }
            const Token& ft = advance();
            uint32_t tgt = parse_target_list(true);
            if (!ok() || !set_target_ctx(tgt, PY_CTX_STORE)) return PRISM_NONE_U32;
            if (!expect(TokKind::KW_IN)) return PRISM_NONE_U32;
            uint32_t it = parse_or();
            if (!ok()) return PRISM_NONE_U32;
            Buf<PyEdge> ges;
            if (!push_edge(ges, tgt, PRISM_ROLE_TARGET) || !push_edge(ges, it, PRISM_ROLE_ITER)) return PRISM_NONE_U32;
            while (accept(TokKind::KW_IF)) {
                uint32_t cond = parse_or();
                if (!ok() || !push_edge(ges, cond, PRISM_ROLE_IFS)) return PRISM_NONE_U32;
            }
            uint32_t g = new_node(PRISM_AST_COMPREHENSION, ft.line, prev().end_line);
            if (!ok() || !A.set_edges(g, ges)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            if (is_async) A.nodes.data[g].flags |= PYF_COMP_ASYNC;
            if (!push_edge(es, g, PRISM_ROLE_GENERATORS)) return PRISM_NONE_U32;
        }
        uint32_t c = new_node(comp_kind, ln, prev().end_line);
        if (!ok() || !A.set_edges(c, es)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        return c;
    }

    uint32_t parse_number_const() noexcept {
        const Token& t = advance();
        ByteSpan raw = tok_src(t);
        if (t.num_kind == NUM_INT && raw.len > 4000u) {
            bool is_dec = !(raw.len >= 2u && raw.ptr[0] == '0' &&
                            (prism::ds::ascii_lower(raw.ptr[1]) == 'x' ||
                             prism::ds::ascii_lower(raw.ptr[1]) == 'o' ||
                             prism::ds::ascii_lower(raw.ptr[1]) == 'b'));
            if (is_dec) {
                size_t digits = 0u;
                for (size_t i = 0; i < raw.len; ++i) {
                    if (raw.ptr[i] != '_') ++digits;
                }
                if (digits > 4000u) {
                    // Defer near/above CPython sys.get_int_max_str_digits() (default 4300) to CPython ast.parse
                    fail(PRISM_ERR_UNSUPPORTED);
                    return PRISM_NONE_U32;
                }
            }
        }
        uint32_t c = new_node(PRISM_AST_CONSTANT, t.line, t.end_line);
        if (!ok()) return PRISM_NONE_U32;
        if (imports_only) return c;
        if (!A.set_s1(c, raw)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        if (t.num_kind == NUM_INT) {
            A.nodes.data[c].flags |= PYF_CONST_INT;
            // Parse exact signed 32-bit value if it fits, else keep raw string for unparse/dump check
            uint64_t val = 0;
            bool fits_u64 = true;
            uint32_t base = 10u;
            size_t i = 0;
            if (raw.len >= 2 && raw.ptr[0] == '0') {
                uint8_t p1 = prism::ds::ascii_lower(raw.ptr[1]);
                if (p1 == 'x') { base = 16u; i = 2u; }
                else if (p1 == 'o') { base = 8u; i = 2u; }
                else if (p1 == 'b') { base = 2u; i = 2u; }
            }
            for (; i < raw.len; ++i) {
                if (raw.ptr[i] == '_') continue;
                int d = hex_val(raw.ptr[i]);
                if (d < 0 || static_cast<uint32_t>(d) >= base) { fits_u64 = false; break; }
                if (val > (0xFFFFFFFFFFFFFFFFULL - static_cast<uint64_t>(d)) / base) { fits_u64 = false; break; }
                val = val * base + static_cast<uint64_t>(d);
            }
            if (fits_u64 && val <= 0x7FFFFFFFULL) {
                A.nodes.data[c].extra = static_cast<uint32_t>(val);
                A.nodes.data[c].flags |= PYF_RAW_STR_QUOTED; // reuse flag: means extra holds exact i32!
            } else if (!fits_u64 && raw.len > 4000u) {
                // Big int literal (e.g. > int_max_str_digits) - mark by leaving flag off, emit checks if unparsed/dumped
            }
        } else if (t.num_kind == NUM_FLOAT) {
            A.nodes.data[c].flags |= PYF_CONST_FLOAT;
        } else {
            A.nodes.data[c].flags |= PYF_CONST_COMPLEX;
        }
        return c;
    }

    uint32_t parse_fstring_one(Buf<PyEdge>& out_parts, uint32_t* out_eln) noexcept {
        advance(); // FSTRING_START
        while (!at(TokKind::FSTRING_END) && !at(TokKind::ENDMARKER) && ok()) {
            if (at(TokKind::FSTRING_MIDDLE)) {
                const Token& mt = advance();
                uint32_t c = new_node(PRISM_AST_CONSTANT, mt.line, mt.end_line);
                if (!ok() || !A.set_s1(c, tok_val(mt))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                A.nodes.data[c].flags |= PYF_CONST_STR;
                if (!push_edge(out_parts, c, PRISM_ROLE_VALUES)) return PRISM_NONE_U32;
            } else if (accept(TokKind::LBRACE)) {
                uint32_t bln = prev().line;
                size_t lbrace_end = prev().src_end;
                size_t expr_src_start = cur().src_start;
                uint32_t expr = parse_testlist_star_expr(true);
                if (!ok()) return PRISM_NONE_U32;
                size_t expr_src_end = prev().src_end;
                bool has_debug_eq = false;
                uint8_t conv = 0u;
                // Check debug `=` specifier (`f"{x=}"`): fail closed if whitespace/comments appear around `{`, expr, or `=`
                if (accept(TokKind::EQ)) {
                    has_debug_eq = true;
                    size_t eq_start = prev().src_start;
                    size_t dbg_end = prev().src_end;
                    if (lbrace_end != expr_src_start || expr_src_end != eq_start || cur().src_start != dbg_end) {
                        fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32;
                    }
                    for (size_t k = expr_src_start; k < dbg_end; ++k) {
                        if (src.ptr[k] == '#' || src.ptr[k] == '\n' || src.ptr[k] == '\r') {
                            fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32;
                        }
                    }
                    uint32_t dc = new_node(PRISM_AST_CONSTANT, bln, prev().end_line);
                    if (!ok() || !A.set_s1(dc, ByteSpan{src.ptr + expr_src_start, dbg_end - expr_src_start})) {
                        fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32;
                    }
                    A.nodes.data[dc].flags |= PYF_CONST_STR;
                    if (!push_edge(out_parts, dc, PRISM_ROLE_VALUES)) return PRISM_NONE_U32;
                }
                if (accept(TokKind::EXCLAM)) {
                    if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                    ByteSpan cv = tok_src(advance());
                    if (cv.len != 1 || (cv.ptr[0] != 's' && cv.ptr[0] != 'r' && cv.ptr[0] != 'a')) {
                        fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32;
                    }
                    conv = cv.ptr[0];
                } else if (has_debug_eq && !at(TokKind::COLON)) {
                    conv = 'r';
                }
                uint32_t fmt_spec = PRISM_NONE_U32;
                if (accept(TokKind::COLON)) {
                    Buf<PyEdge> fparts;
                    while (!at(TokKind::RBRACE) && !at(TokKind::ENDMARKER) && ok()) {
                        if (at(TokKind::FSTRING_MIDDLE)) {
                            const Token& mt = advance();
                            uint32_t fc = new_node(PRISM_AST_CONSTANT, mt.line, mt.end_line);
                            if (!ok() || !A.set_s1(fc, tok_val(mt))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                            A.nodes.data[fc].flags |= PYF_CONST_STR;
                            if (!push_edge(fparts, fc, PRISM_ROLE_VALUES)) return PRISM_NONE_U32;
                        } else if (accept(TokKind::LBRACE)) {
                            uint32_t nexpr = parse_named_expr();
                            if (!ok()) return PRISM_NONE_U32;
                            uint8_t nconv = 0u;
                            if (accept(TokKind::EXCLAM)) {
                                if (!at(TokKind::NAME)) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                                ByteSpan cv = tok_src(advance());
                                if (cv.len != 1 || (cv.ptr[0] != 's' && cv.ptr[0] != 'r' && cv.ptr[0] != 'a')) {
                                    fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32;
                                }
                                nconv = cv.ptr[0];
                            }
                            if (accept(TokKind::COLON)) {
                                // Deeply nested format spec inside format spec -> fail closed for simplicity
                                fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32;
                            }
                            if (!expect(TokKind::RBRACE)) return PRISM_NONE_U32;
                            uint32_t nfv = new_node(PRISM_AST_FORMATTED_VALUE, A.nodes.data[nexpr].line, prev().end_line);
                            if (!ok()) return PRISM_NONE_U32;
                            A.nodes.data[nfv].op = nconv;
                            PyEdge ne{nexpr, PRISM_ROLE_VALUE};
                            if (!A.set_edges_arr(nfv, &ne, 1u)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                            if (!push_edge(fparts, nfv, PRISM_ROLE_VALUES)) return PRISM_NONE_U32;
                        } else {
                            fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32;
                        }
                    }
                    fmt_spec = new_node(PRISM_AST_JOINED_STR, bln, cur().end_line);
                    if (!ok() || !A.set_edges(fmt_spec, fparts)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                }
                if (!expect(TokKind::RBRACE)) return PRISM_NONE_U32;
                uint32_t fv = new_node(PRISM_AST_FORMATTED_VALUE, bln, prev().end_line);
                if (!ok()) return PRISM_NONE_U32;
                A.nodes.data[fv].op = conv;
                PyEdge fves[2];
                size_t fvcnt = 0;
                fves[fvcnt++] = PyEdge{expr, PRISM_ROLE_VALUE};
                if (fmt_spec != PRISM_NONE_U32) fves[fvcnt++] = PyEdge{fmt_spec, PRISM_ROLE_OTHER};
                if (!A.set_edges_arr(fv, fves, fvcnt)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                if (!push_edge(out_parts, fv, PRISM_ROLE_VALUES)) return PRISM_NONE_U32;
            } else {
                fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32;
            }
        }
        if (!expect(TokKind::FSTRING_END)) return PRISM_NONE_U32;
        *out_eln = prev().end_line;
        return 1u;
    }

    uint32_t parse_concat_strings() noexcept {
        uint32_t ln = cur().line, eln = cur().end_line;
        bool is_bytes = (cur().kind == TokKind::BYTES);
        bool first_is_u = (cur().kind == TokKind::STRING && (cur().flags & 8u) != 0u);
        if (cur().kind != TokKind::FSTRING_START) {
            TokKind nk = peek().kind;
            if (nk != TokKind::STRING && nk != TokKind::BYTES && nk != TokKind::FSTRING_START) {
                const Token& t = advance();
                uint32_t c = new_node(PRISM_AST_CONSTANT, ln, t.end_line);
                if (!ok()) return PRISM_NONE_U32;
                if (!imports_only && !A.set_s1(c, tok_val(t))) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                if (is_bytes) {
                    A.nodes.data[c].flags |= static_cast<uint16_t>(PYF_CONST_BYTES);
                } else {
                    A.nodes.data[c].flags |= static_cast<uint16_t>(PYF_CONST_STR);
                    if (first_is_u) A.nodes.data[c].flags |= static_cast<uint16_t>(PYF_CONST_U_PREFIX);
                }
                return c;
            }
        }
        bool has_fstr = false;
        Buf<uint8_t> flat;
        Buf<PyEdge> jparts;

        auto flush_flat = [&]() noexcept -> bool {
            if (flat.len == 0) return true;
            uint32_t c = new_node(PRISM_AST_CONSTANT, ln, eln);
            if (!ok() || !A.set_s1(c, ByteSpan{flat.data, flat.len})) { fail(PRISM_ERR_NOMEM); return false; }
            A.nodes.data[c].flags |= PYF_CONST_STR;
            flat.len = 0;
            return push_edge(jparts, c, PRISM_ROLE_VALUES);
        };

        while (ok()) {
            if (at(TokKind::BYTES)) {
                if (has_fstr || !is_bytes) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                const Token& t = advance();
                eln = t.end_line;
                ByteSpan v = tok_val(t);
                size_t old = flat.len;
                if (!flat.reserve(old + v.len)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                if (v.len) prism::rt::mem_copy(flat.data + old, v.ptr, v.len);
                flat.len = old + v.len;
            } else if (at(TokKind::STRING)) {
                if (is_bytes) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                const Token& t = advance();
                eln = t.end_line;
                ByteSpan v = tok_val(t);
                size_t old = flat.len;
                if (!flat.reserve(old + v.len)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                if (v.len) prism::rt::mem_copy(flat.data + old, v.ptr, v.len);
                flat.len = old + v.len;
            } else if (at(TokKind::FSTRING_START)) {
                if (is_bytes) { fail(PRISM_ERR_UNSUPPORTED); return PRISM_NONE_U32; }
                if (!has_fstr) {
                    has_fstr = true;
                    if (!flush_flat()) return PRISM_NONE_U32;
                }
                parse_fstring_one(jparts, &eln);
                if (!ok()) return PRISM_NONE_U32;
            } else {
                break;
            }
        }
        if (has_fstr) {
            if (!flush_flat()) return PRISM_NONE_U32;
            uint32_t js = new_node(PRISM_AST_JOINED_STR, ln, eln);
            if (!ok() || !A.set_edges(js, jparts)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
            return js;
        }
        uint32_t c = new_node(PRISM_AST_CONSTANT, ln, eln);
        if (!ok() || !A.set_s1(c, ByteSpan{flat.data, flat.len})) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
        if (is_bytes) {
            A.nodes.data[c].flags |= static_cast<uint16_t>(PYF_CONST_BYTES);
        } else {
            A.nodes.data[c].flags |= static_cast<uint16_t>(PYF_CONST_STR);
            if (first_is_u) A.nodes.data[c].flags |= static_cast<uint16_t>(PYF_CONST_U_PREFIX);
        }
        return c;
    }

    uint32_t parse_atom() noexcept {
        if (!enter()) return PRISM_NONE_U32;
        const Token& t = cur();
        uint32_t res = PRISM_NONE_U32;
        switch (t.kind) {
            case TokKind::NAME:
                advance();
                res = new_node(PRISM_AST_NAME, t.line, t.end_line);
                if (ok()) {
                    A.nodes.data[res].ctx = PY_CTX_LOAD;
                    if (!imports_only && !A.set_s1(res, tok_src(t))) fail(PRISM_ERR_NOMEM);
                }
                break;
            case TokKind::NUMBER:
                res = parse_number_const();
                break;
            case TokKind::STRING:
            case TokKind::BYTES:
            case TokKind::FSTRING_START:
                res = parse_concat_strings();
                break;
            case TokKind::KW_NONE:
                advance();
                res = new_node(PRISM_AST_CONSTANT, t.line, t.end_line);
                if (ok()) A.nodes.data[res].flags |= PYF_CONST_NONE;
                break;
            case TokKind::KW_TRUE:
                advance();
                res = new_node(PRISM_AST_CONSTANT, t.line, t.end_line);
                if (ok()) A.nodes.data[res].flags |= PYF_CONST_TRUE;
                break;
            case TokKind::KW_FALSE:
                advance();
                res = new_node(PRISM_AST_CONSTANT, t.line, t.end_line);
                if (ok()) A.nodes.data[res].flags |= PYF_CONST_FALSE;
                break;
            case TokKind::ELLIPSIS:
                advance();
                res = new_node(PRISM_AST_CONSTANT, t.line, t.end_line);
                if (ok()) A.nodes.data[res].flags |= PYF_CONST_ELLIPSIS;
                break;
            case TokKind::LPAR: {
                advance();
                if (accept(TokKind::RPAR)) {
                    res = new_node(PRISM_AST_TUPLE, t.line, prev().end_line);
                    if (ok()) { A.nodes.data[res].ctx = PY_CTX_LOAD; A.nodes.data[res].flags |= PYF_TUPLE_PAREN; }
                } else if (at(TokKind::KW_YIELD)) {
                    res = parse_yield();
                    if (ok()) expect(TokKind::RPAR);
                } else {
                    uint32_t first = parse_star_or_named_expr();
                    if (!ok()) break;
                    if (at(TokKind::KW_FOR) || (at(TokKind::KW_ASYNC) && peek().kind == TokKind::KW_FOR)) {
                        res = parse_comp_tail(PRISM_AST_GENERATOR_EXP, first, t.line, false);
                        if (ok() && expect(TokKind::RPAR)) A.nodes.data[res].end_line = prev().end_line;
                    } else if (at(TokKind::COMMA)) {
                        EdgeFrame ef(edge_stack);
                        if (!push_edge(edge_stack, first, PRISM_ROLE_ELTS)) break;
                        while (accept(TokKind::COMMA)) {
                            if (at(TokKind::RPAR)) break;
                            uint32_t nx = parse_star_or_named_expr();
                            if (!ok() || !push_edge(edge_stack, nx, PRISM_ROLE_ELTS)) break;
                        }
                        if (ok() && expect(TokKind::RPAR)) {
                            res = new_node(PRISM_AST_TUPLE, t.line, prev().end_line);
                            if (ok() && A.set_edges_arr(res, ef.ptr(), ef.count())) {
                                A.nodes.data[res].ctx = PY_CTX_LOAD;
                                A.nodes.data[res].flags |= PYF_TUPLE_PAREN;
                            } else fail(PRISM_ERR_NOMEM);
                        }
                    } else {
                        if (A.nodes.data[first].kind == PRISM_AST_STARRED) { fail(PRISM_ERR_UNSUPPORTED); break; }
                        if (expect(TokKind::RPAR)) res = first;
                    }
                }
                break;
            }
            case TokKind::LSQB: {
                advance();
                if (accept(TokKind::RSQB)) {
                    res = new_node(PRISM_AST_LIST, t.line, prev().end_line);
                    if (ok()) A.nodes.data[res].ctx = PY_CTX_LOAD;
                } else {
                    uint32_t first = parse_star_or_named_expr();
                    if (!ok()) break;
                    if (at(TokKind::KW_FOR) || (at(TokKind::KW_ASYNC) && peek().kind == TokKind::KW_FOR)) {
                        res = parse_comp_tail(PRISM_AST_LIST_COMP, first, t.line, false);
                        if (ok() && expect(TokKind::RSQB)) A.nodes.data[res].end_line = prev().end_line;
                    } else {
                        EdgeFrame ef(edge_stack);
                        if (!push_edge(edge_stack, first, PRISM_ROLE_ELTS)) break;
                        while (accept(TokKind::COMMA)) {
                            if (at(TokKind::RSQB)) break;
                            uint32_t nx = parse_star_or_named_expr();
                            if (!ok() || !push_edge(edge_stack, nx, PRISM_ROLE_ELTS)) break;
                        }
                        if (ok() && expect(TokKind::RSQB)) {
                            res = new_node(PRISM_AST_LIST, t.line, prev().end_line);
                            if (ok() && A.set_edges_arr(res, ef.ptr(), ef.count())) A.nodes.data[res].ctx = PY_CTX_LOAD;
                            else fail(PRISM_ERR_NOMEM);
                        }
                    }
                }
                break;
            }
            case TokKind::LBRACE: {
                advance();
                if (accept(TokKind::RBRACE)) {
                    res = new_node(PRISM_AST_DICT, t.line, prev().end_line);
                    break;
                }
                auto emit_dict_pairs = [&](const PyEdge* pairs, size_t cnt, uint32_t end_ln) noexcept -> uint32_t {
                    uint32_t dnode = new_node(PRISM_AST_DICT, t.line, end_ln);
                    if (!ok()) return PRISM_NONE_U32;
                    if (A.edges.len > 0xFFFFFFFFu || cnt > 0xFFFFFFFFu || A.edges.len + cnt > 0xFFFFFFFFu) {
                        fail(PRISM_ERR_NOMEM);
                        return PRISM_NONE_U32;
                    }
                    uint32_t fc = static_cast<uint32_t>(A.edges.len);
                    if (cnt > 0u) {
                        size_t old = A.edges.len;
                        if (!A.edges.reserve(old + cnt)) { fail(PRISM_ERR_NOMEM); return PRISM_NONE_U32; }
                        size_t npairs = cnt / 2u;
                        for (size_t i = 0; i < npairs; ++i) {
                            A.edges.data[old + i] = pairs[2u * i];
                        }
                        for (size_t i = 0; i < npairs; ++i) {
                            A.edges.data[old + npairs + i] = pairs[2u * i + 1u];
                        }
                        A.edges.len = old + cnt;
                    }
                    A.nodes.data[dnode].first_edge = fc;
                    A.nodes.data[dnode].edge_count = static_cast<uint32_t>(cnt);
                    return dnode;
                };
                if (accept(TokKind::DOUBLESTAR)) {
                    uint32_t v0 = parse_bitor();
                    if (!ok()) break;
                    uint32_t ns = new_node(PRISM_AST_NONE_SLOT, t.line, A.nodes.data[v0].end_line);
                    if (!ok()) break;
                    if (at(TokKind::KW_FOR) || (at(TokKind::KW_ASYNC) && peek().kind == TokKind::KW_FOR)) {
                        fail(PRISM_ERR_UNSUPPORTED); break;
                    }
                    EdgeFrame ef(edge_stack);
                    if (!push_edge(edge_stack, ns, PRISM_ROLE_KEYS) || !push_edge(edge_stack, v0, PRISM_ROLE_VALUES)) break;
                    while (accept(TokKind::COMMA)) {
                        if (at(TokKind::RBRACE)) break;
                        if (accept(TokKind::DOUBLESTAR)) {
                            uint32_t v = parse_bitor();
                            if (!ok()) break;
                            uint32_t ns2 = new_node(PRISM_AST_NONE_SLOT, prev().line, A.nodes.data[v].end_line);
                            if (!ok() || !push_edge(edge_stack, ns2, PRISM_ROLE_KEYS) || !push_edge(edge_stack, v, PRISM_ROLE_VALUES)) break;
                        } else {
                            uint32_t k = parse_expr_no_walrus();
                            if (!ok() || !expect(TokKind::COLON)) break;
                            uint32_t v = parse_expr_no_walrus();
                            if (!ok() || !push_edge(edge_stack, k, PRISM_ROLE_KEYS) || !push_edge(edge_stack, v, PRISM_ROLE_VALUES)) break;
                        }
                    }
                    if (ok() && expect(TokKind::RBRACE)) {
                        res = emit_dict_pairs(ef.ptr(), ef.count(), prev().end_line);
                    }
                    break;
                }
                bool first_had_lpar = at(TokKind::LPAR);
                uint32_t first = parse_star_or_named_expr();
                if (!ok()) break;
                if (accept(TokKind::COLON)) {
                    if (A.nodes.data[first].kind == PRISM_AST_STARRED ||
                        (!first_had_lpar && A.nodes.data[first].kind == PRISM_AST_NAMED_EXPR)) {
                        fail(PRISM_ERR_UNSUPPORTED);
                        break;
                    }
                    uint32_t v0 = parse_expr_no_walrus();
                    if (!ok()) break;
                    if (at(TokKind::KW_FOR) || (at(TokKind::KW_ASYNC) && peek().kind == TokKind::KW_FOR)) {
                        res = parse_comp_tail(PRISM_AST_DICT_COMP, first, t.line, true, v0);
                        if (ok() && expect(TokKind::RBRACE)) A.nodes.data[res].end_line = prev().end_line;
                    } else {
                        EdgeFrame ef(edge_stack);
                        if (!push_edge(edge_stack, first, PRISM_ROLE_KEYS) || !push_edge(edge_stack, v0, PRISM_ROLE_VALUES)) break;
                        while (accept(TokKind::COMMA)) {
                            if (at(TokKind::RBRACE)) break;
                            if (accept(TokKind::DOUBLESTAR)) {
                                uint32_t v = parse_bitor();
                                if (!ok()) break;
                                uint32_t ns2 = new_node(PRISM_AST_NONE_SLOT, prev().line, A.nodes.data[v].end_line);
                                if (!ok() || !push_edge(edge_stack, ns2, PRISM_ROLE_KEYS) || !push_edge(edge_stack, v, PRISM_ROLE_VALUES)) break;
                            } else {
                                uint32_t k = parse_expr_no_walrus();
                                if (!ok() || !expect(TokKind::COLON)) break;
                                uint32_t v = parse_expr_no_walrus();
                                if (!ok() || !push_edge(edge_stack, k, PRISM_ROLE_KEYS) || !push_edge(edge_stack, v, PRISM_ROLE_VALUES)) break;
                            }
                        }
                        if (ok() && expect(TokKind::RBRACE)) {
                            res = emit_dict_pairs(ef.ptr(), ef.count(), prev().end_line);
                        }
                    }
                } else if (at(TokKind::KW_FOR) || (at(TokKind::KW_ASYNC) && peek().kind == TokKind::KW_FOR)) {
                    res = parse_comp_tail(PRISM_AST_SET_COMP, first, t.line, false);
                    if (ok() && expect(TokKind::RBRACE)) A.nodes.data[res].end_line = prev().end_line;
                } else {
                    EdgeFrame ef(edge_stack);
                    if (!push_edge(edge_stack, first, PRISM_ROLE_ELTS)) break;
                    while (accept(TokKind::COMMA)) {
                        if (at(TokKind::RBRACE)) break;
                        uint32_t nx = parse_star_or_named_expr();
                        if (!ok() || !push_edge(edge_stack, nx, PRISM_ROLE_ELTS)) break;
                    }
                    if (ok() && expect(TokKind::RBRACE)) {
                        res = new_node(PRISM_AST_SET, t.line, prev().end_line);
                        if (ok() && !A.set_edges_arr(res, ef.ptr(), ef.count())) fail(PRISM_ERR_NOMEM);
                    }
                }
                break;
            }
            default:
                fail(PRISM_ERR_UNSUPPORTED);
                break;
        }
        leave();
        return res;
    }
};

inline PrismStatus parse_py_source(
    ByteSpan src,
    bool eval_mode,
    bool want_noqa,
    bool want_strip_comments,
    LexResult& lex_out,
    PyAstArena& arena,
    uint32_t* out_root,
    int max_py_minor = 15,
    bool imports_only = false
) noexcept {
    Lexer lexer(src, eval_mode, want_noqa, want_strip_comments, lex_out, max_py_minor >= 12, imports_only);
    PrismStatus st = lexer.lex();
    if (st != PRISM_OK) return st;
    if (lex_out.tokens.len >= 32u) {
        size_t est = lex_out.tokens.len / 2u + 16u;
        if (!arena.nodes.reserve(est) || !arena.edges.reserve(est)) return PRISM_ERR_NOMEM;
    }
    Parser parser(lex_out, src, arena, max_py_minor, imports_only);
    if (!parser.edge_stack.reserve(128u)) return PRISM_ERR_NOMEM;
    uint32_t root = eval_mode ? parser.parse_eval() : parser.parse_module();
    if (parser.err != PRISM_OK) return parser.err;
    if (root == PRISM_NONE_U32) return PRISM_ERR_UNSUPPORTED;
    *out_root = root;
    return PRISM_OK;
}

} // namespace prism::py

#endif // PRISM_NATIVE_KERNELS_PY_PARSER_HPP
