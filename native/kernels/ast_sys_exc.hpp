// Stage 3: Exact zero-STL port of prism/_defects_sys_exc.py.
#ifndef PRISM_NATIVE_KERNELS_AST_SYS_EXC_HPP
#define PRISM_NATIVE_KERNELS_AST_SYS_EXC_HPP

#include "ast_tape_helpers.hpp"

namespace prism::ast_def {

using namespace prism::ast_ir;

inline bool expr_or_stmt_suspends(const TapeView& tv, uint32_t root, bool* out_oom = nullptr) noexcept {
    if (root == PRISM_NONE_U32) return false;
    Buf<uint32_t> stk;
    Buf<uint8_t> seen;
    if (!seen.resize_zero(tv.t->node_count)) { if (out_oom) *out_oom = true; return false; }
    if (!stk.push(root)) { if (out_oom) *out_oom = true; return false; }
    bool oom_hit = false;
    while (stk.len > 0) {
        if (oom_hit) { if (out_oom) *out_oom = true; return false; }
        uint32_t sub = stk.data[--stk.len];
        if (sub == PRISM_NONE_U32 || sub >= tv.t->node_count || seen.data[sub]) continue;
        seen.data[sub] = 1u;
        uint8_t k = tv.kind(sub);
        if (k == PRISM_AST_YIELD || k == PRISM_AST_YIELD_FROM || k == PRISM_AST_AWAIT ||
            k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_ASYNC_WITH) {
            return true;
        }
        if (k == PRISM_AST_COMPREHENSION && (tv.nflags(sub) & PRISM_NF_COMP_IS_ASYNC)) {
            return true;
        }
        if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
            tv.each_role(sub, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { if (!stk.push(d)) oom_hit = true; });
            uint32_t ret = tv.first_role(sub, PRISM_ROLE_RETURNS);
            if (ret != PRISM_NONE_U32 && !stk.push(ret)) oom_hit = true;
            uint32_t args = tv.func_args_node(sub);
            if (args != PRISM_NONE_U32) {
                tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { if (!stk.push(d)) oom_hit = true; });
                tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                    if (tv.kind(d) != PRISM_AST_NONE_SLOT && !stk.push(d)) oom_hit = true;
                });
                static const uint8_t kAR[5] = {
                    PRISM_ROLE_POSONLYARGS, PRISM_ROLE_ARG_ARGS, PRISM_ROLE_KWONLYARGS,
                    PRISM_ROLE_VARARG, PRISM_ROLE_KWARG
                };
                for (int ri = 0; ri < 5; ++ri) {
                    tv.each_role(args, kAR[ri], [&](uint32_t a) noexcept {
                        uint32_t an = tv.first_role(a, PRISM_ROLE_ANNOTATION);
                        if (an != PRISM_NONE_U32 && !stk.push(an)) oom_hit = true;
                    });
                }
            }
            if (oom_hit) { if (out_oom) *out_oom = true; return false; }
            continue;
        }
        if (k == PRISM_AST_CLASS_DEF) {
            tv.each_role(sub, PRISM_ROLE_DECORATORS, [&](uint32_t d) noexcept { if (!stk.push(d)) oom_hit = true; });
            tv.each_role(sub, PRISM_ROLE_BASES, [&](uint32_t b) noexcept { if (!stk.push(b)) oom_hit = true; });
            tv.each_role(sub, PRISM_ROLE_KEYWORDS, [&](uint32_t kw) noexcept {
                uint32_t v = tv.first_role(kw, PRISM_ROLE_VALUE);
                if (v != PRISM_NONE_U32 && !stk.push(v)) oom_hit = true;
            });
            if (oom_hit) { if (out_oom) *out_oom = true; return false; }
            continue;
        }
        if (k == PRISM_AST_LAMBDA) {
            uint32_t args = tv.func_args_node(sub);
            if (args != PRISM_NONE_U32) {
                tv.each_role(args, PRISM_ROLE_DEFAULTS, [&](uint32_t d) noexcept { if (!stk.push(d)) oom_hit = true; });
                tv.each_role(args, PRISM_ROLE_KW_DEFAULTS, [&](uint32_t d) noexcept {
                    if (tv.kind(d) != PRISM_AST_NONE_SLOT && !stk.push(d)) oom_hit = true;
                });
            }
            if (oom_hit) { if (out_oom) *out_oom = true; return false; }
            continue;
        }
        tv.each_child(sub, [&](uint32_t ch, uint8_t) noexcept {
            uint8_t ck = tv.kind(ch);
            if (ck != PRISM_AST_IDENT_STR && ck != PRISM_AST_NONE_SLOT && ck != PRISM_AST_CMP_OP) {
                if (!stk.push(ch)) oom_hit = true;
            }
        });
    }
    if (oom_hit && out_oom) *out_oom = true;
    return false;
}

