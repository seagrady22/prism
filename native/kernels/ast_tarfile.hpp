// Stage 3: Exact zero-STL port of prism/_defects_tarfile.py.
#ifndef PRISM_NATIVE_KERNELS_AST_TARFILE_HPP
#define PRISM_NATIVE_KERNELS_AST_TARFILE_HPP

#include "ast_tape_helpers.hpp"

namespace prism::ast_def {

using namespace prism::ast_ir;

inline bool is_callable_patch_dunder(ByteSpan s) noexcept {
    static const char* const kD[] = {
        "__code__", "__defaults__", "__kwdefaults__", "__closure__",
        "__globals__", "__dict__", "__class__", "__call__"
    };
    for (size_t i = 0; i < sizeof(kD) / sizeof(kD[0]); ++i) if (span_eq_cstr(s, kD[i])) return true;
    return false;
}

inline bool is_reflect_or_patch_name(ByteSpan s) noexcept {
    static const char* const kD[] = {
        "import_module", "__import__", "get", "pop", "setdefault",
        "patch", "object", "setattr", "delattr", "getattr"
    };
    for (size_t i = 0; i < sizeof(kD) / sizeof(kD[0]); ++i) if (span_eq_cstr(s, kD[i])) return true;
    return false;
}

inline bool is_pep706_builtin(ByteSpan s) noexcept {
    return span_eq_cstr(s, "getattr") || span_eq_cstr(s, "hasattr") ||
           span_eq_cstr(s, "setattr") || span_eq_cstr(s, "delattr");
}

inline bool is_safe_tar_data_attr(ByteSpan s) noexcept {
    return span_eq_cstr(s, "extraction_filter") || span_eq_cstr(s, "members") ||
           span_eq_cstr(s, "name") || span_eq_cstr(s, "mode");
}

inline bool is_safe_tar_call_attr(ByteSpan s) noexcept {
    static const char* const kD[] = {
        "extractall", "extract", "getmembers", "getnames",
        "getmember", "close", "next", "extractfile"
    };
    for (size_t i = 0; i < sizeof(kD) / sizeof(kD[0]); ++i) if (span_eq_cstr(s, kD[i])) return true;
    return false;
}

inline bool is_tar_open_expr(
    const TapeView& tv,
    uint32_t expr,
    const StrSet& mod_aliases,
    const StrSet& fn_aliases,
    uint32_t depth = 0
) noexcept {
    if (expr == PRISM_NONE_U32 || depth > 128u) return false;
    uint8_t k = tv.kind(expr);
    if (k == PRISM_AST_IF_EXP) {
        return is_tar_open_expr(tv, tv.first_role(expr, PRISM_ROLE_BODY), mod_aliases, fn_aliases, depth + 1u) &&
               is_tar_open_expr(tv, tv.first_role(expr, PRISM_ROLE_ORELSE), mod_aliases, fn_aliases, depth + 1u);
    }
    if (k != PRISM_AST_CALL) return false;
    uint32_t fn = tv.first_role(expr, PRISM_ROLE_FUNC);
    if (fn == PRISM_NONE_U32) return false;
    if (tv.kind(fn) == PRISM_AST_ATTRIBUTE) {
        uint32_t v = tv.first_role(fn, PRISM_ROLE_VALUE);
        ByteSpan attr = tv.name(fn);
        return v != PRISM_NONE_U32 && tv.kind(v) == PRISM_AST_NAME &&
               mod_aliases.contains(tv.name(v)) &&
               (span_eq_cstr(attr, "open") || span_eq_cstr(attr, "TarFile"));
    }
    if (tv.kind(fn) == PRISM_AST_NAME) return fn_aliases.contains(tv.name(fn));
    return false;
}

inline bool collect_tar_scope_stmts(
    const TapeView& tv,
    const Buf<uint32_t>& stmts,
    Buf<uint32_t>& out,
    uint32_t depth = 0
) noexcept {
    if (depth > 256u) return false;
    Buf<uint32_t> tmp;
    for (size_t i = 0; i < stmts.len; ++i) {
        uint32_t st = stmts.data[i];
        if (!out.push(st)) return false;
        uint8_t k = tv.kind(st);
        if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
            continue;
        }
        if (k == PRISM_AST_IF || k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_WHILE) {
            if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) || !collect_tar_scope_stmts(tv, tmp, out, depth + 1u)) return false;
            if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp) || !collect_tar_scope_stmts(tv, tmp, out, depth + 1u)) return false;
        } else if (tv.is_try_node(st)) {
            if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) || !collect_tar_scope_stmts(tv, tmp, out, depth + 1u)) return false;
            Buf<uint32_t> hs;
            if (!tv.role_children(st, PRISM_ROLE_HANDLERS, hs)) return false;
            for (size_t hi = 0; hi < hs.len; ++hi) {
                if (!tv.role_children(hs.data[hi], PRISM_ROLE_BODY, tmp) || !collect_tar_scope_stmts(tv, tmp, out, depth + 1u)) return false;
            }
            if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp) || !collect_tar_scope_stmts(tv, tmp, out, depth + 1u)) return false;
            if (!tv.role_children(st, PRISM_ROLE_FINALBODY, tmp) || !collect_tar_scope_stmts(tv, tmp, out, depth + 1u)) return false;
        } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
            if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) || !collect_tar_scope_stmts(tv, tmp, out, depth + 1u)) return false;
        } else if (k == PRISM_AST_MATCH) {
            Buf<uint32_t> cs;
            if (!tv.role_children(st, PRISM_ROLE_CASES, cs)) return false;
            for (size_t ci = 0; ci < cs.len; ++ci) {
                if (!tv.role_children(cs.data[ci], PRISM_ROLE_BODY, tmp) || !collect_tar_scope_stmts(tv, tmp, out, depth + 1u)) return false;
            }
        }
    }
    return true;
}

inline bool collect_expr_nodes_in_scope(const TapeView& tv, const Buf<uint32_t>& stmts, Buf<uint32_t>& out) noexcept {
    out.clear();
    Buf<uint32_t> stk;
    Buf<uint8_t> seen;
    if (!seen.resize_zero(tv.t->node_count)) return false;
    for (size_t i = 0; i < stmts.len; ++i) if (!stk.push(stmts.data[i])) return false;
    while (stk.len > 0) {
        uint32_t cur = stk.data[--stk.len];
        if (cur >= tv.t->node_count || seen.data[cur]) continue;
        seen.data[cur] = 1u;
        uint8_t k = tv.kind(cur);
        if (k == PRISM_AST_IDENT_STR || k == PRISM_AST_NONE_SLOT || k == PRISM_AST_CMP_OP) continue;
        if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) continue;
        if (!out.push(cur)) return false;
        tv.each_child(cur, [&](uint32_t ch, uint8_t) noexcept { stk.push(ch); });
    }
    return true;
}

inline bool collect_invalidated_vars(const TapeView& tv, const Buf<uint32_t>& sub_stmts, StrSet& inv) noexcept {
    Buf<uint32_t> exprs;
    if (!collect_expr_nodes_in_scope(tv, sub_stmts, exprs)) return false;
    for (size_t i = 0; i < exprs.len; ++i) {
        uint32_t sn = exprs.data[i];
        uint8_t k = tv.kind(sn);
        if (k == PRISM_AST_NAME && (tv.has_ctx_store(sn) || tv.has_ctx_del(sn))) {
            if (!inv.insert(tv.name(sn))) return false;
        } else if (k == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(sn), "extraction_filter") &&
                   (tv.has_ctx_store(sn) || tv.has_ctx_del(sn))) {
            uint32_t recv = tv.first_role(sn, PRISM_ROLE_VALUE);
            if (recv != PRISM_NONE_U32 && tv.kind(recv) == PRISM_AST_NAME) {
                if (!inv.insert(tv.name(recv))) return false;
            }
        }
    }
    return true;
}

inline bool invalidate_attr_store_targets(const TapeView& tv, uint32_t tgt, StrSet& cur) noexcept {
    if (tgt == PRISM_NONE_U32) return true;
    Buf<uint32_t> ns; Buf<uint8_t> vis;
    if (!tv.walk_bfs_safe(tgt, ns, vis)) return false;
    for (size_t i = 0; i < ns.len; ++i) {
        uint32_t inn = ns.data[i];
        uint8_t k = tv.kind(inn);
        if (k == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(inn), "extraction_filter")) {
            uint32_t v = tv.first_role(inn, PRISM_ROLE_VALUE);
            if (v != PRISM_NONE_U32 && tv.kind(v) == PRISM_AST_NAME) cur.erase(tv.name(v));
        } else if (k == PRISM_AST_NAME && (tv.has_ctx_store(inn) || tv.has_ctx_del(inn))) {
            cur.erase(tv.name(inn));
        }
    }
    return true;
}

