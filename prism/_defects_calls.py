"""AST defect rule checkers and deduplicated emission for ``prism.defects``."""
from __future__ import annotations

import ast
import io
import re
import tokenize
from typing import Any

from prism import _tree_walk
from prism._defects_flow import _PythonFlowState, _iter_func_body_nodes
from prism._defects_regex import (
    _PATH_PREFIX_HINTS,
    _RE_FUNCS,
    _UNANCHORED_RE_FUNCS,
    _block_mutates_iter_without_exit,
    _has_nested_quantifier_redos,
    _is_re_flag_expr,
    _is_tailfree_single_atomic_group,
)

__all__ = [
    "emit_ast_defects",
]

_PURE_CALL_NAMES: frozenset[str] = frozenset(
    {"isinstance", "issubclass", "hasattr", "len", "type", "bool", "int", "str", "abs"}
)


def _is_os_close_call(call_node: ast.AST) -> str | None:
    if (
        isinstance(call_node, ast.Call)
        and isinstance(call_node.func, ast.Attribute)
        and isinstance(call_node.func.value, ast.Name)
        and call_node.func.value.id == "os"
        and call_node.func.attr == "close"
        and len(call_node.args) == 1
        and isinstance(call_node.args[0], ast.Name)
    ):
        return call_node.args[0].id
    return None


def _has_unintended_regex_backspace(src: str, pat_expr: ast.Constant) -> bool:
    """Return True if *pat_expr* produces ``\\x08`` via ``\\b`` or a raw 0x08 byte."""
    seg = ast.get_source_segment(src, pat_expr)
    if seg is None:
        return True
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(f"({seg})", newline=None).readline))
    except (tokenize.TokenError, IndentationError):
        return True
    found_string = False
    for tok in tokens:
        if tok.type != tokenize.STRING:
            continue
        found_string = True
        raw_tok = tok.string
        q_idx = min((i for i in (raw_tok.find("'"), raw_tok.find('"')) if i >= 0), default=-1)
        if q_idx < 0:
            return True
        prefix = raw_tok[:q_idx].lower()
        q3 = raw_tok[q_idx : q_idx + 3]
        q_len = 3 if q3 in ("'''", '"""') else 1
        body = raw_tok[q_idx + q_len : -q_len]
        if "\x08" in body:
            return True
        if "r" in prefix:
            continue
        i = 0
        n = len(body)
        while i < n:
            if body[i] == "\\":
                if i + 1 < n and body[i + 1] == "b":
                    return True
                i += 2
            else:
                i += 1
    return not found_string


def _is_int_lit(expr: ast.expr, expected: int) -> bool:
    return isinstance(expr, ast.Constant) and type(expr.value) is int and expr.value == expected


def _is_neg1(expr: ast.expr) -> bool:
    return isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.USub) and _is_int_lit(expr.operand, 1)


def _sentinel_assign_kind(stmt: ast.stmt, var_name: str) -> str | None:
    if (
        isinstance(stmt, ast.Assign)
        and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], ast.Name)
        and stmt.targets[0].id == var_name
    ):
        val = stmt.value
        if isinstance(val, ast.Constant) and val.value is None:
            return "none"
        if _is_neg1(val):
            return "neg"
    return None


def _bool_flag_assign(stmt: ast.stmt) -> tuple[str, bool] | None:
    if (
        isinstance(stmt, ast.Assign)
        and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], ast.Name)
        and isinstance(stmt.value, ast.Constant)
        and type(stmt.value.value) is bool
    ):
        return stmt.targets[0].id, stmt.value.value
    return None


def _if_fd_guard(test: ast.expr) -> tuple[set[str], set[str], set[str], set[str]]:
    g_none: set[str] = set()
    g_neg: set[str] = set()
    g_not_flag: set[str] = set()
    g_pos_flag: set[str] = set()
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        for part in test.values:
            pn, pg, pnf, ppf = _if_fd_guard(part)
            g_none.update(pn)
            g_neg.update(pg)
            g_not_flag.update(pnf)
            g_pos_flag.update(ppf)
        return g_none, g_neg, g_not_flag, g_pos_flag
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) and isinstance(test.operand, ast.Name):
        g_not_flag.add(test.operand.id)
        return g_none, g_neg, g_not_flag, g_pos_flag
    if isinstance(test, ast.Name):
        g_pos_flag.add(test.id)
        return g_none, g_neg, g_not_flag, g_pos_flag
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and len(test.comparators) == 1:
        lhs, op, rhs = test.left, test.ops[0], test.comparators[0]
        if isinstance(op, ast.IsNot):
            if isinstance(lhs, ast.Name) and isinstance(rhs, ast.Constant) and rhs.value is None:
                g_none.add(lhs.id)
            elif isinstance(rhs, ast.Name) and isinstance(lhs, ast.Constant) and lhs.value is None:
                g_none.add(rhs.id)
        elif isinstance(op, (ast.Is, ast.Eq)):
            if isinstance(lhs, ast.Name) and isinstance(rhs, ast.Constant) and type(rhs.value) is bool:
                (g_pos_flag if rhs.value else g_not_flag).add(lhs.id)
            elif isinstance(rhs, ast.Name) and isinstance(lhs, ast.Constant) and type(lhs.value) is bool:
                (g_pos_flag if lhs.value else g_not_flag).add(rhs.id)
        elif isinstance(op, ast.GtE):
            if isinstance(lhs, ast.Name) and _is_int_lit(rhs, 0):
                g_neg.add(lhs.id)
        elif isinstance(op, ast.LtE):
            if isinstance(rhs, ast.Name) and _is_int_lit(lhs, 0):
                g_neg.add(rhs.id)
        elif isinstance(op, ast.NotEq):
            if isinstance(lhs, ast.Name) and _is_neg1(rhs):
                g_neg.add(lhs.id)
            elif isinstance(rhs, ast.Name) and _is_neg1(lhs):
                g_neg.add(rhs.id)
    return g_none, g_neg, g_not_flag, g_pos_flag


def _check_if_assert_compare(node: ast.AST, flow: _PythonFlowState) -> None:
    if isinstance(node, ast.If):
        if isinstance(node.test, ast.BoolOp) and isinstance(node.test.op, ast.Or):
            for val in node.test.values[1:]:
                if isinstance(val, ast.Constant) and isinstance(val.value, str) and len(val.value) > 0:
                    flow.add(
                        "if_or_nonempty_str_always_true",
                        "high",
                        node.lineno,
                        f"Always-truthy string literal {val.value!r} in `or` condition makes subsequent branches unreachable",
                        "isolated_hook_and_boundary_tests",
                    )
                    break

        if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            seen_conds: dict[str, tuple[int, list[ast.stmt], str | None]] = {}
            cur: ast.If | None = node
            while isinstance(cur, ast.If):
                has_stateful_call = any(
                    isinstance(sub, ast.Call)
                    and not (isinstance(sub.func, ast.Name) and sub.func.id in _PURE_CALL_NAMES)
                    for sub in _tree_walk.walk(cur.test)
                )
                if not has_stateful_call:
                    cond_dump = ast.dump(cur.test)
                    prev = seen_conds.get(cond_dump)
                    if prev is not None:
                        first_ln, first_body_stmts, first_body_dump = prev
                        if first_body_dump is None:
                            first_body_dump = ast.dump(ast.Module(body=first_body_stmts, type_ignores=[]))
                            seen_conds[cond_dump] = (first_ln, first_body_stmts, first_body_dump)
                        body_dump = ast.dump(ast.Module(body=cur.body, type_ignores=[]))
                        if body_dump != first_body_dump:
                            flow.add(
                                "duplicate_if_elif_condition",
                                "high",
                                cur.lineno,
                                f"Duplicate `elif` condition matching L{first_ln} with distinct branch body (unreachable code)",
                                "isolated_hook_and_boundary_tests",
                            )
                    else:
                        seen_conds[cond_dump] = (cur.lineno, cur.body, None)
                if len(cur.orelse) == 1 and isinstance(cur.orelse[0], ast.If):
                    cur = cur.orelse[0]
                else:
                    break

    if isinstance(node, ast.Assert):
        if isinstance(node.test, ast.Tuple) and len(node.test.elts) >= 2 and node.msg is None:
            flow.add(
                "assert_nonempty_tuple_always_true",
                "high",
                node.lineno,
                "Non-empty tuple assertion `assert (cond, msg)` is always truthy and never fails",
                "isolated_hook_and_boundary_tests",
            )

    if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn)):
        comp = node.comparators[0]
        if isinstance(comp, ast.Constant) and isinstance(comp.value, str) and len(comp.value) >= 2:
            lt = flow.line_text(node.lineno)
            if re.search(r"\b(?:not\s+)?in\s*\(\s*['\"][^'\"]+['\"]\s*\)", lt):
                flow.add(
                    "in_parenthesized_str_not_tuple",
                    "high",
                    node.lineno,
                    f"Membership check against parenthesized string ({comp.value!r}) performs substring match; add trailing comma for a tuple or use `==`",
                    "allowlist_and_constant_time",
                )