inline bool extract_non_none_guard_names(const TapeView& tv, uint32_t test, StrSet& out, uint32_t depth = 0) noexcept {
    if (test == PRISM_NONE_U32 || depth > 128u) return true;
    uint8_t k = tv.kind(test);
    if (k == PRISM_AST_BOOL_OP && tv.extra(test) == PRISM_BOOLOP_AND) {
        bool ok = true;
        tv.each_role(test, PRISM_ROLE_VALUES, [&](uint32_t v) noexcept {
            if (ok) ok = extract_non_none_guard_names(tv, v, out, depth + 1u);
        });
        return ok;
    }
    if (k == PRISM_AST_COMPARE && tv.count_role(test, PRISM_ROLE_OPS) == 1u &&
        tv.count_role(test, PRISM_ROLE_COMPARATORS) == 1u) {
        uint32_t op_nd = tv.first_role(test, PRISM_ROLE_OPS);
        uint32_t op = tv.extra(op_nd);
        if (op == PRISM_CMPOP_ISNOT || op == PRISM_CMPOP_NOTEQ) {
            uint32_t l = tv.first_role(test, PRISM_ROLE_LEFT);
            uint32_t r = tv.first_role(test, PRISM_ROLE_COMPARATORS);
            if (tv.kind(l) == PRISM_AST_NAME && tv.is_const_none(r)) return out.insert(tv.name(l));
            if (tv.kind(r) == PRISM_AST_NAME && tv.is_const_none(l)) return out.insert(tv.name(r));
        }
    }
    return true;
}

struct SysExcGuardAnalyzer {
    const TapeView& tv;
    bool has_module_wildcard_import;
    const StrSet& nullable_type_names;
    const StrSet& stdlib_cb_mutated_attrs;
    const StrSet& stdlib_cb_rebound_names;
    const StrSet& sys_exc_info_aliases;
    const StrSet& sys_exception_aliases;
    const StrSet& sys_mod_aliases;
    U32Set guarded_lines;
    mutable bool oom = false;
    bool oom_ok(bool ok) const noexcept { if (!ok) oom = true; return ok; }

    bool annotation_allows_none(uint32_t ann, const StrSet& extra_nullable, uint32_t depth = 0) const noexcept {
        if (ann == PRISM_NONE_U32) return false;
        if (depth > 4u) return true;
        Buf<uint32_t> nodes;
        Buf<uint8_t> vis;
        if (!tv.walk_bfs_safe(ann, nodes, vis)) { oom = true; return true; }
        for (size_t i = 0; i < nodes.len; ++i) {
            uint32_t sub = nodes.data[i];
            uint8_t k = tv.kind(sub);
            if (k == PRISM_AST_CONSTANT) {
                if (tv.is_const_none(sub)) return true;
                if (tv.is_const_str(sub)) {
                    if (tv.nflags(sub) & PRISM_NF_EVAL_ANN_ERR) return true;
                    uint32_t ev = tv.first_role(sub, PRISM_ROLE_EVAL_ANN);
                    if (ev != PRISM_NONE_U32 && annotation_allows_none(ev, extra_nullable, depth + 1u)) {
                        return true;
                    }
                }
            } else if (k == PRISM_AST_NAME || k == PRISM_AST_ATTRIBUTE) {
                ByteSpan nm = tv.name(sub);
                if (nullable_type_names.contains(nm) || extra_nullable.contains(nm)) return true;
            }
        }
        return false;
    }

    bool is_sys_exc_info_call(uint32_t expr, const StrSet& shadowed) const noexcept {
        if (has_module_wildcard_import || expr == PRISM_NONE_U32 || tv.kind(expr) != PRISM_AST_CALL) return false;
        if (tv.count_role(expr, PRISM_ROLE_ARGS) != 0u || tv.count_role(expr, PRISM_ROLE_KEYWORDS) != 0u) return false;
        uint32_t fn = tv.first_role(expr, PRISM_ROLE_FUNC);
        if (fn == PRISM_NONE_U32) return false;
        if (tv.kind(fn) == PRISM_AST_NAME) {
            ByteSpan id = tv.name(fn);
            return sys_exc_info_aliases.contains(id) &&
                   !stdlib_cb_rebound_names.contains(id) &&
                   !shadowed.contains(id) &&
                   !stdlib_cb_mutated_attrs.contains_cstr("exc_info");
        }
        if (tv.kind(fn) == PRISM_AST_ATTRIBUTE && span_eq_cstr(tv.name(fn), "exc_info") &&
            !stdlib_cb_mutated_attrs.contains_cstr("exc_info")) {
            uint32_t recv = tv.first_role(fn, PRISM_ROLE_VALUE);
            if (recv != PRISM_NONE_U32 && tv.kind(recv) == PRISM_AST_NAME) {
                ByteSpan rid = tv.name(recv);
                return sys_mod_aliases.contains(rid) &&
                       !stdlib_cb_rebound_names.contains(rid) &&
                       !shadowed.contains(rid);
            }
        }
        return false;
    }