inline bool detect_tarfile_filter_mutation(const TapeView& tv, const Buf<uint32_t>& all_nodes) noexcept {
    StrSet all_tar_mods;
    all_tar_mods.insert_cstr("tarfile");
    for (size_t i = 0; i < all_nodes.len; ++i) {
        uint32_t n = all_nodes.data[i];
        if (tv.kind(n) == PRISM_AST_IMPORT) {
            tv.each_role(n, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                if (span_eq_cstr(tv.name(al), "tarfile")) {
                    ByteSpan b = tv.aux(al).len > 0 ? tv.aux(al) : prism::ds::cspan("tarfile");
                    all_tar_mods.insert(b);
                }
            });
        }
    }
    U32Set allowed_loads;
    bool mutated = false;
    for (size_t i = 0; i < all_nodes.len; ++i) {
        uint32_t n = all_nodes.data[i];
        uint8_t k = tv.kind(n);
        if (k == PRISM_AST_IMPORT_FROM && tv.extra(n) == 0 && span_eq_cstr(tv.name(n), "tarfile")) {
            tv.each_role(n, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                if (tv.name(al).starts_with("__", 2)) mutated = true;
            });
        } else if (k == PRISM_AST_ATTRIBUTE) {
            ByteSpan attr = tv.name(n);
            bool store_del = tv.has_ctx_store(n) || tv.has_ctx_del(n);
            uint32_t val = tv.first_role(n, PRISM_ROLE_VALUE);
            if (span_eq_cstr(attr, "__globals__") || (is_callable_patch_dunder(attr) && store_del)) {
                mutated = true;
            } else if ((span_eq_cstr(attr, "data_filter") || span_eq_cstr(attr, "tar_filter") ||
                        span_eq_cstr(attr, "tarinfo")) && store_del) {
                mutated = true;
            } else if (val != PRISM_NONE_U32 && tv.kind(val) == PRISM_AST_NAME && all_tar_mods.contains(tv.name(val))) {
                if (tv.has_ctx_load(n) && !span_eq_cstr(attr, "__dict__") &&
                    !span_eq_cstr(attr, "__setattr__") && !span_eq_cstr(attr, "__delattr__")) {
                    allowed_loads.insert(val);
                } else {
                    mutated = true;
                }
            }
        } else if (k == PRISM_AST_SUBSCRIPT) {
            uint32_t sl = tv.first_role(n, PRISM_ROLE_SLICE);
            ByteSpan sv{};
            if (sl != PRISM_NONE_U32 && tv.is_const_str(sl, &sv)) {
                if (span_eq_cstr(sv, "tarfile") ||
                    ((tv.has_ctx_store(n) || tv.has_ctx_del(n)) &&
                     (span_eq_cstr(sv, "data_filter") || span_eq_cstr(sv, "tar_filter")))) {
                    mutated = true;
                }
            }
        } else if (k == PRISM_AST_CALL) {
            uint32_t fn = tv.first_role(n, PRISM_ROLE_FUNC);
            ByteSpan cf_name{};
            if (fn != PRISM_NONE_U32 && (tv.kind(fn) == PRISM_AST_NAME || tv.kind(fn) == PRISM_AST_ATTRIBUTE)) {
                cf_name = tv.name(fn);
            }
            if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_NAME &&
                (span_eq_cstr(cf_name, "getattr") || span_eq_cstr(cf_name, "hasattr")) &&
                tv.count_role(n, PRISM_ROLE_KEYWORDS) == 0u) {
                Buf<uint32_t> args;
                tv.role_children(n, PRISM_ROLE_ARGS, args);
                if (args.len >= 2u && tv.kind(args.data[0]) == PRISM_AST_NAME && all_tar_mods.contains(tv.name(args.data[0]))) {
                    ByteSpan s1{};
                    if (tv.is_const_str(args.data[1], &s1) && !s1.starts_with("__", 2)) {
                        allowed_loads.insert(args.data[0]);
                    }
                }
            }
            if (cf_name.len > 0 && is_reflect_or_patch_name(cf_name)) {
                auto check_arg = [&](uint32_t a) noexcept {
                    ByteSpan sv{};
                    if (a != PRISM_NONE_U32 && tv.is_const_str(a, &sv)) {
                        if (sv.contains("tarfile.", 8) ||
                            span_eq_cstr(sv, "tarfile") || span_eq_cstr(sv, "__globals__") ||
                            span_eq_cstr(sv, "__dict__") || span_eq_cstr(sv, "__code__") ||
                            span_eq_cstr(sv, "__defaults__") || span_eq_cstr(sv, "__kwdefaults__") ||
                            ((span_eq_cstr(cf_name, "setattr") || span_eq_cstr(cf_name, "delattr")) &&
                             (span_eq_cstr(sv, "data_filter") || span_eq_cstr(sv, "tar_filter")))) {
                            mutated = true;
                        }
                    }
                };
                tv.each_role(n, PRISM_ROLE_ARGS, check_arg);
                tv.each_role(n, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept {
                    check_arg(tv.first_role(kw, PRISM_ROLE_VALUE));
                });
            }
        }
    }
    if (!mutated) {
        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t n = all_nodes.data[i];
            if (tv.kind(n) == PRISM_AST_NAME && tv.has_ctx_load(n) &&
                all_tar_mods.contains(tv.name(n)) && !allowed_loads.contains(n)) {
                return true;
            }
        }
    }
    return mutated;
}

struct TarCandList {
    Buf<uint32_t> rhs_nodes;
};

struct TarfileScopeAnalyzer {
    const TapeView& tv;
    U32Set exact_extract_ids;
    U32Set exact_extractall_ids;
    U32Set pep706_filtered_ids;
    bool filter_attrs_mutated = false;
    StrSet tar_global_mutated;

    bool init(const Buf<uint32_t>& all_nodes) noexcept {
        filter_attrs_mutated = detect_tarfile_filter_mutation(tv, all_nodes);
        for (size_t i = 0; i < all_nodes.len; ++i) {
            uint32_t n = all_nodes.data[i];
            if (tv.kind(n) == PRISM_AST_GLOBAL) {
                bool ok = true;
                tv.each_role(n, PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept {
                    if (ok) ok = tar_global_mutated.insert(tv.name(idn));
                });
                if (!ok) return false;
            }
        }
        return true;
    }

    bool is_safe_pep706_rhs(
        uint32_t rhs,
        const StrSet& eff_mod,
        const StrSet& eff_filters,
        const StrSet& eff_sh_builtins
    ) const noexcept {
        if (rhs == PRISM_NONE_U32 || filter_attrs_mutated) return false;
        uint8_t k = tv.kind(rhs);
        if (k == PRISM_AST_ATTRIBUTE) {
            uint32_t v = tv.first_role(rhs, PRISM_ROLE_VALUE);
            ByteSpan attr = tv.name(rhs);
            return v != PRISM_NONE_U32 && tv.kind(v) == PRISM_AST_NAME &&
                   eff_mod.contains(tv.name(v)) &&
                   (span_eq_cstr(attr, "data_filter") || span_eq_cstr(attr, "tar_filter"));
        }
        if (k == PRISM_AST_NAME) return eff_filters.contains(tv.name(rhs));
        if (!eff_sh_builtins.contains_cstr("getattr") && k == PRISM_AST_CALL &&
            tv.is_name_eq(tv.first_role(rhs, PRISM_ROLE_FUNC), "getattr") &&
            tv.count_role(rhs, PRISM_ROLE_KEYWORDS) == 0u) {
            Buf<uint32_t> args;
            tv.role_children(rhs, PRISM_ROLE_ARGS, args);
            if ((args.len == 2u || args.len == 3u) && tv.kind(args.data[0]) == PRISM_AST_NAME &&
                eff_mod.contains(tv.name(args.data[0]))) {
                ByteSpan s1{};
                if (tv.is_const_str(args.data[1], &s1) &&
                    (span_eq_cstr(s1, "data_filter") || span_eq_cstr(s1, "tar_filter"))) {
                    if (args.len == 2u) return true;
                    Buf<uint32_t> ns; Buf<uint8_t> vis;
                    if (!tv.walk_bfs_safe(args.data[2], ns, vis)) return false;
                    for (size_t i = 0; i < ns.len; ++i) {
                        if (tv.kind(ns.data[i]) == PRISM_AST_NAMED_EXPR) return false;
                    }
                    return true;
                }
            }
        }
        return false;
    }

    bool is_pep706_hasattr_test(uint32_t test, const StrSet& eff_mod, const StrSet& eff_sh_builtins) const noexcept {
        if (filter_attrs_mutated || eff_sh_builtins.contains_cstr("hasattr") ||
            test == PRISM_NONE_U32 || tv.kind(test) != PRISM_AST_CALL ||
            !tv.is_name_eq(tv.first_role(test, PRISM_ROLE_FUNC), "hasattr") ||
            tv.count_role(test, PRISM_ROLE_KEYWORDS) != 0u) {
            return false;
        }
        Buf<uint32_t> args;
        tv.role_children(test, PRISM_ROLE_ARGS, args);
        if (args.len != 2u || tv.kind(args.data[0]) != PRISM_AST_NAME || !eff_mod.contains(tv.name(args.data[0]))) {
            return false;
        }
        ByteSpan s1{};
        return tv.is_const_str(args.data[1], &s1) &&
               (span_eq_cstr(s1, "data_filter") || span_eq_cstr(s1, "tar_filter"));
    }