def _check_try_double_os_close(node: ast.Try, flow: _PythonFlowState) -> None:
    inner_closed: set[str] = set()
    cleared_after_close: dict[str, str] = {}
    bool_flag_after_close: dict[str, tuple[str, bool, int]] = {}
    for idx, st in enumerate(node.body):
        next_exits = idx + 1 < len(node.body) and isinstance(node.body[idx + 1], (ast.Return, ast.Break))
        if next_exits:
            continue
        if isinstance(st, ast.Expr):
            fd_nm = _is_os_close_call(st.value)
            if fd_nm is not None and idx + 1 < len(node.body):
                skind = _sentinel_assign_kind(node.body[idx + 1], fd_nm)
                bf = _bool_flag_assign(node.body[idx + 1])
                if skind is not None and fd_nm not in inner_closed:
                    if idx + 2 < len(node.body):
                        cleared_after_close[fd_nm] = skind
                elif bf is not None and fd_nm not in inner_closed:
                    if idx + 2 < len(node.body):
                        bool_flag_after_close[fd_nm] = (bf[0], bf[1], idx + 2)
                else:
                    inner_closed.add(fd_nm)
                    cleared_after_close.pop(fd_nm, None)
                    bool_flag_after_close.pop(fd_nm, None)
    if not (inner_closed or cleared_after_close or bool_flag_after_close):
        return
    # Verify any boolean flag is never reassigned/pattern-bound AFTER the close+flag pair
    for fd_nm, (flag_nm, _flag_val, after_idx) in list(bool_flag_after_close.items()):
        tail_mod = ast.Module(body=node.body[after_idx:], type_ignores=[])
        if flag_nm in _store_names(tail_mod):
            bool_flag_after_close.pop(fd_nm, None)
            inner_closed.add(fd_nm)
    for h in node.handlers:
        rebound_in_handler: set[str] = _store_names(h)
        if h.name:
            rebound_in_handler.add(h.name)
        close_counts_in_handler: dict[str, int] = {}
        for hsub in _tree_walk.walk(h):
            if isinstance(hsub, ast.ExceptHandler) and hsub.name:
                rebound_in_handler.add(hsub.name)
            c_fd = _is_os_close_call(hsub)
            if c_fd is not None:
                close_counts_in_handler[c_fd] = close_counts_in_handler.get(c_fd, 0) + 1

        def _single_flag_polarity(test: ast.expr) -> tuple[str | None, bool | None]:
            if isinstance(test, ast.Name):
                return test.id, True
            if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) and isinstance(test.operand, ast.Name):
                return test.operand.id, False
            if isinstance(test, ast.Compare) and len(test.ops) == 1 and len(test.comparators) == 1:
                lhs, op, rhs = test.left, test.ops[0], test.comparators[0]
                if isinstance(op, (ast.Is, ast.Eq)):
                    if isinstance(lhs, ast.Name) and isinstance(rhs, ast.Constant) and type(rhs.value) is bool:
                        return lhs.id, rhs.value
                    if isinstance(rhs, ast.Name) and isinstance(lhs, ast.Constant) and type(lhs.value) is bool:
                        return rhs.id, lhs.value
            return None, None

        def _walk_except_for_close(
            cur_node: ast.AST,
            g_none: set[str],
            g_neg: set[str],
            g_not_flag: set[str],
            g_pos_flag: set[str],
        ) -> None:
            if isinstance(cur_node, ast.If):
                # Condition itself executes before body/else guards take effect
                _walk_except_for_close(cur_node.test, g_none, g_neg, g_not_flag, g_pos_flag)
                add_none, add_neg, add_nf, add_pf = _if_fd_guard(cur_node.test)
                for b in cur_node.body:
                    _walk_except_for_close(b, g_none | add_none, g_neg | add_neg, g_not_flag | add_nf, g_pos_flag | add_pf)
                else_nf = set(g_not_flag)
                else_pf = set(g_pos_flag)
                sf_name, sf_pol = _single_flag_polarity(cur_node.test)
                if sf_name is not None and sf_pol is not None:
                    (else_nf if sf_pol else else_pf).add(sf_name)
                for o in cur_node.orelse:
                    _walk_except_for_close(o, g_none, g_neg, else_nf, else_pf)
                return
            fd_nm = _is_os_close_call(cur_node)
            if fd_nm is not None:
                bf_info = bool_flag_after_close.get(fd_nm)
                bool_guarded = (
                    bf_info is not None
                    and bf_info[0] not in rebound_in_handler
                    and (
                        (bf_info[1] is True and bf_info[0] in g_not_flag)
                        or (bf_info[1] is False and bf_info[0] in g_pos_flag)
                    )
                )
                is_guarded = (
                    fd_nm not in inner_closed
                    and fd_nm not in rebound_in_handler
                    and close_counts_in_handler.get(fd_nm, 0) == 1
                    and (
                        (cleared_after_close.get(fd_nm) == "none" and fd_nm in g_none)
                        or (cleared_after_close.get(fd_nm) == "neg" and fd_nm in g_neg)
                        or bool_guarded
                    )
                )
                if (fd_nm in inner_closed or fd_nm in cleared_after_close or fd_nm in bool_flag_after_close) and not is_guarded:
                    flow.add(
                        "double_os_close_in_except",
                        "high",
                        cur_node.lineno,
                        f"`os.close({fd_nm})` called both mid-try and in `except` handler (EBADF / CWE-675 FD-reuse risk)",
                        "atomic_persistence_and_fds",
                    )
            for child in _tree_walk.iter_child_nodes(cur_node):
                _walk_except_for_close(child, g_none, g_neg, g_not_flag, g_pos_flag)

        for hst in h.body:
            _walk_except_for_close(hst, set(), set(), set(), set())


def _check_for_and_bare_raise(node: ast.AST, flow: _PythonFlowState) -> None:
    if isinstance(node, ast.For):
        iter_name: str | None = None
        if isinstance(node.iter, ast.Name):
            iter_name = node.iter.id
        elif (
            isinstance(node.iter, ast.Call)
            and isinstance(node.iter.func, ast.Attribute)
            and node.iter.func.attr in ("keys", "items", "values")
            and isinstance(node.iter.func.value, ast.Name)
            and not node.iter.args
            and not node.iter.keywords
        ):
            iter_name = node.iter.func.value.id
        if iter_name is not None:
            mut_ln = _block_mutates_iter_without_exit(node.body, iter_name)
            if mut_ln is not None:
                flow.add(
                    "mutate_dict_during_iteration",
                    "critical",
                    mut_ln,
                    f"Mutates `{iter_name}` while iterating directly over it (L{node.lineno}); raises RuntimeError on dict/OrderedDict",
                    "isolated_hook_and_boundary_tests",
                )

    if (
        isinstance(node, ast.Raise)
        and node.exc is None
        and node.lineno not in flow.except_lines
        and node.lineno not in flow.except_helper_lines
        and node.lineno not in flow.unreachable_bare_raise_lines
        and node.lineno not in flow.sys_guarded_bare_raise_lines
    ):
        lt_raise = flow.line_text(node.lineno)
        if not re.search(r"#.*\b(?:misplaced-bare-raise|PLE0704|noqa)\b", lt_raise):
            flow.add(
                "bare_raise_outside_except",
                "high",
                node.lineno,
                "Bare `raise` outside an `except` block raises RuntimeError: No active exception to reraise",
                "isolated_hook_and_boundary_tests",
            )