    bool is_sys_exc_value_expr(uint32_t expr, const StrSet& shadowed) const noexcept {
        if (has_module_wildcard_import || expr == PRISM_NONE_U32) return false;
        uint8_t k = tv.kind(expr);
        if (k == PRISM_AST_CALL && tv.count_role(expr, PRISM_ROLE_ARGS) == 0u &&
            tv.count_role(expr, PRISM_ROLE_KEYWORDS) == 0u) {
            uint32_t fn = tv.first_role(expr, PRISM_ROLE_FUNC);
            if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_NAME) {
                ByteSpan id = tv.name(fn);
                return sys_exception_aliases.contains(id) &&
                       !stdlib_cb_rebound_names.contains(id) &&
                       !shadowed.contains(id) &&
                       !stdlib_cb_mutated_attrs.contains_cstr("exception");
            }
            if (fn != PRISM_NONE_U32 && tv.kind(fn) == PRISM_AST_ATTRIBUTE &&
                span_eq_cstr(tv.name(fn), "exception") && !stdlib_cb_mutated_attrs.contains_cstr("exception")) {
                uint32_t recv = tv.first_role(fn, PRISM_ROLE_VALUE);
                if (recv != PRISM_NONE_U32 && tv.kind(recv) == PRISM_AST_NAME) {
                    ByteSpan rid = tv.name(recv);
                    return sys_mod_aliases.contains(rid) &&
                           !stdlib_cb_rebound_names.contains(rid) &&
                           !shadowed.contains(rid);
                }
            }
        }
        if (k == PRISM_AST_SUBSCRIPT && is_sys_exc_info_call(tv.first_role(expr, PRISM_ROLE_VALUE), shadowed)) {
            uint32_t sl = tv.first_role(expr, PRISM_ROLE_SLICE);
            int32_t iv = -1;
            if (sl != PRISM_NONE_U32 && tv.is_const_int(sl, &iv) && (iv == 0 || iv == 1 || iv == 2)) {
                return true;
            }
        }
        return false;
    }

    bool is_active_exc_guard_test(
        uint32_t test,
        const StrSet& shadowed,
        const StrSet& non_none_names,
        const StrSet& reassigned,
        uint32_t depth = 0
    ) const noexcept {
        if (test == PRISM_NONE_U32 || depth > 128u) return false;
        if (expr_or_stmt_suspends(tv, test, &oom)) return false;
        uint8_t k = tv.kind(test);
        if (k == PRISM_AST_BOOL_OP && tv.extra(test) == PRISM_BOOLOP_AND) {
            StrSet added, aug;
            if (!extract_non_none_guard_names(tv, test, added)) { oom = true; return false; }
            added.sub_all(reassigned);
            if (!aug.copy_from(non_none_names) || !aug.add_all(added)) { oom = true; return false; }
            bool hit = false;
            tv.each_role(test, PRISM_ROLE_VALUES, [&](uint32_t v) noexcept {
                if (!hit && is_active_exc_guard_test(v, shadowed, aug, reassigned, depth + 1u)) hit = true;
            });
            return hit;
        }
        if (is_sys_exc_value_expr(test, shadowed)) return true;
        if (k == PRISM_AST_CALL && tv.is_name_eq(tv.first_role(test, PRISM_ROLE_FUNC), "any") &&
            !shadowed.contains_cstr("any") && !stdlib_cb_rebound_names.contains_cstr("any") &&
            tv.count_role(test, PRISM_ROLE_ARGS) == 1u && tv.count_role(test, PRISM_ROLE_KEYWORDS) == 0u &&
            is_sys_exc_info_call(tv.first_role(test, PRISM_ROLE_ARGS), shadowed)) {
            return true;
        }
        if (k == PRISM_AST_COMPARE && tv.count_role(test, PRISM_ROLE_OPS) == 1u &&
            tv.count_role(test, PRISM_ROLE_COMPARATORS) == 1u) {
            uint32_t op = tv.extra(tv.first_role(test, PRISM_ROLE_OPS));
            uint32_t l = tv.first_role(test, PRISM_ROLE_LEFT);
            uint32_t r = tv.first_role(test, PRISM_ROLE_COMPARATORS);
            if (op == PRISM_CMPOP_ISNOT || op == PRISM_CMPOP_NOTEQ) {
                if (is_sys_exc_value_expr(l, shadowed) && tv.is_const_none(r)) return true;
                if (is_sys_exc_value_expr(r, shadowed) && tv.is_const_none(l)) return true;
            } else if (op == PRISM_CMPOP_IS) {
                if (is_sys_exc_value_expr(r, shadowed) && tv.kind(l) == PRISM_AST_NAME && non_none_names.contains(tv.name(l))) return true;
                if (is_sys_exc_value_expr(l, shadowed) && tv.kind(r) == PRISM_AST_NAME && non_none_names.contains(tv.name(r))) return true;
            }
        }
        return false;
    }

    bool collect_scope_bindings(
        const Buf<uint32_t>& stmts,
        const StrSet& active_except_as,
        StrSet& local_shadowed,
        StrSet& maybe_none,
        StrSet& except_derived,
        uint32_t depth = 0
    ) const noexcept {
        if (depth > 256u) return false;
        Buf<uint32_t> tmp, tmp2;
        for (size_t i = 0; i < stmts.len; ++i) {
            uint32_t st = stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF || k == PRISM_AST_CLASS_DEF) {
                if (!local_shadowed.insert(tv.name(st)) || !maybe_none.insert(tv.name(st))) return false;
                continue;
            }
            if (k == PRISM_AST_IMPORT) {
                bool ok = true;
                tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    ByteSpan b = TapeView::alias_bound_name(tv.name(al), tv.aux(al), true);
                    ok = ok && local_shadowed.insert(b) && maybe_none.insert(b);
                });
                if (!ok) return false;
                continue;
            }
            if (k == PRISM_AST_IMPORT_FROM) {
                bool ok = true;
                tv.each_role(st, PRISM_ROLE_NAMES, [&](uint32_t al) noexcept {
                    ByteSpan b = TapeView::alias_bound_name(tv.name(al), tv.aux(al), false);
                    ok = ok && local_shadowed.insert(b) && maybe_none.insert(b);
                });
                if (!ok) return false;
                continue;
            }
            if (k == PRISM_AST_ASSIGN) {
                uint32_t t0 = tv.first_role(st, PRISM_ROLE_TARGETS);
                uint32_t val = tv.first_role(st, PRISM_ROLE_VALUE);
                bool is_exc_alias = (tv.count_role(st, PRISM_ROLE_TARGETS) == 1u) &&
                                    (t0 != PRISM_NONE_U32 && tv.kind(t0) == PRISM_AST_NAME) &&
                                    (val != PRISM_NONE_U32 && tv.kind(val) == PRISM_AST_NAME && active_except_as.contains(tv.name(val)));
                bool ok = true;
                tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t tgt) noexcept {
                    if (!ok) return;
                    Buf<uint32_t> ns; Buf<uint8_t> vis;
                    if (!tv.walk_bfs_safe(tgt, ns, vis)) { ok = false; return; }
                    for (size_t ni = 0; ni < ns.len; ++ni) {
                        uint32_t inn = ns.data[ni];
                        if (tv.kind(inn) == PRISM_AST_NAME && tv.has_ctx_store(inn)) {
                            ok = ok && local_shadowed.insert(tv.name(inn));
                            if (is_exc_alias && inn == t0) ok = ok && except_derived.insert(tv.name(inn));
                            else ok = ok && maybe_none.insert(tv.name(inn));
                        }
                    }
                });
                if (!ok) return false;
            } else if (k == PRISM_AST_ANN_ASSIGN) {
                uint32_t tgt = tv.first_role(st, PRISM_ROLE_TARGET);
                uint32_t val = tv.first_role(st, PRISM_ROLE_VALUE);
                if (tgt != PRISM_NONE_U32 && tv.kind(tgt) == PRISM_AST_NAME) {
                    if (!local_shadowed.insert(tv.name(tgt))) return false;
                    if (val != PRISM_NONE_U32) {
                        if (tv.kind(val) == PRISM_AST_NAME && active_except_as.contains(tv.name(val))) {
                            if (!except_derived.insert(tv.name(tgt))) return false;
                        } else {
                            if (!maybe_none.insert(tv.name(tgt))) return false;
                        }
                    }
                }
            } else if (k == PRISM_AST_AUG_ASSIGN) {
                uint32_t tgt = tv.first_role(st, PRISM_ROLE_TARGET);
                if (tgt != PRISM_NONE_U32 && tv.kind(tgt) == PRISM_AST_NAME) {
                    if (!local_shadowed.insert(tv.name(tgt)) || !maybe_none.insert(tv.name(tgt))) return false;
                }
            } else if (k == PRISM_AST_DELETE) {
                bool ok = true;
                tv.each_role(st, PRISM_ROLE_TARGETS, [&](uint32_t dt) noexcept {
                    if (!ok) return;
                    Buf<uint32_t> ns; Buf<uint8_t> vis;
                    if (!tv.walk_bfs_safe(dt, ns, vis)) { ok = false; return; }
                    for (size_t ni = 0; ni < ns.len; ++ni) {
                        uint32_t inn = ns.data[ni];
                        if (tv.kind(inn) == PRISM_AST_NAME && tv.has_ctx_del(inn)) {
                            ok = ok && local_shadowed.insert(tv.name(inn)) && maybe_none.insert(tv.name(inn));
                        }
                    }
                });
                if (!ok) return false;
            }
            // Scan direct non-stmt/non-def/non-lambda children for NamedExpr
            bool ok = true;
            tv.each_child(st, [&](uint32_t ch, uint8_t) noexcept {
                if (!ok) return;
                uint8_t ck = tv.kind(ch);
                if (ck == PRISM_AST_IDENT_STR || ck == PRISM_AST_NONE_SLOT || ck == PRISM_AST_CMP_OP) return;
                if (ck <= PRISM_AST_TYPE_ALIAS || ck == PRISM_AST_LAMBDA) return; // stmt/def/class/lambda
                Buf<uint32_t> roots, sub_e;
                if (!roots.push(ch) || !tv.iter_func_body_nodes(roots, false, sub_e)) { ok = false; return; }
                for (size_t ei = 0; ei < sub_e.len; ++ei) {
                    uint32_t se = sub_e.data[ei];
                    if (tv.kind(se) == PRISM_AST_NAMED_EXPR) {
                        uint32_t nt = tv.first_role(se, PRISM_ROLE_TARGET);
                        if (nt != PRISM_NONE_U32 && tv.kind(nt) == PRISM_AST_NAME) {
                            ok = ok && local_shadowed.insert(tv.name(nt)) && maybe_none.insert(tv.name(nt));
                        }
                    }
                }
            });
            if (!ok) return false;

            if (k == PRISM_AST_IF) {
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                    !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp) ||
                    !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
            } else if (tv.is_try_node(st)) {
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                    !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
                Buf<uint32_t> hs;
                if (!tv.role_children(st, PRISM_ROLE_HANDLERS, hs)) return false;
                for (size_t hi = 0; hi < hs.len; ++hi) {
                    uint32_t h = hs.data[hi];
                    ByteSpan hn = tv.name(h);
                    bool h_rebound = false;
                    if (!tv.role_children(h, PRISM_ROLE_BODY, tmp)) return false;
                    if (hn.len > 0) {
                        if (!local_shadowed.insert(hn)) return false;
                        Buf<uint32_t> sub_h;
                        if (!tv.iter_func_body_nodes(tmp, false, sub_h)) return false;
                        for (size_t si = 0; si < sub_h.len; ++si) {
                            uint32_t sn = sub_h.data[si];
                            if (tv.kind(sn) == PRISM_AST_NAME && (tv.has_ctx_store(sn) || tv.has_ctx_del(sn)) && tv.name(sn) == hn) {
                                h_rebound = true;
                                break;
                            }
                        }
                    }
                    StrSet next_exc;
                    if (!next_exc.copy_from(active_except_as)) return false;
                    if (hn.len > 0 && !h_rebound && !next_exc.insert(hn)) return false;
                    if (!collect_scope_bindings(tmp, next_exc, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
                }
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp) ||
                    !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_FINALBODY, tmp) ||
                    !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
            } else if (k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR) {
                uint32_t tgt = tv.first_role(st, PRISM_ROLE_TARGET);
                if (tgt != PRISM_NONE_U32) {
                    if (!tv.collect_store_or_del_names(tgt, false, false, local_shadowed) ||
                        !tv.collect_store_or_del_names(tgt, false, false, maybe_none)) return false;
                }
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                    !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp) ||
                    !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
            } else if (k == PRISM_AST_WHILE) {
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                    !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp) ||
                    !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
            } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                bool wok = true;
                tv.each_role(st, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                    uint32_t ov = tv.first_role(wi, PRISM_ROLE_OPTIONAL_VARS);
                    if (wok && ov != PRISM_NONE_U32) {
                        wok = wok && tv.collect_store_or_del_names(ov, false, false, local_shadowed) &&
                              oom_ok(tv.collect_store_or_del_names(ov, false, false, maybe_none));
                    }
                });
                if (!wok || !tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                    !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
            } else if (k == PRISM_AST_MATCH) {
                Buf<uint32_t> cs;
                if (!tv.role_children(st, PRISM_ROLE_CASES, cs)) return false;
                for (size_t ci = 0; ci < cs.len; ++ci) {
                    uint32_t pat = tv.first_role(cs.data[ci], PRISM_ROLE_PATTERN);
                    if (pat != PRISM_NONE_U32) {
                        Buf<uint32_t> pns; Buf<uint8_t> vis;
                        if (!tv.walk_bfs_safe(pat, pns, vis)) return false;
                        for (size_t pi = 0; pi < pns.len; ++pi) {
                            uint32_t pn = pns.data[pi];
                            uint8_t pk = tv.kind(pn);
                            if (pk == PRISM_AST_MATCH_AS || pk == PRISM_AST_MATCH_STAR || pk == PRISM_AST_MATCH_MAPPING) {
                                ByteSpan nm = tv.name(pn);
                                if (nm.len > 0 && (!local_shadowed.insert(nm) || !maybe_none.insert(nm))) return false;
                            }
                        }
                    }
                    if (!tv.role_children(cs.data[ci], PRISM_ROLE_BODY, tmp) ||
                        !collect_scope_bindings(tmp, active_except_as, local_shadowed, maybe_none, except_derived, depth + 1u)) return false;
                }
            }
        }
        return true;
    }

    bool walk(
        const Buf<uint32_t>& stmts,
        const StrSet& shadowed,
        const StrSet& non_none_names,
        const StrSet& reassigned,
        bool in_guard,
        const StrSet& extra_nullable,
        uint32_t depth = 0
    ) noexcept {
        if (depth > 256u) return false;
        bool cur_guard = in_guard;
        Buf<uint32_t> tmp, tmp2;
        for (size_t i = 0; i < stmts.len; ++i) {
            uint32_t st = stmts.data[i];
            uint8_t k = tv.kind(st);
            if (k == PRISM_AST_FUNCTION_DEF || k == PRISM_AST_ASYNC_FUNCTION_DEF) {
                StrSet fn_extra;
                if (!fn_extra.copy_from(extra_nullable)) return false;
                tv.each_role(st, PRISM_ROLE_TYPE_PARAMS, [&](uint32_t tp) noexcept {
                    ByteSpan tpn = tv.name(tp);
                    if (tpn.len > 0) oom_ok(fn_extra.insert(tpn));
                });
                Buf<uint32_t> pos_args, kw_args, kw_defs, defs;
                uint32_t args_nd = tv.func_args_node(st);
                if (args_nd != PRISM_NONE_U32) {
                    oom_ok(tv.role_children(args_nd, PRISM_ROLE_POSONLYARGS, pos_args));
                    Buf<uint32_t> reg_args;
                    oom_ok(tv.role_children(args_nd, PRISM_ROLE_ARG_ARGS, reg_args));
                    for (size_t ri = 0; ri < reg_args.len; ++ri) oom_ok(pos_args.push(reg_args.data[ri]));
                    oom_ok(tv.role_children(args_nd, PRISM_ROLE_KWONLYARGS, kw_args));
                    oom_ok(tv.role_children(args_nd, PRISM_ROLE_DEFAULTS, defs));
                    oom_ok(tv.role_children(args_nd, PRISM_ROLE_KW_DEFAULTS, kw_defs));
                }
                StrSet fn_shadowed, fn_reassigned, fn_maybe_none, fn_except_derived, fn_body_mutated;
                if (!fn_shadowed.copy_from(shadowed)) return false;
                size_t n_def = defs.len;
                size_t def_start = (n_def <= pos_args.len) ? (pos_args.len - n_def) : 0;
                for (size_t pi = 0; pi < pos_args.len; ++pi) {
                    ByteSpan nm = tv.name(pos_args.data[pi]);
                    oom_ok(fn_shadowed.insert(nm));
                    if (n_def > 0 && pi >= def_start) oom_ok(fn_maybe_none.insert(nm));
                }
                for (size_t ki = 0; ki < kw_args.len; ++ki) {
                    ByteSpan nm = tv.name(kw_args.data[ki]);
                    oom_ok(fn_shadowed.insert(nm));
                    if (ki < kw_defs.len && tv.kind(kw_defs.data[ki]) != PRISM_AST_NONE_SLOT) {
                        oom_ok(fn_maybe_none.insert(nm));
                    }
                }
                if (args_nd != PRISM_NONE_U32) {
                    uint32_t va = tv.first_role(args_nd, PRISM_ROLE_VARARG);
                    if (va != PRISM_NONE_U32) oom_ok(fn_shadowed.insert(tv.name(va)));
                    uint32_t kwa = tv.first_role(args_nd, PRISM_ROLE_KWARG);
                    if (kwa != PRISM_NONE_U32) oom_ok(fn_shadowed.insert(tv.name(kwa)));
                }
                Buf<uint32_t> all_ns; Buf<uint8_t> vis;
                if (!tv.walk_bfs_safe(st, all_ns, vis)) return false;
                for (size_t ni = 0; ni < all_ns.len; ++ni) {
                    uint32_t nd = all_ns.data[ni];
                    if (nd != st && tv.kind(nd) == PRISM_AST_NONLOCAL) {
                        tv.each_role(nd, PRISM_ROLE_NAMES, [&](uint32_t idn) noexcept {
                            oom_ok(fn_reassigned.insert(tv.name(idn)));
                        });
                    }
                }
                oom_ok(fn_maybe_none.add_all(fn_reassigned));
                for (size_t pi = 0; pi < pos_args.len; ++pi) {
                    uint32_t an = tv.first_role(pos_args.data[pi], PRISM_ROLE_ANNOTATION);
                    if (annotation_allows_none(an, fn_extra)) oom_ok(fn_maybe_none.insert(tv.name(pos_args.data[pi])));
                }
                for (size_t ki = 0; ki < kw_args.len; ++ki) {
                    uint32_t an = tv.first_role(kw_args.data[ki], PRISM_ROLE_ANNOTATION);
                    if (annotation_allows_none(an, fn_extra)) oom_ok(fn_maybe_none.insert(tv.name(kw_args.data[ki])));
                }
                StrSet empty_s;
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                    !collect_scope_bindings(tmp, empty_s, fn_shadowed, fn_body_mutated, fn_except_derived)) return false;
                oom_ok(fn_reassigned.add_all(fn_body_mutated));
                oom_ok(fn_maybe_none.add_all(fn_body_mutated));
                StrSet fn_non_none;
                for (size_t pi = 0; pi < pos_args.len; ++pi) oom_ok(fn_non_none.insert(tv.name(pos_args.data[pi])));
                for (size_t ki = 0; ki < kw_args.len; ++ki) oom_ok(fn_non_none.insert(tv.name(kw_args.data[ki])));
                oom_ok(fn_non_none.add_all(fn_except_derived));
                fn_non_none.sub_all(fn_maybe_none);
                if (!walk(tmp, fn_shadowed, fn_non_none, fn_reassigned, false, fn_extra, depth + 1u)) return false;
                if (expr_or_stmt_suspends(tv, st, &oom)) cur_guard = false;
                continue;
            }
            if (k == PRISM_AST_CLASS_DEF) {
                StrSet cls_extra, empty_nn, empty_ra;
                if (!cls_extra.copy_from(extra_nullable)) return false;
                tv.each_role(st, PRISM_ROLE_TYPE_PARAMS, [&](uint32_t tp) noexcept {
                    ByteSpan tpn = tv.name(tp);
                    if (tpn.len > 0) oom_ok(cls_extra.insert(tpn));
                });
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                    !walk(tmp, shadowed, empty_nn, empty_ra, false, cls_extra, depth + 1u)) return false;
                if (expr_or_stmt_suspends(tv, st, &oom)) cur_guard = false;
                continue;
            }
            if (k == PRISM_AST_RAISE && tv.first_role(st, PRISM_ROLE_EXC) == PRISM_NONE_U32 && cur_guard) {
                if (!guarded_lines.insert(tv.line(st))) return false;
                continue;
            }
            if (k == PRISM_AST_IF) {
                uint32_t test = tv.first_role(st, PRISM_ROLE_TEST);
                bool test_susp = expr_or_stmt_suspends(tv, test, &oom);
                bool guard_here = (!test_susp) && (cur_guard || is_active_exc_guard_test(test, shadowed, non_none_names, reassigned));
                StrSet body_nn;
                if (!body_nn.copy_from(non_none_names)) return false;
                if (!test_susp) {
                    StrSet added;
                    if (!extract_non_none_guard_names(tv, test, added)) return false;
                    added.sub_all(reassigned);
                    oom_ok(body_nn.add_all(added));
                }
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                    !walk(tmp, shadowed, body_nn, reassigned, guard_here, extra_nullable, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp2) ||
                    !walk(tmp2, shadowed, non_none_names, reassigned, cur_guard && !test_susp, extra_nullable, depth + 1u)) return false;
            } else if (tv.is_try_node(st)) {
                Buf<uint32_t> body, handlers, orelse, finalb;
                oom_ok(tv.role_children(st, PRISM_ROLE_BODY, body));
                oom_ok(tv.role_children(st, PRISM_ROLE_HANDLERS, handlers));
                oom_ok(tv.role_children(st, PRISM_ROLE_ORELSE, orelse));
                oom_ok(tv.role_children(st, PRISM_ROLE_FINALBODY, finalb));
                bool try_susp = false;
                for (size_t j = 0; j < body.len; ++j) if (expr_or_stmt_suspends(tv, body.data[j], &oom)) { try_susp = true; break; }
                bool any_h_susp = false;
                for (size_t hi = 0; hi < handlers.len && !any_h_susp; ++hi) {
                    uint32_t h = handlers.data[hi];
                    uint32_t ht = tv.first_role(h, PRISM_ROLE_EXC_TYPE);
                    if (ht != PRISM_NONE_U32 && expr_or_stmt_suspends(tv, ht, &oom)) { any_h_susp = true; break; }
                    oom_ok(tv.role_children(h, PRISM_ROLE_BODY, tmp));
                    for (size_t j = 0; j < tmp.len; ++j) if (expr_or_stmt_suspends(tv, tmp.data[j], &oom)) { any_h_susp = true; break; }
                }
                bool orelse_susp = false;
                for (size_t j = 0; j < orelse.len; ++j) if (expr_or_stmt_suspends(tv, orelse.data[j], &oom)) { orelse_susp = true; break; }
                if (!walk(body, shadowed, non_none_names, reassigned, cur_guard, extra_nullable, depth + 1u)) return false;
                bool prior_ht_susp = false;
                for (size_t hi = 0; hi < handlers.len; ++hi) {
                    uint32_t h = handlers.data[hi];
                    uint32_t ht = tv.first_role(h, PRISM_ROLE_EXC_TYPE);
                    if (ht != PRISM_NONE_U32 && expr_or_stmt_suspends(tv, ht, &oom)) prior_ht_susp = true;
                    oom_ok(tv.role_children(h, PRISM_ROLE_BODY, tmp));
                    if (!walk(tmp, shadowed, non_none_names, reassigned,
                              cur_guard && !try_susp && !prior_ht_susp, extra_nullable, depth + 1u)) return false;
                }
                if (!walk(orelse, shadowed, non_none_names, reassigned, cur_guard && !try_susp, extra_nullable, depth + 1u)) return false;
                if (!walk(finalb, shadowed, non_none_names, reassigned,
                          cur_guard && !(try_susp || any_h_susp || orelse_susp), extra_nullable, depth + 1u)) return false;
            } else if (k == PRISM_AST_FOR || k == PRISM_AST_ASYNC_FOR || k == PRISM_AST_WHILE) {
                bool lg = cur_guard && !expr_or_stmt_suspends(tv, st, &oom);
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                    !walk(tmp, shadowed, non_none_names, reassigned, lg, extra_nullable, depth + 1u)) return false;
                if (!tv.role_children(st, PRISM_ROLE_ORELSE, tmp2) ||
                    !walk(tmp2, shadowed, non_none_names, reassigned, lg, extra_nullable, depth + 1u)) return false;
            } else if (k == PRISM_AST_WITH || k == PRISM_AST_ASYNC_WITH) {
                bool wg = cur_guard && (k != PRISM_AST_ASYNC_WITH);
                if (wg) {
                    tv.each_role(st, PRISM_ROLE_ITEMS, [&](uint32_t wi) noexcept {
                        if (wg && expr_or_stmt_suspends(tv, tv.first_role(wi, PRISM_ROLE_CONTEXT_EXPR))) wg = false;
                    });
                }
                if (!tv.role_children(st, PRISM_ROLE_BODY, tmp) ||
                    !walk(tmp, shadowed, non_none_names, reassigned, wg, extra_nullable, depth + 1u)) return false;
            } else if (k == PRISM_AST_MATCH) {
                bool subj_susp = expr_or_stmt_suspends(tv, tv.first_role(st, PRISM_ROLE_SUBJECT));
                bool prior_g_susp = false;
                Buf<uint32_t> cs;
                if (!tv.role_children(st, PRISM_ROLE_CASES, cs)) return false;
                for (size_t ci = 0; ci < cs.len; ++ci) {
                    uint32_t mc = cs.data[ci];
                    uint32_t mg = tv.first_role(mc, PRISM_ROLE_GUARD);
                    if (mg != PRISM_NONE_U32 && expr_or_stmt_suspends(tv, mg, &oom)) prior_g_susp = true;
                    oom_ok(tv.role_children(mc, PRISM_ROLE_BODY, tmp));
                    if (!walk(tmp, shadowed, non_none_names, reassigned,
                              cur_guard && !subj_susp && !prior_g_susp, extra_nullable, depth + 1u)) return false;
                }
            }
            if (expr_or_stmt_suspends(tv, st, &oom)) cur_guard = false;
        }
        return !oom;
    }
};

} // namespace prism::ast_def

#endif // PRISM_NATIVE_KERNELS_AST_SYS_EXC_HPP