    bool branch_safe_extract_receivers(
        const Buf<uint32_t>& branch_stmts,
        const StrSet& eff_mod,
        const StrSet& eff_filters,
        const StrSet& eff_sh_builtins,
        StrSet& recvs
    ) const noexcept {
        Buf<uint32_t> exprs;
        if (!collect_expr_nodes_in_scope(tv, branch_stmts, exprs)) return false;
        for (size_t i = 0; i < exprs.len; ++i) {
            uint32_t en = exprs.data[i];
            if (tv.kind(en) == PRISM_AST_CALL) {
                uint32_t fn = tv.first_role(en, PRISM_ROLE_FUNC);
                if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE &&
                    (span_eq_cstr(tv.name(fn), "extractall") || span_eq_cstr(tv.name(fn), "extract"))) {
                    uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
                    if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME) {
                        uint32_t fv = PRISM_NONE_U32;
                        if (tv.has_kw_name(en, "filter", &fv) && fv != PRISM_NONE_U32) {
                            ByteSpan fs{};
                            bool is_safe_str = tv.is_const_str(fv, &fs) &&
                                               (span_eq_cstr(fs, "data") || span_eq_cstr(fs, "tar"));
                            if (is_safe_str || is_safe_pep706_rhs(fv, eff_mod, eff_filters, eff_sh_builtins)) {
                                if (!recvs.insert(tv.name(rv))) return false;
                            }
                        }
                    }
                }
            }
        }
        return true;
    }

    bool mark_fallback_extract_calls(const Buf<uint32_t>& branch_stmts, const StrSet& safe_recvs) noexcept {
        if (safe_recvs.empty()) return true;
        Buf<uint32_t> exprs;
        if (!collect_expr_nodes_in_scope(tv, branch_stmts, exprs)) return false;
        for (size_t i = 0; i < exprs.len; ++i) {
            uint32_t en = exprs.data[i];
            if (tv.kind(en) == PRISM_AST_CALL) {
                uint32_t fn = tv.first_role(en, PRISM_ROLE_FUNC);
                if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE &&
                    (span_eq_cstr(tv.name(fn), "extractall") || span_eq_cstr(tv.name(fn), "extract"))) {
                    uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
                    if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME &&
                        safe_recvs.contains(tv.name(rv)) && !tv.has_kw_name(en, "filter")) {
                        if (!pep706_filtered_ids.insert(en)) return false;
                    }
                }
            }
        }
        return true;
    }

    bool eval_pep706_expr(uint32_t node, StrSet& cur, const StrSet& comp_shadowed, StrSet* flags, uint32_t depth = 0) noexcept {
        if (node == PRISM_NONE_U32 || depth > 256u) return depth <= 256u;
        uint8_t k = tv.kind(node);
        if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
            return true;
        }
        if (k == PRISM_AST_LAMBDA) {
            uint32_t args = tv.func_args_node(node);
            if (args != PRISM_NONE_U32) {
                bool ok = true;
                tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept {
                    if (ok) ok = eval_pep706_expr(d, cur, comp_shadowed, flags, depth + 1u);
                });
                tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                    if (ok && tv.kind(d) != PRISM_AST_NONE_SLOT) ok = eval_pep706_expr(d, cur, comp_shadowed, flags, depth + 1u);
                });
                return ok;
            }
            return true;
        }
        if (k == PRISM_AST_GENERATOR_EXP) {
            uint32_t g0 = tv.first_role(node, PRISM_ROLE_GENERATORS);
            if (g0 != PRISM_NONE_U32) {
                if (!eval_pep706_expr(tv.first_role(g0, PRISM_ROLE_ITER), cur, comp_shadowed, flags, depth + 1u)) return false;
            }
            Buf<uint32_t> ns; Buf<uint8_t> vis;
            if (!tv.walk_bfs_safe(node, ns, vis)) return false;
            for (size_t i = 0; i < ns.len; ++i) {
                uint32_t sn = ns.data[i];
                uint8_t sk = tv.kind(sn);
                if (sk == PRISM_AST_NAMED_EXPR) {
                    uint32_t tg = tv.first_role(sn, PRISM_ROLE_TARGET);
                    if (tg != PRISM_NONE_U32 && tv.kind(tg) == PRISM_AST_NAME) {
                        cur.erase(tv.name(tg));
                        if (flags) flags->erase(tv.name(tg));
                    }
                } else if (sk == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(sn), "extraction_filter") &&
                           (tv.has_ctx_store(sn) || tv.has_ctx_del(sn))) {
                    uint32_t rv = tv.first_role(sn, PRISM_ROLE_VALUE);
                    if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME) cur.erase(tv.name(rv));
                }
            }
            return true;
        }
        if (k == PRISM_AST_LIST_COMP || k == PRISM_AST_SET_COMP || k == PRISM_AST_DICT_COMP) {
            StrSet csh;
            if (!csh.copy_from(comp_shadowed)) return false;
            Buf<uint32_t> gens;
            if (!tv.role_children(node, PRISM_ROLE_GENERATORS, gens)) return false;
            for (size_t gi = 0; gi < gens.len; ++gi) {
                uint32_t g = gens.data[gi];
                if (!eval_pep706_expr(tv.first_role(g, PRISM_ROLE_ITER), cur, csh, flags, depth + 1u)) return false;
                uint32_t tg = tv.first_role(g, PRISM_ROLE_TARGET);
                if (!invalidate_attr_store_targets(tv, tg, cur)) return false;
                if (tg != PRISM_NONE_U32 && !tv.collect_store_or_del_names(tg, true, false, csh)) return false;
                bool ok = true;
                tv.each_role(g, PRISM_ROLE_IFS, [&](uint32_t ife) noexcept {
                    if (ok) ok = eval_pep706_expr(ife, cur, csh, flags, depth + 1u);
                });
                if (!ok) return false;
            }
            if (k == PRISM_AST_DICT_COMP) {
                return eval_pep706_expr(tv.first_role(node, PRISM_ROLE_KEY), cur, csh, flags, depth + 1u) &&
                       eval_pep706_expr(tv.first_role(node, PRISM_ROLE_VALUE), cur, csh, flags, depth + 1u);
            }
            return eval_pep706_expr(tv.first_role(node, PRISM_ROLE_ELT), cur, csh, flags, depth + 1u);
        }
        if (k == PRISM_AST_NAMED_EXPR) {
            if (!eval_pep706_expr(tv.first_role(node, PRISM_ROLE_VALUE), cur, comp_shadowed, flags, depth + 1u)) return false;
            uint32_t tg = tv.first_role(node, PRISM_ROLE_TARGET);
            if (tg != PRISM_NONE_U32 && tv.kind(tg) == PRISM_AST_NAME) {
                cur.erase(tv.name(tg));
                if (flags) flags->erase(tv.name(tg));
            }
            return true;
        }
        if (k == PRISM_AST_CALL) {
            uint32_t fn = tv.first_role(node, PRISM_ROLE_FUNC);
            if (!eval_pep706_expr(fn, cur, comp_shadowed, flags, depth + 1u)) return false;
            bool ok = true;
            tv.each_role(node, PRISM_ROLE_ARGS, [&](uint32_t a) noexcept {
                if (ok) ok = eval_pep706_expr(a, cur, comp_shadowed, flags, depth + 1u);
            });
            tv.each_role(node, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept {
                if (ok) ok = eval_pep706_expr(tv.first_role(kw, PRISM_ROLE_VALUE), cur, comp_shadowed, flags, depth + 1u);
            });
            if (!ok) return false;
            if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE &&
                (span_eq_cstr(tv.name(fn), "extractall") || span_eq_cstr(tv.name(fn), "extract"))) {
                uint32_t rv = tv.first_role(fn, PRISM_ROLE_VALUE);
                if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME &&
                    cur.contains(tv.name(rv)) && !comp_shadowed.contains(tv.name(rv))) {
                    if (!pep706_filtered_ids.insert(node)) return false;
                }
            }
            return true;
        }
        bool ok = true;
        tv.each_child(node, [&](uint32_t ch, uint8_t) noexcept {
            if (!ok) return;
            uint8_t ck = tv.kind(ch);
            if (ck == PRISM_AST_IDENT_STR || ck == PRISM_AST_NONE_SLOT || ck == PRISM_AST_CMP_OP) return;
            ok = eval_pep706_expr(ch, cur, comp_shadowed, flags, depth + 1u);
        });
        return ok;
    }

    bool walk_pep706_stmts(
        const Buf<uint32_t>& stmt_list,
        const StrSet& in_cur,
        const StrSet& in_flags,
        const StrSet& local_all_bound,
        const StrSet& untrackable_flags,
        const StrSet& untrackable_pep706,
        const StrSet& eff_mod,
        const StrSet& eff_filters,
        const StrSet& eff_sh_builtins,
        StrSet& out_cur,
        uint32_t depth = 0
    ) noexcept {
        if (depth > 256u) return false;
        StrSet cur, flags, empty_sh;
        if (!cur.copy_from(in_cur) || !flags.copy_from(in_flags)) return false;
        cur.sub_all(untrackable_pep706);
        flags.sub_all(untrackable_flags);

        Buf<uint32_t> tmp, tmp2;
        for (size_t i = 0; i < stmt_list.len; ++i) {
            uint32_t st = stmt_list.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
                tv.each_role(st, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { eval_pep706_expr(d, cur, empty_sh, &flags); });
                uint32_t args = tv.func_args_node(st);
                if (args != PRISM_NONE_U32) {
                    tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { eval_pep706_expr(d, cur, empty_sh, &flags); });
                    tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                        if (tv.kind(d) != PRISM_AST_NONE_SLOT) eval_pep706_expr(d, cur, empty_sh, &flags);
                    });
                }
                cur.erase(tv.name(st));
                flags.erase(tv.name(st));
                continue;
            }
            if (k == PRISM_AST_CLASS_DEF) {
                tv.each_role(st, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { eval_pep706_expr(d, cur, empty_sh, &flags); });
                tv.each_role(st, PRISM_ROLE_BASES, [&](uint32_t b) noexcept { eval_pep706_expr(b, cur, empty_sh, &flags); });
                tv.each_role(st, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept { eval_pep706_expr(tv.first_role(kw, PRISM_ROLE_VALUE), cur, empty_sh, &flags); });
                cur.erase(tv.name(st));
                flags.erase(tv.name(st));
                continue;
            }
            if (k == PRISM_AST_ASSIGN) {
                uint32_t val = tv.first_role(st, PRISM_ROLE_VALUE);
                if (!eval_pep706_expr(val, cur, empty_sh, &flags)) return false;
                bool safe_rhs = is_safe_pep706_rhs(val, eff_mod, eff_filters, eff_sh_builtins);
                bool is_h_rhs = is_pep706_hasattr_test(val, eff_mod, eff_sh_builtins);
                tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t tgt) noexcept {
                    if (tv.kind(tgt) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(tgt), "extraction_filter")) {
                        uint32_t rv = tv.first_role(tgt, PRISM_ROLE_VALUE);
                        if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME) {
                            ByteSpan rn = tv.name(rv);
                            if (safe_rhs && local_all_bound.contains(rn) && !untrackable_pep706.contains(rn)) cur.insert(rn);
                            else cur.erase(rn);
                            return;
                        }
                    } else if (tv.kind(tgt) == PRISM_AST_NAME && is_h_rhs &&
                               local_all_bound.contains(tv.name(tgt)) && !untrackable_flags.contains(tv.name(tgt))) {
                        cur.erase(tv.name(tgt));
                        flags.insert(tv.name(tgt));
                        return;
                    }
                    invalidate_attr_store_targets(tv, tgt, cur);
                    StrSet sn;
                    tv.collect_store_or_del_names(tgt, true, false, sn);
                    flags.sub_all(sn);
                });
                continue;
            }
            if (k == PRISM_AST_ANN_ASSIGN) {
                uint32_t val = tv.first_role(st, PRISM_ROLE_VALUE);
                uint32_t tgt = tv.first_role(st, PRISM_ROLE_TARGET);
                if (val != PRISM_NONE_U32 && !eval_pep706_expr(val, cur, empty_sh, &flags)) return false;
                if (tgt != PRISM_NONE_U32 && tv.kind(tgt) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(tgt), "extraction_filter")) {
                    uint32_t rv = tv.first_role(tgt, PRISM_ROLE_VALUE);
                    if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME) {
                        ByteSpan rn = tv.name(rv);
                        if (val != PRISM_NONE_U32 && is_safe_pep706_rhs(val, eff_mod, eff_filters, eff_sh_builtins) &&
                            local_all_bound.contains(rn) && !untrackable_pep706.contains(rn)) {
                            cur.insert(rn);
                        } else {
                            cur.erase(rn);
                        }
                        continue;
                    }
                } else if (tgt != PRISM_NONE_U32 && tv.kind(tgt) == PRISM_AST_NAME && val != PRISM_NONE_U32 &&
                           is_pep706_hasattr_test(val, eff_mod, eff_sh_builtins) &&
                           local_all_bound.contains(tv.name(tgt)) && !untrackable_flags.contains(tv.name(tgt))) {
                    cur.erase(tv.name(tgt));
                    flags.insert(tv.name(tgt));
                    continue;
                }
                invalidate_attr_store_targets(tv, tgt, cur);
                StrSet sn;
                tv.collect_store_or_del_names(tgt, true, false, sn);
                flags.sub_all(sn);
                continue;
            }
            if (k == PRISM_AST_AUG_ASSIGN) {
                uint32_t tgt = tv.first_role(st, PRISM_ROLE_TARGET);
                if (!eval_pep706_expr(tv.first_role(st, PRISM_ROLE_VALUE), cur, empty_sh, &flags)) return false;
                invalidate_attr_store_targets(tv, tgt, cur);
                StrSet sn;
                tv.collect_store_or_del_names(tgt, true, false, sn);
                flags.sub_all(sn);
                continue;
            }
            if (k == PRISM_AST_DELETE) {
                tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t dt) noexcept {
                    invalidate_attr_store_targets(tv, dt, cur);
                    StrSet sn;
                    tv.collect_store_or_del_names(dt, true, false, sn);
                    flags.sub_all(sn);
                });
                continue;
            }
            if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                tv.each_role(st, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                    eval_pep706_expr(tv.first_role(wi, PRISM_ROLE_CONTEXT_EXPR), cur, empty_sh, &flags);
                    uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                    if (ov != PRISM_NONE_U32) {
                        invalidate_attr_store_targets(tv, ov, cur);
                        StrSet sn;
                        tv.collect_store_or_del_names(ov, true, false, sn);
                        flags.sub_all(sn);
                    }
                });
                tv.role_children(st, PRISM_ROLE_BODY, tmp);
                StrSet body_inv, body_out, next_cur;
                if (!collect_invalidated_vars(tv, tmp, body_inv)) return false;
                if (!walk_pep706_stmts(tmp, cur, flags, local_all_bound, untrackable_flags, untrackable_pep706,
                                       eff_mod, eff_filters, eff_sh_builtins, body_out, depth + 1u)) return false;
                cur.for_each([&](ByteSpan s) noexcept {
                    if (body_out.contains(s) && !body_inv.contains(s)) next_cur.insert(s);
                });
                cur = static_cast<StrSet&&>(next_cur);
                flags.sub_all(body_inv);
                continue;
            }
            if (k == PRISM_AST_IF) {
                uint32_t test = tv.first_role(st, PRISM_ROLE_TEST);
                if (!eval_pep706_expr(test, cur, empty_sh, &flags)) return false;
                tv.role_children(st, PRISM_ROLE_BODY, tmp);
                tv.role_children(st, PRISM_ROLE_ORELSE, tmp2);
                StrSet b_out, e_out;
                if (!walk_pep706_stmts(tmp, cur, flags, local_all_bound, untrackable_flags, untrackable_pep706,
                                       eff_mod, eff_filters, eff_sh_builtins, b_out, depth + 1u)) return false;
                if (!walk_pep706_stmts(tmp2, cur, flags, local_all_bound, untrackable_flags, untrackable_pep706,
                                       eff_mod, eff_filters, eff_sh_builtins, e_out, depth + 1u)) return false;
                bool test_is_h = is_pep706_hasattr_test(test, eff_mod, eff_sh_builtins) ||
                                 (test != PRISM_NONE_U32 && tv.kind(test) == PRISM_AST_NAME && flags.contains(tv.name(test)));
                bool neg_is_h = false;
                if (test != PRISM_NONE_U32 && tv.kind(test) == PRISM_AST_UNARY_OP && tv.extra(test) == PRISM_UNARYOP_NOT) {
                    uint32_t op = tv.first_role(test, PRISM_ROLE_OPERAND);
                    neg_is_h = is_pep706_hasattr_test(op, eff_mod, eff_sh_builtins) ||
                               (op != PRISM_NONE_U32 && tv.kind(op) == PRISM_AST_NAME && flags.contains(tv.name(op)));
                }
                if (test_is_h && tmp2.len > 0) {
                    StrSet sr;
                    if (!branch_safe_extract_receivers(tmp, eff_mod, eff_filters, eff_sh_builtins, sr) ||
                        !mark_fallback_extract_calls(tmp2, sr)) return false;
                } else if (neg_is_h && tmp2.len > 0) {
                    StrSet sr;
                    if (!branch_safe_extract_receivers(tmp2, eff_mod, eff_filters, eff_sh_builtins, sr) ||
                        !mark_fallback_extract_calls(tmp, sr)) return false;
                }
                bool refine = false;
                if (test_is_h && tmp2.len == 0 && tmp.len == 1u && tv.kind(tmp.data[0]) == PRISM_AST_ASSIGN) {
                    uint32_t asn = tmp.data[0];
                    bool all_ef = true;
                    uint32_t tcnt = 0;
                    tv.each_role(asn, PRISM_ROLE_TARGETS, [&](uint32_t tg) noexcept {
                        ++tcnt;
                        if (!(tv.kind(tg) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(tg), "extraction_filter") &&
                              tv.kind(tv.first_role(tg, PRISM_ROLE_VALUE)) == PRISM_AST_NAME)) {
                            all_ef = false;
                        }
                    });
                    if (all_ef && tcnt > 0 && is_safe_pep706_rhs(tv.first_role(asn, PRISM_ROLE_VALUE), eff_mod, eff_filters, eff_sh_builtins)) {
                        refine = true;
                    }
                }
                if (refine) {
                    cur = static_cast<StrSet&&>(b_out);
                } else {
                    StrSet inter;
                    b_out.for_each([&](ByteSpan s) noexcept { if (e_out.contains(s)) inter.insert(s); });
                    cur = static_cast<StrSet&&>(inter);
                }
                StrSet inv;
                for (size_t j = 0; j < tmp2.len; ++j) tmp.push(tmp2.data[j]);
                if (!collect_invalidated_vars(tv, tmp, inv)) return false;
                flags.sub_all(inv);
                continue;
            }
            if (k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR) {
                if (!eval_pep706_expr(tv.first_role(st, PRISM_ROLE_ITER), cur, empty_sh, &flags)) return false;
                tv.role_children(st, PRISM_ROLE_BODY, tmp);
                tv.role_children(st, PRISM_ROLE_ORELSE, tmp2);
                StrSet loop_inv;
                if (!collect_invalidated_vars(tv, tmp, loop_inv)) return false;
                uint32_t tgt = tv.first_role(st, PRISM_ROLE_TARGET);
                if (tgt != PRISM_NONE_U32) {
                    tv.collect_store_or_del_names(tgt, true, false, loop_inv);
                    Buf<uint32_t> ns; Buf<uint8_t> vis;
                    if (!tv.walk_bfs_safe(tgt, ns, vis)) return false;
                    for (size_t j = 0; j < ns.len; ++j) {
                        uint32_t inn = ns.data[j];
                        if (tv.kind(inn) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(inn), "extraction_filter")) {
                            uint32_t v = tv.first_role(inn, PRISM_ROLE_VALUE);
                            if (v != PRISM_NONE_U32 && tv.kind(v) == PRISM_AST_NAME) loop_inv.insert(tv.name(v));
                        }
                    }
                }
                StrSet loop_in, loop_flags, dummy, e_out;
                if (!loop_in.copy_from(cur) || !loop_flags.copy_from(flags)) return false;
                loop_in.sub_all(loop_inv);
                loop_flags.sub_all(loop_inv);
                if (!walk_pep706_stmts(tmp, loop_in, loop_flags, local_all_bound, untrackable_flags, untrackable_pep706,
                                       eff_mod, eff_filters, eff_sh_builtins, dummy, depth + 1u)) return false;
                if (tmp2.len > 0) {
                    if (!walk_pep706_stmts(tmp2, loop_in, loop_flags, local_all_bound, untrackable_flags, untrackable_pep706,
                                           eff_mod, eff_filters, eff_sh_builtins, e_out, depth + 1u)) return false;
                    StrSet inter;
                    loop_in.for_each([&](ByteSpan s) noexcept { if (e_out.contains(s)) inter.insert(s); });
                    cur = static_cast<StrSet&&>(inter);
                } else {
                    cur = static_cast<StrSet&&>(loop_in);
                }
                StrSet oinv;
                collect_invalidated_vars(tv, tmp2, oinv);
                flags = static_cast<StrSet&&>(loop_flags);
                flags.sub_all(oinv);
                continue;
            }
            if (k == PRISM_AST_WHILE) {
                tv.role_children(st, PRISM_ROLE_BODY, tmp);
                tv.role_children(st, PRISM_ROLE_ORELSE, tmp2);
                uint32_t test = tv.first_role(st, PRISM_ROLE_TEST);
                StrSet loop_inv;
                if (!collect_invalidated_vars(tv, tmp, loop_inv)) return false;
                Buf<uint32_t> troot;
                if (test != PRISM_NONE_U32) { troot.push(test); collect_invalidated_vars(tv, troot, loop_inv); }
                StrSet loop_in, loop_flags, tcur, tfl, dummy, e_out;
                if (!loop_in.copy_from(cur) || !loop_flags.copy_from(flags)) return false;
                loop_in.sub_all(loop_inv);
                loop_flags.sub_all(loop_inv);
                tcur.copy_from(loop_in); tfl.copy_from(loop_flags);
                if (!eval_pep706_expr(test, tcur, empty_sh, &tfl)) return false;
                if (!walk_pep706_stmts(tmp, loop_in, loop_flags, local_all_bound, untrackable_flags, untrackable_pep706,
                                       eff_mod, eff_filters, eff_sh_builtins, dummy, depth + 1u)) return false;
                if (tmp2.len > 0) {
                    if (!walk_pep706_stmts(tmp2, loop_in, loop_flags, local_all_bound, untrackable_flags, untrackable_pep706,
                                           eff_mod, eff_filters, eff_sh_builtins, e_out, depth + 1u)) return false;
                    StrSet inter;
                    loop_in.for_each([&](ByteSpan s) noexcept { if (e_out.contains(s)) inter.insert(s); });
                    cur = static_cast<StrSet&&>(inter);
                } else {
                    cur = static_cast<StrSet&&>(loop_in);
                }
                StrSet oinv;
                collect_invalidated_vars(tv, tmp2, oinv);
                flags = static_cast<StrSet&&>(loop_flags);
                flags.sub_all(oinv);
                continue;
            }
            if (tv.is_try_node(st)) {
                bool is_try_star = (k == PRISM_AST_TRY_STAR);
                Buf<uint32_t> body, handlers, orelse, finalb;
                tv.role_children(st, PRISM_ROLE_BODY, body);
                tv.role_children(st, PRISM_ROLE_HANDLERS, handlers);
                tv.role_children(st, PRISM_ROLE_ORELSE, orelse);
                tv.role_children(st, PRISM_ROLE_FINALBODY, finalb);
                StrSet body_inv, t_out, dummy;
                if (!collect_invalidated_vars(tv, body, body_inv)) return false;
                if (!walk_pep706_stmts(body, cur, flags, local_all_bound, untrackable_flags, untrackable_pep706,
                                       eff_mod, eff_filters, eff_sh_builtins, t_out, depth + 1u)) return false;
                StrSet o_flags; o_flags.copy_from(flags); o_flags.sub_all(body_inv);
                if (!walk_pep706_stmts(orelse, t_out, o_flags, local_all_bound, untrackable_flags, untrackable_pep706,
                                       eff_mod, eff_filters, eff_sh_builtins, dummy, depth + 1u)) return false;
                StrSet h_base, h_fl_base, cum_type_inv;
                h_base.copy_from(cur); h_base.sub_all(body_inv);
                h_fl_base.copy_from(flags); h_fl_base.sub_all(body_inv);
                for (size_t hi = 0; hi < handlers.len; ++hi) {
                    uint32_t h = handlers.data[hi];
                    StrSet h_in, h_fl_in;
                    h_in.copy_from(h_base); h_in.sub_all(cum_type_inv);
                    h_fl_in.copy_from(h_fl_base); h_fl_in.sub_all(cum_type_inv);
                    uint32_t ht = tv.first_role(h, PRISM_ROLE_EXC_TYPE);
                    if (ht != PRISM_NONE_U32) {
                        eval_pep706_expr(ht, h_in, empty_sh, &h_fl_in);
                        Buf<uint32_t> htr; htr.push(ht);
                        collect_invalidated_vars(tv, htr, cum_type_inv);
                    }
                    ByteSpan hn = tv.name(h);
                    if (hn.len > 0) { h_in.erase(hn); h_fl_in.erase(hn); }
                    tv.role_children(h, PRISM_ROLE_BODY, tmp);
                    if (!walk_pep706_stmts(tmp, h_in, h_fl_in, local_all_bound, untrackable_flags, untrackable_pep706,
                                           eff_mod, eff_filters, eff_sh_builtins, dummy, depth + 1u)) return false;
                    if (is_try_star) {
                        if (hn.len > 0) cum_type_inv.insert(hn);
                        collect_invalidated_vars(tv, tmp, cum_type_inv);
                    }
                }
                StrSet all_inv;
                all_inv.copy_from(body_inv); all_inv.add_all(cum_type_inv);
                Buf<uint32_t> ho;
                for (size_t hi = 0; hi < handlers.len; ++hi) {
                    tv.role_children(handlers.data[hi], PRISM_ROLE_BODY, tmp);
                    for (size_t j = 0; j < tmp.len; ++j) ho.push(tmp.data[j]);
                }
                for (size_t j = 0; j < orelse.len; ++j) ho.push(orelse.data[j]);
                collect_invalidated_vars(tv, ho, all_inv);
                cur.sub_all(all_inv);
                flags.sub_all(all_inv);
                if (finalb.len > 0) {
                    StrSet f_out;
                    if (!walk_pep706_stmts(finalb, cur, flags, local_all_bound, untrackable_flags, untrackable_pep706,
                                           eff_mod, eff_filters, eff_sh_builtins, f_out, depth + 1u)) return false;
                    cur = static_cast<StrSet&&>(f_out);
                }
                StrSet finv;
                collect_invalidated_vars(tv, finalb, finv);
                flags.sub_all(finv);
                continue;
            }
            if (k == PRISM_AST_MATCH) {
                eval_pep706_expr(tv.first_role(st, PRISM_ROLE_SUBJECT), cur, empty_sh, &flags);
                StrSet acc, pat_cap, cum_g_inv;
                acc.copy_from(cur);
                Buf<uint32_t> cs, all_cbody;
                tv.role_children(st, PRISM_ROLE_CASES, cs);
                for (size_t ci = 0; ci < cs.len; ++ci) {
                    uint32_t mc = cs.data[ci];
                    StrSet c_in, c_fl, c_out;
                    c_in.copy_from(cur); c_in.sub_all(cum_g_inv); c_in.sub_all(pat_cap);
                    c_fl.copy_from(flags); c_fl.sub_all(cum_g_inv); c_fl.sub_all(pat_cap);
                    uint32_t pat = tv.first_role(mc, PRISM_ROLE_PATTERN);
                    if (pat != PRISM_NONE_U32) {
                        Buf<uint32_t> pns; Buf<uint8_t> vis;
                        tv.walk_bfs_safe(pat, pns, vis);
                        for (size_t pi = 0; pi < pns.len; ++pi) {
                            uint32_t pn = pns.data[pi];
                            uint8_t pk = tv.kind(pn);
                            if (pk == PRISM_AST_MATCH_AS || pk == PRISM_AST_MATCH_STAR || pk == PRISM_AST_MATCH_MAPPING) {
                                ByteSpan pv = tv.name(pn);
                                if (pv.len > 0) { pat_cap.insert(pv); c_in.erase(pv); c_fl.erase(pv); }
                            }
                        }
                    }
                    uint32_t mg = tv.first_role(mc, PRISM_ROLE_GUARD);
                    if (mg != PRISM_NONE_U32) {
                        eval_pep706_expr(mg, c_in, empty_sh, &c_fl);
                        Buf<uint32_t> gr; gr.push(mg);
                        collect_invalidated_vars(tv, gr, cum_g_inv);
                    }
                    tv.role_children(mc, PRISM_ROLE_BODY, tmp);
                    for (size_t j = 0; j < tmp.len; ++j) all_cbody.push(tmp.data[j]);
                    if (!walk_pep706_stmts(tmp, c_in, c_fl, local_all_bound, untrackable_flags, untrackable_pep706,
                                           eff_mod, eff_filters, eff_sh_builtins, c_out, depth + 1u)) return false;
                    StrSet next_acc;
                    acc.for_each([&](ByteSpan s) noexcept { if (c_out.contains(s)) next_acc.insert(s); });
                    acc = static_cast<StrSet&&>(next_acc);
                }
                acc.sub_all(pat_cap);
                acc.sub_all(cum_g_inv);
                cur = static_cast<StrSet&&>(acc);
                flags.sub_all(pat_cap);
                flags.sub_all(cum_g_inv);
                StrSet cb_inv;
                collect_invalidated_vars(tv, all_cbody, cb_inv);
                flags.sub_all(cb_inv);
                continue;
            }
            if (k == PRISM_AST_IMPORT || k == PRISM_AST_IMPORT_FROM) {
                tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    if (span_eq_cstr(tv.name(al), "*")) { cur.clear(); flags.clear(); }
                    else {
                        ByteSpan nm = TapeView::alias_bound_name(tv.name(al), tv.aux(al), true);
                        cur.erase(nm); flags.erase(nm);
                    }
                });
                continue;
            }
            tv.each_child(st, [&](uint32_t ch, uint8_t) noexcept {
                uint8_t ck = tv.kind(ch);
                if (ck != PRISM_AST_IDENT_STR && ck != PRISM_AST_NONE_SLOT && ck != PRISM_AST_CMP_OP) {
                    eval_pep706_expr(ch, cur, empty_sh, &flags);
                }
            });
        }
        out_cur = static_cast<StrSet&&>(cur);
        return true;
    }

    bool scan_exprs_for_extract(
        uint32_t node,
        const StrSet& comp_shadowed,
        const StrSet& pure_tar,
        const StrSet& eff_mod,
        const StrSet& eff_fn,
        uint32_t depth = 0
    ) noexcept {
        if (node == PRISM_NONE_U32 || depth > 256u) return depth <= 256u;
        uint8_t k = tv.kind(node);
        if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
            return true;
        }
        if (k == PRISM_AST_LAMBDA) {
            uint32_t args = tv.func_args_node(node);
            StrSet lsh;
            lsh.copy_from(comp_shadowed);
            if (args != PRISM_NONE_U32) {
                tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept {
                    scan_exprs_for_extract(d, comp_shadowed, pure_tar, eff_mod, eff_fn, depth + 1u);
                });
                tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                    if (tv.kind(d) != PRISM_AST_NONE_SLOT) scan_exprs_for_extract(d, comp_shadowed, pure_tar, eff_mod, eff_fn, depth + 1u);
                });
                tv.collect_fn_params(node, lsh);
            }
            return scan_exprs_for_extract(tv.first_role(node, PRISM_ROLE_BODY), lsh, pure_tar, eff_mod, eff_fn, depth + 1u);
        }
        if (k == PRISM_AST_LIST_COMP || k == PRISM_AST_SET_COMP ||
            k == PRISM_AST_DICT_COMP || k == PRISM_AST_GENERATOR_EXP) {
            StrSet csh; csh.copy_from(comp_shadowed);
            Buf<uint32_t> gens; tv.role_children(node, PRISM_ROLE_GENERATORS, gens);
            for (size_t gi = 0; gi < gens.len; ++gi) {
                uint32_t g = gens.data[gi];
                scan_exprs_for_extract(tv.first_role(g, PRISM_ROLE_ITER), csh, pure_tar, eff_mod, eff_fn, depth + 1u);
                tv.collect_store_or_del_names(tv.first_role(g, PRISM_ROLE_TARGET), true, false, csh);
                tv.each_role(g, PRISM_ROLE_IFS, [&](uint32_t ife) noexcept {
                    scan_exprs_for_extract(ife, csh, pure_tar, eff_mod, eff_fn, depth + 1u);
                });
            }
            if (k == PRISM_AST_DICT_COMP) {
                scan_exprs_for_extract(tv.first_role(node, PRISM_ROLE_KEY), csh, pure_tar, eff_mod, eff_fn, depth + 1u);
                return scan_exprs_for_extract(tv.first_role(node, PRISM_ROLE_VALUE), csh, pure_tar, eff_mod, eff_fn, depth + 1u);
            }
            return scan_exprs_for_extract(tv.first_role(node, PRISM_ROLE_ELT), csh, pure_tar, eff_mod, eff_fn, depth + 1u);
        }
        if (k == PRISM_AST_CALL) {
            uint32_t fn = tv.first_role(node, PRISM_ROLE_FUNC);
            if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE &&
                (span_eq_cstr(tv.name(fn), "extract") || span_eq_cstr(tv.name(fn), "extractall"))) {
                uint32_t recv = tv.first_role(fn, PRISM_ROLE_VALUE);
                U32Set& target_ids = span_eq_cstr(tv.name(fn), "extract") ? exact_extract_ids : exact_extractall_ids;
                if (recv != PRISM_NONE_U32 && tv.kind(recv) == PRISM_AST_NAME &&
                    pure_tar.contains(tv.name(recv)) && !comp_shadowed.contains(tv.name(recv))) {
                    target_ids.insert(node);
                } else {
                    StrSet em, ef;
                    em.copy_from(eff_mod); em.sub_all(comp_shadowed);
                    ef.copy_from(eff_fn); ef.sub_all(comp_shadowed);
                    if (is_tar_open_expr(tv, recv, em, ef)) target_ids.insert(node);
                }
            }
        }
        bool ok = true;
        tv.each_child(node, [&](uint32_t ch, uint8_t) noexcept {
            if (!ok) return;
            uint8_t ck = tv.kind(ch);
            if (ck == PRISM_AST_IDENT_STR || ck == PRISM_AST_NONE_SLOT || ck == PRISM_AST_CMP_OP) return;
            ok = scan_exprs_for_extract(ch, comp_shadowed, pure_tar, eff_mod, eff_fn, depth + 1u);
        });
        return ok;
    }

    bool analyze_scope(
        const Buf<uint32_t>& stmts,
        const StrSet& param_names,
        const StrSet& enc_mod,
        const StrSet& enc_fn,
        const StrSet& enc_tar,
        bool is_module_scope,
        bool is_class_scope,
        const StrSet& extra_non_tar,
        const StrSet& enc_filters,
        const StrSet& enc_sh_builtins,
        uint32_t depth = 0
    ) noexcept {
        if (depth > 256u) return false;
        Buf<uint32_t> scope_stmts, scope_exprs;
        if (!collect_tar_scope_stmts(tv, stmts, scope_stmts)) return false;
        if (!collect_expr_nodes_in_scope(tv, stmts, scope_exprs)) return false;

        StrSet loc_mod, loc_fn, loc_flt, loc_non_tar_imp, loc_all_bound, loc_non_tar_vars;
        loc_non_tar_imp.copy_from(extra_non_tar);
        loc_all_bound.copy_from(param_names);
        loc_non_tar_vars.copy_from(param_names);
        loc_non_tar_vars.add_all(extra_non_tar);
        if (is_module_scope) {
            loc_non_tar_vars.add_all(tar_global_mutated);
            loc_non_tar_imp.add_all(tar_global_mutated);
        }
        bool has_local_wildcard = false;
        struct Cand { ByteSpan nm; uint32_t rhs; };
        Buf<Cand> cands;

        for (size_t i = 0; i < scope_stmts.len; ++i) {
            uint32_t st = scope_stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                ByteSpan nm = tv.name(st);
                loc_all_bound.insert(nm); loc_non_tar_vars.insert(nm); loc_non_tar_imp.insert(nm);
            } else if (k == PRISM_AST_IMPORT) {
                tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    ByteSpan b = TapeView::alias_bound_name(tv.name(al), tv.aux(al), true);
                    loc_all_bound.insert(b); loc_non_tar_vars.insert(b);
                    if (span_eq_cstr(tv.name(al), "tarfile")) loc_mod.insert(b);
                    else loc_non_tar_imp.insert(b);
                });
            } else if (k == PRISM_AST_IMPORT_FROM) {
                if (tv.importfrom_has_star(st)) {
                    has_local_wildcard = true;
                } else if (tv.extra(st) == 0 && span_eq_cstr(tv.name(st), "tarfile")) {
                    tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan an = tv.name(al);
                        ByteSpan b = TapeView::alias_bound_name(an, tv.aux(al), false);
                        loc_all_bound.insert(b); loc_non_tar_vars.insert(b);
                        if (span_eq_cstr(an, "open") || span_eq_cstr(an, "TarFile")) loc_fn.insert(b);
                        else if (span_eq_cstr(an, "data_filter") || span_eq_cstr(an, "tar_filter")) loc_flt.insert(b);
                        else loc_non_tar_imp.insert(b);
                    });
                } else {
                    tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                        ByteSpan b = TapeView::alias_bound_name(tv.name(al), tv.aux(al), false);
                        loc_all_bound.insert(b); loc_non_tar_vars.insert(b); loc_non_tar_imp.insert(b);
                    });
                }
            } else if (k == PRISM_AST_GLOBAL || k == PRISM_AST_NONLOCAL) {
                tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept {
                    ByteSpan nm = tv.name(idn);
                    loc_all_bound.insert(nm); loc_non_tar_vars.insert(nm); loc_non_tar_imp.insert(nm);
                });
            } else if (k == PRISM_AST_ASSIGN) {
                bool all_nm = true;
                tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept {
                    if (tv.kind(t) != PRISM_AST_NAME) all_nm = false;
                });
                uint32_t val = tv.first_role(st, PRISM_ROLE_VALUE);
                if (all_nm) {
                    tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept {
                        ByteSpan nm = tv.name(t);
                        loc_all_bound.insert(nm); loc_non_tar_imp.insert(nm);
                        cands.push(Cand{nm, val});
                    });
                } else {
                    tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept {
                        StrSet sn; tv.collect_store_or_del_names(t, true, false, sn);
                        loc_all_bound.add_all(sn); loc_non_tar_vars.add_all(sn); loc_non_tar_imp.add_all(sn);
                    });
                }
            } else if (k == PRISM_AST_ANN_ASSIGN) {
                uint32_t tg = tv.first_role(st, PRISM_ROLE_TARGET);
                uint32_t val = tv.first_role(st, PRISM_ROLE_VALUE);
                if (tg != PRISM_NONE_U32 && tv.kind(tg) == PRISM_AST_NAME) {
                    ByteSpan nm = tv.name(tg);
                    loc_all_bound.insert(nm); loc_non_tar_imp.insert(nm);
                    if (val != PRISM_NONE_U32) cands.push(Cand{nm, val});
                    else loc_non_tar_vars.insert(nm);
                } else if (tg != PRISM_NONE_U32) {
                    StrSet sn; tv.collect_store_or_del_names(tg, true, false, sn);
                    loc_all_bound.add_all(sn); loc_non_tar_vars.add_all(sn); loc_non_tar_imp.add_all(sn);
                }
            } else if (k == PRISM_AST_AUG_ASSIGN || k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR) {
                StrSet sn; tv.collect_store_or_del_names(tv.first_role(st, PRISM_ROLE_TARGET), true, false, sn);
                loc_all_bound.add_all(sn); loc_non_tar_vars.add_all(sn); loc_non_tar_imp.add_all(sn);
            } else if (k == PRISM_AST_DELETE) {
                tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t dt) noexcept {
                    StrSet sn; tv.collect_store_or_del_names(dt, true, false, sn);
                    loc_all_bound.add_all(sn); loc_non_tar_vars.add_all(sn); loc_non_tar_imp.add_all(sn);
                });
            } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                tv.each_role(st, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                    uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                    if (ov == PRISM_NONE_U32) return;
                    if (tv.kind(ov) == PRISM_AST_NAME) {
                        ByteSpan nm = tv.name(ov);
                        loc_all_bound.insert(nm); loc_non_tar_imp.insert(nm);
                        cands.push(Cand{nm, tv.first_role(wi, PRISM_ROLE_CONTEXT_EXPR)});
                    } else {
                        StrSet sn; tv.collect_store_or_del_names(ov, true, false, sn);
                        loc_all_bound.add_all(sn); loc_non_tar_vars.add_all(sn); loc_non_tar_imp.add_all(sn);
                    }
                });
            } else if (tv.is_try_node(st)) {
                tv.each_role(st, PRISM_ROLE_HANDLERS, [&](uint32_t h) noexcept {
                    ByteSpan hn = tv.name(h);
                    if (hn.len > 0) {
                        loc_all_bound.insert(hn); loc_non_tar_vars.insert(hn); loc_non_tar_imp.insert(hn);
                    }
                });
            } else if (k == PRISM_AST_MATCH) {
                tv.each_role(st, PRISM_ROLE_CASES, [&](uint32_t mc) noexcept {
                    uint32_t pat = tv.first_role(mc, PRISM_ROLE_PATTERN);
                    if (pat == PRISM_NONE_U32) return;
                    Buf<uint32_t> pns; Buf<uint8_t> vis;
                    tv.walk_bfs_safe(pat, pns, vis);
                    for (size_t pi = 0; pi < pns.len; ++pi) {
                        uint32_t pn = pns.data[pi];
                        uint8_t pk = tv.kind(pn);
                        if (pk == PRISM_AST_MATCH_AS || pk == PRISM_AST_MATCH_STAR || pk == PRISM_AST_MATCH_MAPPING) {
                            ByteSpan pv = tv.name(pn);
                            if (pv.len > 0) { loc_all_bound.insert(pv); loc_non_tar_vars.insert(pv); loc_non_tar_imp.insert(pv); }
                        }
                    }
                });
            }
        }
        for (size_t i = 0; i < scope_exprs.len; ++i) {
            uint32_t en = scope_exprs.data[i];
            if (tv.kind(en) == PRISM_AST_NAMED_EXPR) {
                uint32_t tg = tv.first_role(en, PRISM_ROLE_TARGET);
                if (tg != PRISM_NONE_U32 && tv.kind(tg) == PRISM_AST_NAME) {
                    ByteSpan nm = tv.name(tg);
                    loc_all_bound.insert(nm); loc_non_tar_imp.insert(nm);
                    cands.push(Cand{nm, tv.first_role(en, PRISM_ROLE_VALUE)});
                }
            }
        }

        StrSet eff_mod, eff_fn, eff_flt, eff_sh_bi, inh_tar;
        if (has_local_wildcard) {
            eff_sh_bi.insert_cstr("getattr"); eff_sh_bi.insert_cstr("hasattr");
            eff_sh_bi.insert_cstr("setattr"); eff_sh_bi.insert_cstr("delattr");
        } else {
            StrSet role_conflict;
            loc_mod.for_each([&](ByteSpan s) noexcept {
                if (loc_fn.contains(s) || loc_flt.contains(s)) role_conflict.insert(s);
            });
            loc_fn.for_each([&](ByteSpan s) noexcept {
                if (loc_flt.contains(s)) role_conflict.insert(s);
            });
            eff_mod.copy_from(enc_mod); eff_mod.sub_all(loc_all_bound); eff_mod.add_all(loc_mod);
            eff_mod.sub_all(loc_non_tar_imp); eff_mod.sub_all(role_conflict); eff_mod.sub_all(param_names);

            eff_fn.copy_from(enc_fn); eff_fn.sub_all(loc_all_bound); eff_fn.add_all(loc_fn);
            eff_fn.sub_all(loc_non_tar_imp); eff_fn.sub_all(role_conflict); eff_fn.sub_all(param_names);

            eff_flt.copy_from(enc_filters); eff_flt.sub_all(loc_all_bound); eff_flt.add_all(loc_flt);
            eff_flt.sub_all(loc_non_tar_imp); eff_flt.sub_all(role_conflict); eff_flt.sub_all(param_names);

            eff_sh_bi.copy_from(enc_sh_builtins);
            static const char* const kBI[4] = {"getattr", "hasattr", "setattr", "delattr"};
            for (int bi = 0; bi < 4; ++bi) {
                ByteSpan bs = prism::ds::cspan(kBI[bi]);
                if (loc_all_bound.contains(bs) || tar_global_mutated.contains(bs)) eff_sh_bi.insert(bs);
            }
            inh_tar.copy_from(enc_tar); inh_tar.sub_all(loc_all_bound);
        }

        // Fixed-point pure_tar
        StrSet pure_tar;
        pure_tar.copy_from(inh_tar);
        StrSet cand_names;
        for (size_t i = 0; i < cands.len; ++i) cand_names.insert(cands.data[i].nm);
        auto rhs_is_tar = [&](auto& self, uint32_t rhs, uint32_t d) noexcept -> bool {
            if (rhs == PRISM_NONE_U32 || d > 128u) return false;
            if (is_tar_open_expr(tv, rhs, eff_mod, eff_fn)) return true;
            uint8_t rk = tv.kind(rhs);
            if (rk == PRISM_AST_NAME && pure_tar.contains(tv.name(rhs))) return true;
            if (rk == PRISM_AST_NAMED_EXPR) return self(self, tv.first_role(rhs, PRISM_ROLE_VALUE), d + 1u);
            if (rk == PRISM_AST_IF_EXP) {
                return self(self, tv.first_role(rhs, PRISM_ROLE_BODY), d + 1u) &&
                       self(self, tv.first_role(rhs, PRISM_ROLE_ORELSE), d + 1u);
            }
            return false;
        };
        bool changed = true;
        while (changed) {
            changed = false;
            cand_names.for_each([&](ByteSpan nm) noexcept {
                if (pure_tar.contains(nm) || loc_non_tar_vars.contains(nm)) return;
                bool any = false, all_ok = true;
                for (size_t i = 0; i < cands.len; ++i) {
                    if (cands.data[i].nm == nm) {
                        any = true;
                        if (!rhs_is_tar(rhs_is_tar, cands.data[i].rhs, 0u)) { all_ok = false; break; }
                    }
                }
                if (any && all_ok) { pure_tar.insert(nm); changed = true; }
            });
        }

        // Compute untrackable_flags and untrackable_pep706
        StrSet untrack_flags, untrack_pep;
        untrack_flags.copy_from(extra_non_tar);
        if (is_module_scope) untrack_flags.add_all(tar_global_mutated);
        for (size_t i = 0; i < scope_stmts.len; ++i) {
            uint32_t st = scope_stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_GLOBAL || k == PRISM_AST_NONLOCAL) {
                tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept { untrack_flags.insert(tv.name(idn)); });
            } else if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                Buf<uint32_t> ns; Buf<uint8_t> vis;
                tv.walk_bfs_safe(st, ns, vis);
                for (size_t j = 0; j < ns.len; ++j) {
                    if (tv.kind(ns.data[j]) == PRISM_AST_NAME) untrack_flags.insert(tv.name(ns.data[j]));
                }
            }
        }
        for (size_t i = 0; i < scope_exprs.len; ++i) {
            uint32_t en = scope_exprs.data[i];
            uint8_t k = tv.kind(en);
            if (k == PRISM_AST_LAMBDA) {
                Buf<uint32_t> ns; Buf<uint8_t> vis;
                tv.walk_bfs_safe(tv.first_role(en, PRISM_ROLE_BODY), ns, vis);
                for (size_t j = 0; j < ns.len; ++j) {
                    if (tv.kind(ns.data[j]) == PRISM_AST_NAME) untrack_flags.insert(tv.name(ns.data[j]));
                }
            } else if (k == PRISM_AST_GENERATOR_EXP) {
                Buf<uint32_t> lazy;
                uint32_t elt = tv.first_role(en, PRISM_ROLE_ELT);
                if (elt != PRISM_NONE_U32) lazy.push(elt);
                Buf<uint32_t> gens; tv.role_children(en, PRISM_ROLE_GENERATORS, gens);
                for (size_t gi = 0; gi < gens.len; ++gi) {
                    uint32_t g = gens.data[gi];
                    if (gi > 0) { uint32_t it = tv.first_role(g, PRISM_ROLE_ITER); if (it != PRISM_NONE_U32) lazy.push(it); }
                    uint32_t tg = tv.first_role(g, PRISM_ROLE_TARGET); if (tg != PRISM_NONE_U32) lazy.push(tg);
                    tv.each_role(g, PRISM_ROLE_IFS, [&](uint32_t ife) noexcept { lazy.push(ife); });
                }
                for (size_t li = 0; li < lazy.len; ++li) {
                    Buf<uint32_t> ns; Buf<uint8_t> vis;
                    tv.walk_bfs_safe(lazy.data[li], ns, vis);
                    for (size_t j = 0; j < ns.len; ++j) {
                        uint32_t sn = ns.data[j];
                        if (tv.kind(sn) == PRISM_AST_NAMED_EXPR) {
                            uint32_t nt = tv.first_role(sn, PRISM_ROLE_TARGET);
                            if (nt != PRISM_NONE_U32 && tv.kind(nt) == PRISM_AST_NAME) untrack_flags.insert(tv.name(nt));
                        } else if (tv.kind(sn) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(sn), "extraction_filter") &&
                                   (tv.has_ctx_store(sn) || tv.has_ctx_del(sn))) {
                            uint32_t rv = tv.first_role(sn, PRISM_ROLE_VALUE);
                            if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME) untrack_flags.insert(tv.name(rv));
                        }
                    }
                }
            }
        }
        untrack_pep.copy_from(untrack_flags);
        auto is_fresh_tar_open = [&](auto& self, uint32_t rhs, uint32_t d) noexcept -> bool {
            if (rhs == PRISM_NONE_U32 || d > 128u) return false;
            if (is_tar_open_expr(tv, rhs, eff_mod, eff_fn)) return true;
            if (tv.kind(rhs) == PRISM_AST_IF_EXP) {
                return self(self, tv.first_role(rhs, PRISM_ROLE_BODY), d + 1u) &&
                       self(self, tv.first_role(rhs, PRISM_ROLE_ORELSE), d + 1u);
            }
            return false;
        };
        StrSet multi_or_walrus;
        for (size_t i = 0; i < scope_stmts.len; ++i) {
            uint32_t st = scope_stmts.data[i];
            if (tv.kind(st) == PRISM_AST_ASSIGN && tv.count_role(st, PRISM_ROLE_TARGETS) > 1u) {
                tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t t) noexcept {
                    tv.collect_store_or_del_names(t, true, false, multi_or_walrus);
                });
            }
        }
        for (size_t i = 0; i < scope_exprs.len; ++i) {
            if (tv.kind(scope_exprs.data[i]) == PRISM_AST_NAMED_EXPR) {
                uint32_t nt = tv.first_role(scope_exprs.data[i], PRISM_ROLE_TARGET);
                if (nt != PRISM_NONE_U32 && tv.kind(nt) == PRISM_AST_NAME) multi_or_walrus.insert(tv.name(nt));
            }
        }
        loc_all_bound.for_each([&](ByteSpan nm) noexcept {
            if (loc_non_tar_vars.contains(nm) || multi_or_walrus.contains(nm) || !cand_names.contains(nm)) {
                untrack_pep.insert(nm);
                return;
            }
            bool all_ok = true;
            for (size_t i = 0; i < cands.len; ++i) {
                if (cands.data[i].nm == nm && !is_fresh_tar_open(is_fresh_tar_open, cands.data[i].rhs, 0u)) {
                    all_ok = false; break;
                }
            }
            if (!all_ok) untrack_pep.insert(nm);
        });
        U32Set direct_call_fn_ids, safe_attr_val_ids;
        for (size_t i = 0; i < scope_exprs.len; ++i) {
            uint32_t en = scope_exprs.data[i];
            if (tv.kind(en) == PRISM_AST_CALL) {
                uint32_t fn = tv.first_role(en, PRISM_ROLE_FUNC);
                if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE) direct_call_fn_ids.insert(fn);
            }
        }
        for (size_t i = 0; i < scope_exprs.len; ++i) {
            uint32_t en = scope_exprs.data[i];
            if (tv.kind(en) == PRISM_AST_ATTRIBUTE) {
                uint32_t rv = tv.first_role(en, PRISM_ROLE_VALUE);
                if (rv != PRISM_NONE_U32 && tv.kind(rv) == PRISM_AST_NAME) {
                    ByteSpan attr = tv.name(en);
                    if (is_safe_tar_data_attr(attr) || (is_safe_tar_call_attr(attr) && direct_call_fn_ids.contains(en))) {
                        safe_attr_val_ids.insert(rv);
                    } else {
                        untrack_pep.insert(tv.name(rv));
                    }
                }
            }
        }
        auto is_cb_free_tar_open = [&](auto& self, uint32_t rhs, uint32_t d) noexcept -> bool {
            if (rhs == PRISM_NONE_U32 || d > 128u) return false;
            if (tv.kind(rhs) == PRISM_AST_IF_EXP) {
                return self(self, tv.first_role(rhs, PRISM_ROLE_BODY), d + 1u) &&
                       self(self, tv.first_role(rhs, PRISM_ROLE_ORELSE), d + 1u);
            }
            if (tv.kind(rhs) != PRISM_AST_CALL) return false;
            uint32_t ac = 0; bool bad = false;
            tv.each_role(rhs, PRISM_ROLE_ARGS, [&](uint32_t a) noexcept {
                ++ac;
                if (tv.kind(a) == PRISM_AST_STARRED) bad = true;
            });
            if (bad || ac > 2u) return false;
            tv.each_role(rhs, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept {
                ByteSpan ka = tv.name(kw);
                if (ka.len == 0 || (!span_eq_cstr(ka, "name") && !span_eq_cstr(ka, "mode") &&
                                    !span_eq_cstr(ka, "bufsize") && !span_eq_cstr(ka, "encoding") &&
                                    !span_eq_cstr(ka, "errors"))) {
                    bad = true;
                }
            });
            return !bad;
        };
        for (size_t i = 0; i < scope_stmts.len; ++i) {
            uint32_t st = scope_stmts.data[i];
            if (tv.kind(st) == PRISM_AST_FOR) {
                uint32_t it = tv.first_role(st, PRISM_ROLE_ITER);
                if (it != PRISM_NONE_U32 && tv.kind(it) == PRISM_AST_NAME && cand_names.contains(tv.name(it))) {
                    bool all_ok = true;
                    for (size_t ci = 0; ci < cands.len; ++ci) {
                        if (cands.data[ci].nm == tv.name(it) && !is_cb_free_tar_open(is_cb_free_tar_open, cands.data[ci].rhs, 0u)) {
                            all_ok = false; break;
                        }
                    }
                    if (all_ok) safe_attr_val_ids.insert(it);
                }
            }
        }
        for (size_t i = 0; i < scope_exprs.len; ++i) {
            uint32_t en = scope_exprs.data[i];
            if (tv.kind(en) == PRISM_AST_NAME && tv.has_ctx_load(en) && !safe_attr_val_ids.contains(en)) {
                untrack_pep.insert(tv.name(en));
            }
        }

        StrSet empty_s, dummy_out;
        if (!walk_pep706_stmts(stmts, empty_s, empty_s, loc_all_bound, untrack_flags, untrack_pep,
                               eff_mod, eff_flt, eff_sh_bi, dummy_out)) return false;

        const StrSet& child_mod = is_class_scope ? enc_mod : eff_mod;
        const StrSet& child_fn = is_class_scope ? enc_fn : eff_fn;
        const StrSet& child_tar = is_class_scope ? enc_tar : pure_tar;
        const StrSet& child_flt = is_class_scope ? enc_filters : eff_flt;
        const StrSet& child_sh = is_class_scope ? enc_sh_builtins : eff_sh_bi;

        for (size_t i = 0; i < scope_stmts.len; ++i) {
            uint32_t st = scope_stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
                tv.each_role(st, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { scan_exprs_for_extract(d, empty_s, pure_tar, eff_mod, eff_fn); });
                uint32_t args = tv.func_args_node(st);
                if (args != PRISM_NONE_U32) {
                    tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { scan_exprs_for_extract(d, empty_s, pure_tar, eff_mod, eff_fn); });
                    tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                        if (tv.kind(d) != PRISM_AST_NONE_SLOT) scan_exprs_for_extract(d, empty_s, pure_tar, eff_mod, eff_fn);
                    });
                }
                StrSet cp, c_nl;
                tv.collect_fn_params(st, cp);
                Buf<uint32_t> ns; Buf<uint8_t> vis;
                tv.walk_bfs_safe(st, ns, vis);
                for (size_t j = 0; j < ns.len; ++j) {
                    if (ns.data[j] != st && tv.kind(ns.data[j]) == PRISM_AST_NONLOCAL) {
                        tv.each_role(ns.data[j], PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept { c_nl.insert(tv.name(idn)); });
                    }
                }
                Buf<uint32_t> fb; tv.role_children(st, PRISM_ROLE_BODY, fb);
                if (!analyze_scope(fb, cp, child_mod, child_fn, child_tar, false, false, c_nl, child_flt, child_sh, depth + 1u)) return false;
            } else if (k == PRISM_AST_CLASS_DEF) {
                tv.each_role(st, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { scan_exprs_for_extract(d, empty_s, pure_tar, eff_mod, eff_fn); });
                tv.each_role(st, PRISM_ROLE_BASES, [&](uint32_t b) noexcept { scan_exprs_for_extract(b, empty_s, pure_tar, eff_mod, eff_fn); });
                tv.each_role(st, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept { scan_exprs_for_extract(tv.first_role(kw, PRISM_ROLE_VALUE), empty_s, pure_tar, eff_mod, eff_fn); });
                Buf<uint32_t> cb; tv.role_children(st, PRISM_ROLE_BODY, cb);
                if (!analyze_scope(cb, empty_s, child_mod, child_fn, child_tar, false, true, empty_s, child_flt, child_sh, depth + 1u)) return false;
            } else {
                tv.each_child(st, [&](uint32_t ch, uint8_t) noexcept {
                    uint8_t ck = tv.kind(ch);
                    if (ck == PRISM_AST_IDENT_STR || ck == PRISM_AST_NONE_SLOT || ck == PRISM_AST_CMP_OP) return;
                    if (ck <= PRISM_AST_TYPE_ALIAS || ck == PRISM_AST_EXCEPT_HANDLER || ck == PRISM_AST_MATCH_CASE) return;
                    scan_exprs_for_extract(ch, empty_s, pure_tar, eff_mod, eff_fn);
                });
            }
        }
        return true;
    }
};

} // namespace prism::ast_def

#endif // PRISM_NATIVE_KERNELS_AST_TARFILE_HPP