def _check_call_regex_and_str(node: ast.Call, flow: _PythonFlowState) -> None:
    fn = node.func
    if (
        isinstance(fn, ast.Attribute)
        and isinstance(fn.value, ast.Name)
        and fn.value.id in ("re", "regex")
        and fn.attr in ("sub", "subn")
        and len(node.args) == 4
        and _is_re_flag_expr(node.args[3])
    ):
        flow.add(
            "re_sub_flags_as_count_bug",
            "high",
            node.lineno,
            f"`{fn.value.id}.{fn.attr}` passes regex flag as positional 4th arg (`count`), not `flags=`",
            "isolated_hook_and_boundary_tests",
        )

    if (
        isinstance(fn, ast.Attribute)
        and isinstance(fn.value, ast.Name)
        and fn.value.id in ("re", "regex")
        and fn.attr == "split"
        and len(node.args) == 3
        and _is_re_flag_expr(node.args[2])
    ):
        flow.add(
            "re_split_flags_as_maxsplit_bug",
            "high",
            node.lineno,
            f"`{fn.value.id}.split` passes regex flag as positional 3rd arg (`maxsplit`), not `flags=`",
            "isolated_hook_and_boundary_tests",
        )

    if (
        isinstance(fn, ast.Attribute)
        and isinstance(fn.value, ast.Name)
        and fn.value.id in ("re", "regex")
        and fn.attr in _RE_FUNCS
    ):
        pat_expr = node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg == "pattern"), None)
        if isinstance(pat_expr, ast.Constant) and isinstance(pat_expr.value, str):
            pat_val = pat_expr.value
            if "\x08" in pat_val and _has_unintended_regex_backspace(flow.src, pat_expr):
                flow.add(
                    "nonraw_regex_backspace_escape",
                    "high",
                    node.lineno,
                    "Non-raw string literal in regex contains `\\b` parsed as ASCII backspace `\\x08` instead of word boundary `r'\\b'`",
                    "isolated_hook_and_boundary_tests",
                )
            if _has_nested_quantifier_redos(pat_val) and not (
                fn.attr in _UNANCHORED_RE_FUNCS and _is_tailfree_single_atomic_group(pat_val)
            ):
                flow.add(
                    "redos_nested_quantifier",
                    "high",
                    node.lineno,
                    f"Regex pattern {pat_val[:60]!r} contains nested unbounded quantifiers (catastrophic backtracking / ReDoS CWE-1333)",
                    "safe_eval_and_parsers",
                )

    if (
        isinstance(fn, ast.Attribute)
        and fn.attr in ("lstrip", "rstrip")
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    ):
        arg_s = node.args[0].value
        if (
            len(arg_s) >= 4
            and sum(c.isalpha() for c in arg_s) >= 3
            and any(h in arg_s.lower() for h in _PATH_PREFIX_HINTS)
            and len(set(arg_s)) >= 4
        ):
            repl = "removeprefix" if fn.attr == "lstrip" else "removesuffix"
            flow.add(
                f"str_{fn.attr}_charset_bug",
                "high",
                node.lineno,
                f"`.{fn.attr}({arg_s!r})` strips any character in the set rather than the literal prefix/suffix; use `.{repl}({arg_s!r})`",
                "safe_archive_and_paths",
            )


def _check_call_tarfile_extract(node: ast.Call, flow: _PythonFlowState) -> bool:
    """Return True if this call was skipped as a local ZipFile handle (skipping subsequent checks)."""
    fn = node.func
    is_extractall_cand = (
        isinstance(fn, ast.Attribute)
        and fn.attr == "extractall"
        and (
            id(node) in flow.exact_tarfile_extractall_call_ids
            or (
                isinstance(fn.value, ast.Name)
                and (
                    fn.value.id in flow.tarfile_vars
                    or any(k in fn.value.id.lower() for k in ("tar", "tf", "archive"))
                )
            )
        )
    )
    is_scoped_extract_cand = (
        isinstance(fn, ast.Attribute)
        and fn.attr == "extract"
        and id(node) in flow.exact_tarfile_extract_call_ids
    )
    raw_pep706_attr = id(node) in flow.pep706_filtered_extract_call_ids
    has_pep706_attr_guard = raw_pep706_attr and flow.guard_trusted("data_filter_guard")
    if not ((is_extractall_cand or is_scoped_extract_cand) and not any(kw.arg == "filter" for kw in node.keywords) and not has_pep706_attr_guard):
        return False

    recv_name = fn.value.id if isinstance(fn.value, ast.Name) else None
    is_exact_tar = (
        is_scoped_extract_cand
        or id(node) in flow.exact_tarfile_extractall_call_ids
        or (recv_name is not None and recv_name in flow.tarfile_vars)
    )
    is_local_zipfile_var = False
    if recv_name is not None:
        for znode in _tree_walk.walk(flow.tree):
            if isinstance(znode, ast.With) and getattr(znode, "lineno", 0) <= node.lineno <= getattr(znode, "end_lineno", 0):
                for zitem in znode.items:
                    if (
                        isinstance(zitem.optional_vars, ast.Name)
                        and zitem.optional_vars.id == recv_name
                        and isinstance(zitem.context_expr, ast.Call)
                        and (
                            (isinstance(zitem.context_expr.func, ast.Attribute) and zitem.context_expr.func.attr == "ZipFile")
                            or (isinstance(zitem.context_expr.func, ast.Name) and zitem.context_expr.func.id == "ZipFile")
                        )
                    ):
                        is_local_zipfile_var = True
                        break
            if is_local_zipfile_var:
                break
    if is_local_zipfile_var:
        return True

    pre_window = "\n".join(flow.code_lines[max(0, node.lineno - 26) : max(0, node.lineno - 1)])
    helper_ast_valid = False
    if not flow.has_any_module_wildcard_import:
        for kw in node.keywords:
            if kw.arg == "members" and isinstance(kw.value, ast.Call) and isinstance(kw.value.func, ast.Name):
                hname = kw.value.func.id
                matching_helpers = [
                    st
                    for st in flow.tree.body
                    if isinstance(st, ast.FunctionDef) and st.name == hname and not st.decorator_list
                ]
                helper_locally_shadowed = False
                for fd in flow.func_defs:
                    if getattr(fd, "lineno", 0) <= node.lineno <= getattr(fd, "end_lineno", 0):
                        params = {
                            a.arg
                            for a in (
                                fd.args.posonlyargs
                                + fd.args.args
                                + fd.args.kwonlyargs
                                + ([fd.args.vararg] if fd.args.vararg else [])
                                + ([fd.args.kwarg] if fd.args.kwarg else [])
                            )
                        }
                        if hname in params:
                            helper_locally_shadowed = True
                            break
                        for sub in _iter_func_body_nodes(fd.body):
                            if isinstance(sub, ast.Name) and sub.id == hname and isinstance(sub.ctx, (ast.Store, ast.Del)):
                                helper_locally_shadowed = True
                                break
                            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and sub.name == hname:
                                helper_locally_shadowed = True
                                break
                        if helper_locally_shadowed:
                            break
                if len(matching_helpers) == 1 and hname not in flow.rebound_top_level_names and not helper_locally_shadowed:
                    hdef = matching_helpers[0]
                    h_call_attrs = {
                        sub.func.attr
                        for sub in _iter_func_body_nodes(hdef.body)
                        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                    }
                    if bool(h_call_attrs & {"is_relative_to", "commonpath"}) and bool(
                        h_call_attrs & {"isfile", "isreg", "issym", "islnk"}
                    ):
                        helper_ast_valid = True
                break

    raw_hand_guard = (
        "TarSafe" in pre_window
        or (
            ("is_absolute" in pre_window or "isabs" in pre_window or "commonpath" in pre_window or "is_relative_to" in pre_window or "_safe_" in pre_window)
            and ("isfile" in pre_window or "isreg" in pre_window or "issym" in pre_window or "islnk" in pre_window)
        )
        or helper_ast_valid
    )
    has_hand_guard = raw_hand_guard and flow.guard_trusted("hand_tar_guard")
    if not has_hand_guard and (
        is_exact_tar or "zip" not in flow.src[max(0, flow.src.find(flow.line_text(node.lineno)) - 200) : flow.src.find(flow.line_text(node.lineno)) + 50].lower()
    ):
        override_note = ""
        if raw_pep706_attr and not flow.guard_trusted("data_filter_guard"):
            override_note = " [guard disqualified: data_filter_guard]"
        elif raw_hand_guard and not has_hand_guard:
            override_note = " [guard disqualified: hand_tar_guard]"
        scar_id = "tarfile_extract_no_filter" if is_scoped_extract_cand else "tarfile_extractall_no_filter"
        call_label = "tarfile.extract()" if is_scoped_extract_cand else "tarfile.extractall()"
        flow.add(
            scar_id,
            "high",
            node.lineno,
            f"Unfiltered `{call_label}` without `filter='data'` or explicit member/symlink validation (CWE-22 TarSlip)" + override_note,
            "safe_archive_and_paths",
        )
    return False


def _check_call_yaml_load(node: ast.Call, flow: _PythonFlowState) -> None:
    fn = node.func
    scope_yaml_aliases = flow.call_scope_yaml_aliases.get(id(node), flow.yaml_module_aliases)
    scope_yaml_direct = flow.call_scope_yaml_direct.get(id(node), flow.yaml_direct_load_funcs)
    yaml_call_kind: str | None = None
    raw_safe_ruamel_call = False
    if (
        isinstance(fn, ast.Attribute)
        and isinstance(fn.value, ast.Name)
        and fn.attr in ("load", "unsafe_load")
        and (
            fn.value.id in scope_yaml_aliases
            or fn.value.id in flow.safe_ruamel_vars
            or fn.value.id in flow.unsafe_ruamel_vars
            or (fn.attr == "unsafe_load" and fn.value.id == "yaml")
        )
    ):
        yaml_call_kind = fn.attr
        raw_safe_ruamel_call = (
            fn.attr == "load"
            and fn.value.id in flow.safe_ruamel_vars
            and fn.value.id not in flow.call_scope_comp_bound.get(id(node), ())
        )
    elif isinstance(fn, ast.Name) and fn.id in scope_yaml_direct:
        yaml_call_kind = scope_yaml_direct[fn.id]

    if yaml_call_kind is None or (raw_safe_ruamel_call and flow.guard_trusted("ruamel_safe_yaml_guard")):
        return

    scope_safe = flow.call_scope_safe.get(id(node), flow.safe_yaml_loaders)
    scope_unsafe = flow.call_scope_unsafe.get(id(node), set())

    def _is_safe_loader_expr(expr: ast.AST) -> bool:
        if isinstance(expr, ast.IfExp):
            return _is_safe_loader_expr(expr.body) and _is_safe_loader_expr(expr.orelse)
        if isinstance(expr, ast.Call):
            if isinstance(expr.func, ast.Name):
                if expr.func.id == "getattr":
                    return flow.is_safe_loader_value(expr, scope_safe, yaml_aliases=scope_yaml_aliases)
                if expr.func.id in scope_unsafe:
                    return False
                return expr.func.id in flow.safe_yaml_loader_funcs
            return False
        if isinstance(expr, ast.Name) and expr.id in scope_unsafe:
            return False
        return flow.is_safe_loader_value(
            expr, scope_safe, allow_ext_suffix=True, yaml_aliases=scope_yaml_aliases
        )

    raw_noqa = yaml_call_kind != "unsafe_load" and any(
        ln in flow.noqa_s506_lines for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1)
    )
    has_safe_loader = raw_noqa and flow.guard_trusted("noqa_s506_guard")
    if yaml_call_kind != "unsafe_load":
        for kw in node.keywords:
            if kw.arg == "Loader" and _is_safe_loader_expr(kw.value):
                has_safe_loader = True
        if len(node.args) >= 2 and _is_safe_loader_expr(node.args[1]):
            has_safe_loader = True
    if not has_safe_loader:
        override_note = ""
        if yaml_call_kind != "unsafe_load" and raw_safe_ruamel_call and not flow.guard_trusted("ruamel_safe_yaml_guard"):
            override_note = " [guard disqualified: ruamel_safe_yaml_guard]"
        elif raw_noqa and not flow.guard_trusted("noqa_s506_guard"):
            override_note = " [guard disqualified: noqa_s506_guard]"
        flow.add(
            "unsafe_yaml_load",
            "critical",
            node.lineno,
            f"`yaml.{yaml_call_kind}()` called without SafeLoader/BaseLoader (arbitrary object deserialization CWE-502){override_note}",
            "safe_eval_and_parsers",
        )


def _is_path_mod_expr(
    expr: ast.AST,
    os_aliases: set[str],
    path_mod_aliases: set[str],
    shadowed: set[str],
) -> bool:
    """True only for verified, unshadowed `os.path`, `posixpath`, `ntpath`, or imported aliases."""
    if isinstance(expr, ast.Name) and expr.id in path_mod_aliases and expr.id not in shadowed:
        return True
    if (
        isinstance(expr, ast.Attribute)
        and expr.attr == "path"
        and isinstance(expr.value, ast.Name)
        and expr.value.id in os_aliases
        and expr.value.id not in shadowed
    ):
        return True
    return False


_DUNDER_FILE_REFLECT_NAMES: frozenset[str] = frozenset(
    {
        "__file__",
        "globals",
        "locals",
        "vars",
        "exec",
        "eval",
        "setattr",
        "delattr",
        "__setattr__",
        "__delattr__",
        "__getattribute__",
        "__getattr__",
        "__subclasses__",
        "modules",
        "__dict__",
        "__globals__",
        "f_globals",
        "f_locals",
        "_getframe",
        "_current_frames",
        "__builtins__",
        "builtins",
        "__import__",
        "import_module",
        "importlib",
        "inspect",
        "ctypes",
        "gc",
        "operator",
        "attrgetter",
        "methodcaller",
        "unittest",
        "mock",
        "patch",
        "monkeypatch",
        "__main__",
    }
)


def _is_dunder_file_tainted(tree: ast.AST) -> bool:
    """Fail-closed check for any static or reflective binding/mutation of ``__file__`` in the module."""
    safe_getattr_ids: set[int] = set()
    for n in _tree_walk.walk(tree):
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id == "getattr"
            and len(n.args) in (2, 3)
            and not n.keywords
            and not any(isinstance(a, ast.Starred) for a in n.args)
            and isinstance(n.args[1], ast.Constant)
            and isinstance(n.args[1].value, str)
            and n.args[1].value not in _DUNDER_FILE_REFLECT_NAMES
        ):
            safe_getattr_ids.add(id(n.func))
    for n in _tree_walk.walk(tree):
        if isinstance(n, ast.Name):
            if n.id == "__file__" and isinstance(n.ctx, (ast.Store, ast.Del)):
                return True
            if n.id == "getattr" and id(n) not in safe_getattr_ids:
                return True
            if n.id != "__file__" and n.id in _DUNDER_FILE_REFLECT_NAMES:
                return True
        elif isinstance(n, ast.Attribute):
            if n.attr == "__file__" and isinstance(n.ctx, (ast.Store, ast.Del)):
                return True
            if n.attr != "__file__" and n.attr in _DUNDER_FILE_REFLECT_NAMES:
                return True
        elif isinstance(n, ast.ImportFrom):
            if n.module and n.module.split(".", 1)[0] in _DUNDER_FILE_REFLECT_NAMES:
                return True
        elif isinstance(n, ast.keyword) and n.arg == "__file__":
            return True
        elif isinstance(n, ast.Constant):
            if isinstance(n.value, str) and "__file__" in n.value:
                return True
            if isinstance(n.value, bytes) and b"__file__" in n.value:
                return True
        elif isinstance(n, (ast.Global, ast.Nonlocal)) and "__file__" in n.names:
            return True
        elif isinstance(n, ast.arg) and n.arg == "__file__":
            return True
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == "__file__":
            return True
        elif isinstance(n, ast.ExceptHandler) and n.name == "__file__":
            return True
        elif isinstance(n, ast.alias):
            if n.name == "*" or n.name in _DUNDER_FILE_REFLECT_NAMES or (n.asname or n.name.split(".", 1)[0]) == "__file__":
                return True
        elif type(n).__name__ in ("MatchAs", "MatchStar", "MatchMapping", "TypeVar", "ParamSpec", "TypeVarTuple"):
            for attr in ("name", "rest"):
                if getattr(n, attr, None) == "__file__":
                    return True
        elif type(n).__name__ == "MatchClass":
            if any(a in _DUNDER_FILE_REFLECT_NAMES for a in getattr(n, "kwd_attrs", ())):
                return True
        elif type(n).__name__ == "TypeAlias":
            ta_name = getattr(n, "name", None)
            if isinstance(ta_name, ast.Name) and ta_name.id == "__file__":
                return True
    return False


def _is_lexical_norm_call(
    expr: ast.AST,
    os_aliases: set[str],
    path_mod_aliases: set[str],
    imported_norm_names: set[str],
    shadowed: set[str],
    *,
    dunder_file_tainted: bool = False,
) -> str | None:
    """Return 'abspath' or 'normpath' for verified, unshadowed os.path/posixpath/ntpath calls."""
    if not isinstance(expr, ast.Call):
        return None
    if (
        not dunder_file_tainted
        and len(expr.args) == 1
        and not expr.keywords
        and isinstance(expr.args[0], ast.Name)
        and expr.args[0].id == "__file__"
        and "__file__" not in shadowed
    ):
        return None
    fn = expr.func
    if isinstance(fn, ast.Attribute) and fn.attr in ("abspath", "normpath") and _is_path_mod_expr(
        fn.value, os_aliases, path_mod_aliases, shadowed
    ):
        return fn.attr
    if isinstance(fn, ast.Name) and fn.id in imported_norm_names and fn.id not in shadowed:
        return fn.id
    return None


def _is_nul_membership_on_var(node: ast.AST, var_name: str) -> bool:
    if not isinstance(node, ast.Compare) or len(node.ops) != 1 or len(node.comparators) != 1:
        return False
    if not isinstance(node.ops[0], (ast.In, ast.NotIn)):
        return False
    if not (isinstance(node.left, ast.Constant) and node.left.value == "\x00"):
        return False
    return isinstance(node.comparators[0], ast.Name) and node.comparators[0].id == var_name


def _is_nul_membership_on_filename_attr(node: ast.AST, var_name: str) -> bool:
    if not isinstance(node, ast.Compare) or len(node.ops) != 1 or len(node.comparators) != 1:
        return False
    if not isinstance(node.ops[0], (ast.In, ast.NotIn)):
        return False
    if not (isinstance(node.left, ast.Constant) and node.left.value == "\x00"):
        return False
    comp = node.comparators[0]
    return isinstance(comp, ast.Attribute) and comp.attr == "filename" and isinstance(comp.value, ast.Name) and comp.value.id == var_name


def _is_zipfile_ctor_call(
    expr: ast.AST,
    zip_mod_aliases: set[str],
    zip_cls_aliases: set[str],
    shadowed: set[str],
) -> bool:
    if not isinstance(expr, ast.Call):
        return False
    fn = expr.func
    if (
        isinstance(fn, ast.Attribute)
        and fn.attr == "ZipFile"
        and isinstance(fn.value, ast.Name)
        and fn.value.id in zip_mod_aliases
        and fn.value.id not in shadowed
    ):
        return True
    if isinstance(fn, ast.Name) and fn.id in zip_cls_aliases and fn.id not in shadowed:
        return True
    return False


def _is_zipfile_annotation(
    ann: ast.AST | None,
    zip_mod_aliases: set[str],
    zip_cls_aliases: set[str],
    shadowed: set[str],
) -> bool:
    if ann is None:
        return False
    if isinstance(ann, ast.Constant) and isinstance(ann.value, str):
        return ann.value.rsplit(".", 1)[-1] == "ZipFile"
    if isinstance(ann, ast.Name) and ann.id in zip_cls_aliases and ann.id not in shadowed:
        return True
    if (
        isinstance(ann, ast.Attribute)
        and ann.attr == "ZipFile"
        and isinstance(ann.value, ast.Name)
        and ann.value.id in zip_mod_aliases
        and ann.value.id not in shadowed
    ):
        return True
    return False


def _zip_iter_kind(
    it: ast.AST,
    zip_vars: set[str],
    zip_mod_aliases: set[str],
    zip_cls_aliases: set[str],
    shadowed: set[str],
) -> tuple[str | None, bool]:
    """Return ('namelist'|'infolist', via_enumerate) when iterating a proven ZipFile receiver."""
    via_enum = False
    if (
        isinstance(it, ast.Call)
        and isinstance(it.func, ast.Name)
        and it.func.id == "enumerate"
        and it.func.id not in shadowed
        and it.args
    ):
        it = it.args[0]
        via_enum = True

    def _is_zip_recv(recv: ast.AST) -> bool:
        if isinstance(recv, ast.Name) and recv.id in zip_vars:
            return True
        return _is_zipfile_ctor_call(recv, zip_mod_aliases, zip_cls_aliases, shadowed)

    if isinstance(it, ast.Call) and isinstance(it.func, ast.Attribute) and not it.args and not it.keywords:
        if it.func.attr == "namelist" and _is_zip_recv(it.func.value):
            return "namelist", via_enum
        if it.func.attr == "infolist" and _is_zip_recv(it.func.value):
            return "infolist", via_enum
    if isinstance(it, ast.Attribute) and it.attr == "filelist" and _is_zip_recv(it.value):
        return "infolist", via_enum
    return None, False


def _extract_loop_var(target: ast.AST, via_enum: bool) -> str | None:
    if not via_enum:
        return target.id if isinstance(target, ast.Name) else None
    if isinstance(target, (ast.Tuple, ast.List)) and len(target.elts) == 2 and isinstance(target.elts[1], ast.Name):
        return target.elts[1].id
    return None


def _store_names(node: ast.AST) -> set[str]:
    names = {
        sub.id
        for sub in _tree_walk.walk(node)
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, (ast.Store, ast.Del))
    }
    for sub in _tree_walk.walk(node):
        if type(sub).__name__ in ("MatchAs", "MatchStar", "MatchMapping"):
            for attr in ("name", "rest"):
                val = getattr(sub, attr, None)
                if isinstance(val, str):
                    names.add(val)
    return names


def _branch_always_terminates(body: list[ast.stmt]) -> bool:
    if not body:
        return False
    for st in body:
        if isinstance(st, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            return True
        if isinstance(st, ast.If) and st.orelse and _branch_always_terminates(st.body) and _branch_always_terminates(st.orelse):
            return True
    return False


def _check_path_and_zip_guards(flow: _PythonFlowState) -> None:
    """Detect symlink-before-`..` collapse (`realpath(abspath(...))`) and ZipInfo NUL truncation."""
    if not (getattr(flow, "_can_hit_realpath", True) or getattr(flow, "_can_hit_zip_nul", True)):
        return
    try_types: tuple[type, ...] = (ast.Try, getattr(ast, "TryStar")) if hasattr(ast, "TryStar") else (ast.Try,)
    _dunder_tainted_cache: list[bool] = []

    def _get_dunder_file_tainted() -> bool:
        if not _dunder_tainted_cache:
            _dunder_tainted_cache.append(_is_dunder_file_tainted(flow.tree))
        return _dunder_tainted_cache[0]

    def _collect_scope_bindings(
        stmts: list[ast.stmt],
    ) -> tuple[set[str], set[str], set[str], set[str], set[str], set[str], set[str], set[str], set[str]]:
        os_a: set[str] = set()
        path_a: set[str] = set()
        rp_a: set[str] = set()
        norm_a: set[str] = set()
        plib_a: set[str] = set()
        pcls_a: set[str] = set()
        zip_a: set[str] = set()
        zcls_a: set[str] = set()
        non_import_bound: set[str] = set()

        for node in _iter_func_body_nodes(stmts):
            if isinstance(node, ast.Import):
                for al in node.names:
                    if al.name == "os":
                        os_a.add(al.asname or "os")
                    elif al.name == "os.path":
                        if al.asname:
                            path_a.add(al.asname)
                        else:
                            os_a.add("os")
                    elif al.name in ("posixpath", "ntpath"):
                        path_a.add(al.asname or al.name)
                    elif al.name == "pathlib":
                        plib_a.add(al.asname or "pathlib")
                    elif al.name == "zipfile":
                        zip_a.add(al.asname or "zipfile")
                    else:
                        non_import_bound.add(al.asname or al.name.split(".", 1)[0])
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                if node.module == "os":
                    for al in node.names:
                        if al.name == "path":
                            path_a.add(al.asname or "path")
                        else:
                            non_import_bound.add(al.asname or al.name)
                elif node.module in ("os.path", "posixpath", "ntpath"):
                    for al in node.names:
                        bound = al.asname or al.name
                        if al.name == "realpath":
                            rp_a.add(bound)
                        elif al.name in ("abspath", "normpath"):
                            norm_a.add(bound)
                        else:
                            non_import_bound.add(bound)
                elif node.module == "pathlib":
                    for al in node.names:
                        bound = al.asname or al.name
                        if al.name in ("Path", "PosixPath", "WindowsPath"):
                            pcls_a.add(bound)
                        else:
                            non_import_bound.add(bound)
                elif node.module == "zipfile":
                    for al in node.names:
                        bound = al.asname or al.name
                        if al.name == "ZipFile":
                            zcls_a.add(bound)
                        else:
                            non_import_bound.add(bound)
                else:
                    for al in node.names:
                        non_import_bound.add(al.asname or al.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                non_import_bound.add(node.name)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    non_import_bound.update(_store_names(t))
            elif isinstance(node, ast.AnnAssign):
                non_import_bound.update(_store_names(node.target))
            elif isinstance(node, ast.AugAssign):
                non_import_bound.update(_store_names(node.target))
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                non_import_bound.update(_store_names(node.target))
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                for wi in node.items:
                    if wi.optional_vars is not None:
                        non_import_bound.update(_store_names(wi.optional_vars))
            elif isinstance(node, ast.ExceptHandler) and node.name:
                non_import_bound.add(node.name)
            elif isinstance(node, ast.NamedExpr):
                non_import_bound.update(_store_names(node.target))
            elif isinstance(node, ast.Delete):
                for t in node.targets:
                    non_import_bound.update(_store_names(t))
            elif hasattr(node, "cases"):
                for mc in getattr(node, "cases", []):
                    non_import_bound.update(_store_names(mc.pattern))
        return os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, non_import_bound

    def _emit_zip_nul_in_expr(expr: ast.AST, zkind: str, loop_var: str) -> None:
        """Walk `expr` for raw NUL checks on `loop_var`, respecting nested lambda/comp shadowing."""
        if isinstance(expr, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return
        if isinstance(expr, ast.Lambda):
            l_params = {
                a.arg
                for a in (
                    expr.args.posonlyargs
                    + expr.args.args
                    + expr.args.kwonlyargs
                    + ([expr.args.vararg] if expr.args.vararg else [])
                    + ([expr.args.kwarg] if expr.args.kwarg else [])
                )
            }
            for d in expr.args.defaults:
                _emit_zip_nul_in_expr(d, zkind, loop_var)
            for d in expr.args.kw_defaults:
                if d is not None:
                    _emit_zip_nul_in_expr(d, zkind, loop_var)
            if loop_var not in l_params:
                _emit_zip_nul_in_expr(expr.body, zkind, loop_var)
            return
        if isinstance(expr, (ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp)):
            shadowed = False
            for gen in expr.generators:
                if not shadowed:
                    _emit_zip_nul_in_expr(gen.iter, zkind, loop_var)
                if loop_var in _store_names(gen.target):
                    shadowed = True
                if not shadowed:
                    for if_e in gen.ifs:
                        _emit_zip_nul_in_expr(if_e, zkind, loop_var)
            if not shadowed:
                if isinstance(expr, ast.DictComp):
                    _emit_zip_nul_in_expr(expr.key, zkind, loop_var)
                    _emit_zip_nul_in_expr(expr.value, zkind, loop_var)
                else:
                    _emit_zip_nul_in_expr(expr.elt, zkind, loop_var)
            return
        if zkind == "namelist" and _is_nul_membership_on_var(expr, loop_var):
            flow.add(
                "zipfile_nul_check_on_truncated_filename",
                "high",
                expr.lineno,
                "NUL-byte check inspects `namelist()` (`ZipInfo.filename`), which Python's `zipfile` truncates at the first `\\x00`; iterate `infolist()` and check `info.orig_filename` instead",
                "safe_archive_and_paths",
            )
            return
        if zkind == "infolist" and _is_nul_membership_on_filename_attr(expr, loop_var):
            flow.add(
                "zipfile_nul_check_on_truncated_filename",
                "high",
                expr.lineno,
                "NUL-byte check inspects `ZipInfo.filename`, which Python's `zipfile` truncates at the first `\\x00`; check `info.orig_filename` instead",
                "safe_archive_and_paths",
            )
            return
        for ch in _tree_walk.iter_child_nodes(expr):
            _emit_zip_nul_in_expr(ch, zkind, loop_var)

    def _scan_loop_body_before_rebind(body: list[ast.stmt], zkind: str, loop_var: str) -> bool:
        """Scan statements in execution order until `loop_var` is rebound on a fallthrough path."""
        for st in body:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if st.name == loop_var:
                    return True
                continue
            if isinstance(st, ast.If):
                _emit_zip_nul_in_expr(st.test, zkind, loop_var)
                if loop_var in _store_names(st.test):
                    return True
                b_reb = _scan_loop_body_before_rebind(st.body, zkind, loop_var)
                o_reb = _scan_loop_body_before_rebind(st.orelse, zkind, loop_var)
                b_falls = not _branch_always_terminates(st.body)
                o_falls = not _branch_always_terminates(st.orelse)
                if (b_reb and b_falls) or (o_reb and o_falls):
                    return True
                continue
            if isinstance(st, (ast.With, ast.AsyncWith)):
                for wi in st.items:
                    _emit_zip_nul_in_expr(wi.context_expr, zkind, loop_var)
                    if wi.optional_vars is not None and loop_var in _store_names(wi.optional_vars):
                        return True
                if _scan_loop_body_before_rebind(st.body, zkind, loop_var) and not _branch_always_terminates(st.body):
                    return True
                continue
            if hasattr(st, "cases"):
                _emit_zip_nul_in_expr(getattr(st, "subject"), zkind, loop_var)
                any_case_rebound = False
                for mc in getattr(st, "cases", []):
                    if loop_var in _store_names(mc.pattern):
                        if not _branch_always_terminates(mc.body):
                            any_case_rebound = True
                        continue
                    if mc.guard is not None:
                        _emit_zip_nul_in_expr(mc.guard, zkind, loop_var)
                    c_reb = _scan_loop_body_before_rebind(mc.body, zkind, loop_var)
                    if c_reb and not _branch_always_terminates(mc.body):
                        any_case_rebound = True
                if any_case_rebound:
                    return True
                continue
            if isinstance(st, try_types):
                b_reb = _scan_loop_body_before_rebind(st.body, zkind, loop_var)
                any_prior_store = (
                    any(
                        loop_var in _store_names(sub)
                        for part in (st.body, st.orelse, *[h.body for h in st.handlers])
                        for sub in _iter_func_body_nodes(part)
                    )
                    or any(
                        h.name == loop_var or (h.type is not None and loop_var in _store_names(h.type))
                        for h in st.handlers
                    )
                )
                f_any_store = any(
                    loop_var in _store_names(sub) for sub in _iter_func_body_nodes(st.finalbody)
                ) and not _branch_always_terminates(st.finalbody)
                if b_reb:
                    return True
                h_reb = False
                for h in st.handlers:
                    if h.name == loop_var:
                        if not _branch_always_terminates(h.body):
                            h_reb = True
                        continue
                    if h.type is not None and loop_var in _store_names(h.type):
                        if not _branch_always_terminates(h.body):
                            h_reb = True
                        continue
                    if _scan_loop_body_before_rebind(h.body, zkind, loop_var) and not _branch_always_terminates(h.body):
                        h_reb = True
                o_reb = _scan_loop_body_before_rebind(st.orelse, zkind, loop_var) and not _branch_always_terminates(st.orelse)
                f_reb = f_any_store
                if not any_prior_store:
                    f_reb = (_scan_loop_body_before_rebind(st.finalbody, zkind, loop_var) and not _branch_always_terminates(st.finalbody)) or f_any_store
                if h_reb or o_reb or f_reb:
                    return True
                continue
            if isinstance(st, (ast.For, ast.AsyncFor)):
                _emit_zip_nul_in_expr(st.iter, zkind, loop_var)
                if loop_var in _store_names(st.target):
                    return True
                b_reb = _scan_loop_body_before_rebind(st.body, zkind, loop_var)
                o_reb = _scan_loop_body_before_rebind(st.orelse, zkind, loop_var)
                if b_reb or (o_reb and not _branch_always_terminates(st.orelse)):
                    return True
                continue
            if isinstance(st, ast.While):
                _emit_zip_nul_in_expr(st.test, zkind, loop_var)
                b_reb = _scan_loop_body_before_rebind(st.body, zkind, loop_var)
                o_reb = _scan_loop_body_before_rebind(st.orelse, zkind, loop_var)
                if b_reb or (o_reb and not _branch_always_terminates(st.orelse)):
                    return True
                continue
            if isinstance(st, ast.Assign):
                _emit_zip_nul_in_expr(st.value, zkind, loop_var)
                if any(loop_var in _store_names(t) for t in st.targets):
                    return True
                continue
            if isinstance(st, ast.AnnAssign):
                if st.value is not None:
                    _emit_zip_nul_in_expr(st.value, zkind, loop_var)
                if loop_var in _store_names(st.target):
                    return True
                continue
            if isinstance(st, ast.AugAssign):
                _emit_zip_nul_in_expr(st.value, zkind, loop_var)
                if loop_var in _store_names(st.target):
                    return True
                continue
            if isinstance(st, ast.Delete):
                if any(loop_var in _store_names(t) for t in st.targets):
                    return True
                continue
            _emit_zip_nul_in_expr(st, zkind, loop_var)
            if loop_var in _store_names(st):
                return True
        return False

    def _scan_expr_with_shadow(
        node: ast.AST,
        os_a: set[str],
        path_a: set[str],
        rp_a: set[str],
        norm_a: set[str],
        plib_a: set[str],
        pcls_a: set[str],
        zip_a: set[str],
        zcls_a: set[str],
        zip_vars: set[str],
        shadow: set[str],
        in_class_body: bool = False,
        enclosing_env: tuple[
            set[str], set[str], set[str], set[str], set[str], set[str], set[str], set[str], set[str], set[str]
        ]
        | None = None,
    ) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return
        if isinstance(node, ast.Lambda):
            l_params = {
                a.arg
                for a in (
                    node.args.posonlyargs
                    + node.args.args
                    + node.args.kwonlyargs
                    + ([node.args.vararg] if node.args.vararg else [])
                    + ([node.args.kwarg] if node.args.kwarg else [])
                )
            }
            for d in node.args.defaults:
                _scan_expr_with_shadow(
                    d, os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, zip_vars, shadow, in_class_body, enclosing_env
                )
            for d in node.args.kw_defaults:
                if d is not None:
                    _scan_expr_with_shadow(
                        d, os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, zip_vars, shadow, in_class_body, enclosing_env
                    )
            if in_class_body and enclosing_env is not None:
                e_os, e_path, e_rp, e_norm, e_plib, e_pcls, e_zip, e_zcls, e_zvars, e_shad = enclosing_env
            else:
                e_os, e_path, e_rp, e_norm, e_plib, e_pcls, e_zip, e_zcls, e_zvars, e_shad = (
                    os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, zip_vars, shadow
                )
            _scan_expr_with_shadow(
                node.body, e_os, e_path, e_rp, e_norm, e_plib, e_pcls, e_zip, e_zcls, e_zvars - l_params, e_shad | l_params, False, None
            )
            return
        if isinstance(node, (ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp)):
            if in_class_body and enclosing_env is not None:
                e_os, e_path, e_rp, e_norm, e_plib, e_pcls, e_zip, e_zcls, e_zvars, e_shad = enclosing_env
            else:
                e_os, e_path, e_rp, e_norm, e_plib, e_pcls, e_zip, e_zcls, e_zvars, e_shad = (
                    os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, zip_vars, shadow
                )
            cur_shadow = set(e_shad)
            cur_zvars = set(e_zvars)
            active_zip_gens: list[tuple[int, str, str]] = []
            for gi, gen in enumerate(node.generators):
                if gi == 0 and in_class_body:
                    _scan_expr_with_shadow(
                        gen.iter, os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, zip_vars, shadow, True, enclosing_env
                    )
                    zkind, via_enum = _zip_iter_kind(gen.iter, zip_vars, zip_a, zcls_a, shadow)
                else:
                    _scan_expr_with_shadow(
                        gen.iter, e_os, e_path, e_rp, e_norm, e_plib, e_pcls, e_zip, e_zcls, cur_zvars, cur_shadow, False, None
                    )
                    zkind, via_enum = _zip_iter_kind(gen.iter, cur_zvars, e_zip, e_zcls, cur_shadow)
                for _, az_kind, az_var in active_zip_gens:
                    _emit_zip_nul_in_expr(gen.iter, az_kind, az_var)
                loop_var = _extract_loop_var(gen.target, via_enum) if zkind else None
                tgt_names = _store_names(gen.target)
                cur_shadow |= tgt_names
                cur_zvars -= tgt_names
                active_zip_gens = [az for az in active_zip_gens if az[2] not in tgt_names]
                if zkind and loop_var is not None:
                    active_zip_gens.append((gi, zkind, loop_var))
                for if_e in gen.ifs:
                    _scan_expr_with_shadow(
                        if_e, e_os, e_path, e_rp, e_norm, e_plib, e_pcls, e_zip, e_zcls, cur_zvars, cur_shadow, False, None
                    )
                    for _, az_kind, az_var in active_zip_gens:
                        _emit_zip_nul_in_expr(if_e, az_kind, az_var)
            elt_nodes = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
            for en in elt_nodes:
                _scan_expr_with_shadow(
                    en, e_os, e_path, e_rp, e_norm, e_plib, e_pcls, e_zip, e_zcls, cur_zvars, cur_shadow, False, None
                )
                for _, az_kind, az_var in active_zip_gens:
                    _emit_zip_nul_in_expr(en, az_kind, az_var)
            return
        if isinstance(node, ast.Call):
            fn = node.func
            is_realpath = (
                (isinstance(fn, ast.Attribute) and fn.attr == "realpath" and _is_path_mod_expr(fn.value, os_a, path_a, shadow))
                or (isinstance(fn, ast.Name) and fn.id in rp_a and fn.id not in shadow)
            )
            if is_realpath and node.args:
                arg0 = node.args[0]
                tainted = in_class_body or (
                    isinstance(arg0, ast.Call)
                    and len(arg0.args) == 1
                    and not arg0.keywords
                    and isinstance(arg0.args[0], ast.Name)
                    and arg0.args[0].id == "__file__"
                    and _get_dunder_file_tainted()
                )
                inner_kind = _is_lexical_norm_call(
                    arg0, os_a, path_a, norm_a, shadow, dunder_file_tainted=tainted
                )
                if inner_kind is not None:
                    flow.add(
                        "realpath_wraps_abspath_or_normpath",
                        "high",
                        node.lineno,
                        f"`realpath()` wraps `{inner_kind}()`, collapsing `..` lexically before symlinks are resolved on POSIX (symlink escape bypass); call `os.path.realpath(path)` directly",
                        "safe_archive_and_paths",
                    )
            if isinstance(fn, ast.Attribute) and fn.attr == "resolve" and isinstance(fn.value, ast.Call):
                ctor = fn.value.func
                is_path_ctor = (
                    (isinstance(ctor, ast.Name) and ctor.id in pcls_a and ctor.id not in shadow)
                    or (
                        isinstance(ctor, ast.Attribute)
                        and ctor.attr in ("Path", "PosixPath", "WindowsPath")
                        and isinstance(ctor.value, ast.Name)
                        and ctor.value.id in plib_a
                        and ctor.value.id not in shadow
                    )
                )
                if is_path_ctor and fn.value.args:
                    arg0 = fn.value.args[0]
                    tainted = in_class_body or (
                        isinstance(arg0, ast.Call)
                        and len(arg0.args) == 1
                        and not arg0.keywords
                        and isinstance(arg0.args[0], ast.Name)
                        and arg0.args[0].id == "__file__"
                        and _get_dunder_file_tainted()
                    )
                    inner_kind = _is_lexical_norm_call(
                        arg0, os_a, path_a, norm_a, shadow, dunder_file_tainted=tainted
                    )
                    if inner_kind is not None:
                        flow.add(
                            "realpath_wraps_abspath_or_normpath",
                            "high",
                            node.lineno,
                            f"`Path(...).resolve()` wraps `{inner_kind}()`, collapsing `..` lexically before symlinks are resolved on POSIX; call `Path(path).resolve()` directly",
                            "safe_archive_and_paths",
                        )
        if isinstance(node, ast.For):
            zkind, via_enum = _zip_iter_kind(node.iter, zip_vars, zip_a, zcls_a, shadow)
            loop_var = _extract_loop_var(node.target, via_enum) if zkind else None
            if zkind and loop_var is not None:
                _scan_loop_body_before_rebind(node.body, zkind, loop_var)
        for ch in _tree_walk.iter_child_nodes(node):
            _scan_expr_with_shadow(
                ch, os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, zip_vars, shadow, in_class_body, enclosing_env
            )

    def _scan_scope(
        stmts: list[ast.stmt],
        *,
        param_names: set[str],
        annotated_zip_vars: set[str],
        inherited_os: set[str],
        inherited_path: set[str],
        inherited_rp: set[str],
        inherited_norm: set[str],
        inherited_plib: set[str],
        inherited_pcls: set[str],
        inherited_zip: set[str],
        inherited_zcls: set[str],
        inherited_shadow: set[str],
        is_class_scope: bool = False,
    ) -> None:
        (
            loc_os,
            loc_path,
            loc_rp,
            loc_norm,
            loc_plib,
            loc_pcls,
            loc_zip,
            loc_zcls,
            loc_non_imp,
        ) = _collect_scope_bindings(stmts)
        loc_imp_all = loc_os | loc_path | loc_rp | loc_norm | loc_plib | loc_pcls | loc_zip | loc_zcls

        os_a = set(inherited_os) | loc_os
        path_a = set(inherited_path) | loc_path
        rp_a = set(inherited_rp) | loc_rp
        norm_a = set(inherited_norm) | loc_norm
        plib_a = set(inherited_plib) | loc_plib
        pcls_a = set(inherited_pcls) | loc_pcls
        zip_a = set(inherited_zip) | loc_zip
        zcls_a = set(inherited_zcls) | loc_zcls
        shadow = (set(inherited_shadow) - loc_imp_all) | set(param_names) | loc_non_imp

        # Collect proven ZipFile handles in this scope (fail-closed if rebound by any For/With/Assign/Except/NamedExpr/Match)
        zip_vars: set[str] = set(annotated_zip_vars)
        non_zip_assigned: set[str] = set()
        for node in _iter_func_body_nodes(stmts):
            if isinstance(node, (ast.With, ast.AsyncWith)):
                for wi in node.items:
                    if isinstance(wi.optional_vars, ast.Name):
                        if _is_zipfile_ctor_call(wi.context_expr, zip_a, zcls_a, shadow):
                            zip_vars.add(wi.optional_vars.id)
                        else:
                            non_zip_assigned.add(wi.optional_vars.id)
                    elif wi.optional_vars is not None:
                        non_zip_assigned.update(_store_names(wi.optional_vars))
            elif isinstance(node, ast.Assign):
                if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    nm = node.targets[0].id
                    if _is_zipfile_ctor_call(node.value, zip_a, zcls_a, shadow):
                        zip_vars.add(nm)
                    else:
                        non_zip_assigned.add(nm)
                else:
                    for t in node.targets:
                        non_zip_assigned.update(_store_names(t))
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                nm = node.target.id
                if (
                    (node.value is not None and _is_zipfile_ctor_call(node.value, zip_a, zcls_a, shadow))
                    or _is_zipfile_annotation(node.annotation, zip_a, zcls_a, shadow)
                ):
                    zip_vars.add(nm)
                elif node.value is not None:
                    non_zip_assigned.add(nm)
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                non_zip_assigned.update(_store_names(node.target))
            elif isinstance(node, ast.ExceptHandler) and node.name:
                non_zip_assigned.add(node.name)
            elif isinstance(node, ast.NamedExpr):
                non_zip_assigned.update(_store_names(node.target))
            elif isinstance(node, ast.Delete):
                for t in node.targets:
                    non_zip_assigned.update(_store_names(t))
            elif hasattr(node, "cases"):
                for mc in getattr(node, "cases", []):
                    non_zip_assigned.update(_store_names(mc.pattern))
        zip_vars -= non_zip_assigned

        # In Python, class-body bindings do NOT enclose methods, lambdas, or comprehension bodies
        child_os = inherited_os if is_class_scope else os_a
        child_path = inherited_path if is_class_scope else path_a
        child_rp = inherited_rp if is_class_scope else rp_a
        child_norm = inherited_norm if is_class_scope else norm_a
        child_plib = inherited_plib if is_class_scope else plib_a
        child_pcls = inherited_pcls if is_class_scope else pcls_a
        child_zip = inherited_zip if is_class_scope else zip_a
        child_zcls = inherited_zcls if is_class_scope else zcls_a
        child_shadow = inherited_shadow if is_class_scope else shadow
        class_enclosing_env = (
            (child_os, child_path, child_rp, child_norm, child_plib, child_pcls, child_zip, child_zcls, set(), child_shadow)
            if is_class_scope
            else None
        )

        for st in stmts:
            if not isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                _scan_expr_with_shadow(
                    st, os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, zip_vars, shadow, is_class_scope, class_enclosing_env
                )

        # Recurse into ALL nested defs/classes inside this scope (including conditional `if enabled: def f():`)
        scope_stack: list[ast.stmt] = list(stmts)
        nested_defs: list[ast.stmt] = []
        while scope_stack:
            st = scope_stack.pop(0)
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                nested_defs.append(st)
                continue
            for attr in ("body", "orelse", "finalbody"):
                child_body = getattr(st, attr, None)
                if isinstance(child_body, list):
                    scope_stack.extend(child_body)
            if isinstance(st, try_types):
                for h in st.handlers:
                    scope_stack.extend(h.body)
            if hasattr(st, "cases"):
                for mc in getattr(st, "cases", []):
                    scope_stack.extend(mc.body)

        for sub in nested_defs:
            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                all_args = (
                    sub.args.posonlyargs
                    + sub.args.args
                    + sub.args.kwonlyargs
                    + ([sub.args.vararg] if sub.args.vararg else [])
                    + ([sub.args.kwarg] if sub.args.kwarg else [])
                )
                for hdr_expr in (
                    list(sub.decorator_list)
                    + list(sub.args.defaults)
                    + [d for d in sub.args.kw_defaults if d is not None]
                    + [a.annotation for a in all_args if a.annotation is not None]
                    + ([sub.returns] if sub.returns is not None else [])
                ):
                    _scan_expr_with_shadow(
                        hdr_expr, os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, zip_vars, shadow, is_class_scope, class_enclosing_env
                    )
                pnames = {a.arg for a in all_args}
                azips = {
                    a.arg
                    for a in all_args
                    if _is_zipfile_annotation(a.annotation, child_zip, child_zcls, child_shadow)
                }
                _scan_scope(
                    sub.body,
                    param_names=pnames,
                    annotated_zip_vars=azips,
                    inherited_os=child_os,
                    inherited_path=child_path,
                    inherited_rp=child_rp,
                    inherited_norm=child_norm,
                    inherited_plib=child_plib,
                    inherited_pcls=child_pcls,
                    inherited_zip=child_zip,
                    inherited_zcls=child_zcls,
                    inherited_shadow=child_shadow,
                )
            elif isinstance(sub, ast.ClassDef):
                for hdr_expr in (
                    list(sub.decorator_list)
                    + list(sub.bases)
                    + [kw.value for kw in sub.keywords]
                ):
                    _scan_expr_with_shadow(
                        hdr_expr, os_a, path_a, rp_a, norm_a, plib_a, pcls_a, zip_a, zcls_a, zip_vars, shadow, is_class_scope, class_enclosing_env
                    )
                _scan_scope(
                    sub.body,
                    param_names=set(),
                    annotated_zip_vars=set(),
                    inherited_os=child_os,
                    inherited_path=child_path,
                    inherited_rp=child_rp,
                    inherited_norm=child_norm,
                    inherited_plib=child_plib,
                    inherited_pcls=child_pcls,
                    inherited_zip=child_zip,
                    inherited_zcls=child_zcls,
                    inherited_shadow=child_shadow,
                    is_class_scope=True,
                )

    _scan_scope(
        flow.tree.body,
        param_names=set(),
        annotated_zip_vars=set(),
        inherited_os=set(),
        inherited_path=set(),
        inherited_rp=set(),
        inherited_norm=set(),
        inherited_plib=set(),
        inherited_pcls=set(),
        inherited_zip=set(),
        inherited_zcls=set(),
        inherited_shadow=set(),
    )


def emit_ast_defects(flow: _PythonFlowState) -> list[dict[str, Any]]:
    _check_path_and_zip_guards(flow)
    nodes = flow._emit_candidates if flow._emit_candidates is not None else _tree_walk.walk(flow.tree)
    need_tar = getattr(flow, "_needs_tarfile_check", True)
    need_yaml = getattr(flow, "_needs_yaml_flow", True)
    _If = ast.If
    _Assert = ast.Assert
    _Compare = ast.Compare
    _Try = ast.Try
    _For = ast.For
    _Raise = ast.Raise
    _Call = ast.Call
    for node in nodes:
        nt = type(node)
        if nt is _Call:
            _check_call_regex_and_str(node, flow)
            if need_tar and _check_call_tarfile_extract(node, flow):
                continue
            if need_yaml:
                _check_call_yaml_load(node, flow)
        elif nt is _If or nt is _Assert or nt is _Compare:
            _check_if_assert_compare(node, flow)
        elif nt is _For or nt is _Raise:
            _check_for_and_bare_raise(node, flow)
        elif nt is _Try:
            _check_try_double_os_close(node, flow)

    seen: set[tuple[str, str, int]] = set()
    uniq: list[dict[str, Any]] = []
    for item in flow.findings:
        key = (item["scar_type"], item["file"], item["line"])
        if key not in seen:
            seen.add(key)
            uniq.append(item)
    return uniq
