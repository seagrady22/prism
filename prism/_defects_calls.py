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


def _if_fd_guard(test: ast.expr) -> tuple[set[str], set[str]]:
    g_none: set[str] = set()
    g_neg: set[str] = set()
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        for part in test.values:
            pn, pg = _if_fd_guard(part)
            g_none.update(pn)
            g_neg.update(pg)
        return g_none, g_neg
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and len(test.comparators) == 1:
        lhs, op, rhs = test.left, test.ops[0], test.comparators[0]
        if isinstance(op, ast.IsNot):
            if isinstance(lhs, ast.Name) and isinstance(rhs, ast.Constant) and rhs.value is None:
                g_none.add(lhs.id)
            elif isinstance(rhs, ast.Name) and isinstance(lhs, ast.Constant) and lhs.value is None:
                g_none.add(rhs.id)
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
    return g_none, g_neg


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

        seen_conds: dict[str, tuple[int, str]] = {}
        cur: ast.If | None = node
        while isinstance(cur, ast.If):
            has_stateful_call = any(
                isinstance(sub, ast.Call)
                and not (isinstance(sub.func, ast.Name) and sub.func.id in _PURE_CALL_NAMES)
                for sub in _tree_walk.walk(cur.test)
            )
            cond_dump = ast.dump(cur.test)
            body_dump = ast.dump(ast.Module(body=cur.body, type_ignores=[]))
            if not has_stateful_call and cond_dump in seen_conds:
                first_ln, first_body = seen_conds[cond_dump]
                if body_dump != first_body:
                    flow.add(
                        "duplicate_if_elif_condition",
                        "high",
                        cur.lineno,
                        f"Duplicate `elif` condition matching L{first_ln} with distinct branch body (unreachable code)",
                        "isolated_hook_and_boundary_tests",
                    )
            elif not has_stateful_call:
                seen_conds[cond_dump] = (cur.lineno, body_dump)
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
    for idx, st in enumerate(node.body):
        next_exits = idx + 1 < len(node.body) and isinstance(node.body[idx + 1], (ast.Return, ast.Break))
        if next_exits:
            continue
        if isinstance(st, ast.Expr):
            fd_nm = _is_os_close_call(st.value)
            if fd_nm is not None and idx + 1 < len(node.body):
                skind = _sentinel_assign_kind(node.body[idx + 1], fd_nm)
                if skind is not None and fd_nm not in inner_closed:
                    if idx + 2 < len(node.body):
                        cleared_after_close[fd_nm] = skind
                else:
                    inner_closed.add(fd_nm)
                    cleared_after_close.pop(fd_nm, None)
    if not (inner_closed or cleared_after_close):
        return
    for h in node.handlers:
        rebound_in_handler: set[str] = set()
        close_counts_in_handler: dict[str, int] = {}
        for hsub in _tree_walk.walk(h):
            if isinstance(hsub, ast.Name) and isinstance(hsub.ctx, ast.Store):
                rebound_in_handler.add(hsub.id)
            elif isinstance(hsub, ast.ExceptHandler) and hsub.name:
                rebound_in_handler.add(hsub.name)
            else:
                c_fd = _is_os_close_call(hsub)
                if c_fd is not None:
                    close_counts_in_handler[c_fd] = close_counts_in_handler.get(c_fd, 0) + 1

        def _walk_except_for_close(cur_node: ast.AST, g_none: set[str], g_neg: set[str]) -> None:
            if isinstance(cur_node, ast.If):
                add_none, add_neg = _if_fd_guard(cur_node.test)
                for b in cur_node.body:
                    _walk_except_for_close(b, g_none | add_none, g_neg | add_neg)
                for o in cur_node.orelse:
                    _walk_except_for_close(o, g_none, g_neg)
                return
            fd_nm = _is_os_close_call(cur_node)
            if fd_nm is not None:
                is_guarded = (
                    fd_nm not in inner_closed
                    and fd_nm not in rebound_in_handler
                    and close_counts_in_handler.get(fd_nm, 0) == 1
                    and (
                        (cleared_after_close.get(fd_nm) == "none" and fd_nm in g_none)
                        or (cleared_after_close.get(fd_nm) == "neg" and fd_nm in g_neg)
                    )
                )
                if (fd_nm in inner_closed or fd_nm in cleared_after_close) and not is_guarded:
                    flow.add(
                        "double_os_close_in_except",
                        "high",
                        cur_node.lineno,
                        f"`os.close({fd_nm})` called both mid-try and in `except` handler (EBADF / CWE-675 FD-reuse risk)",
                        "atomic_persistence_and_fds",
                    )
            for child in _tree_walk.iter_child_nodes(cur_node):
                _walk_except_for_close(child, g_none, g_neg)

        for hst in h.body:
            _walk_except_for_close(hst, set(), set())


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


def emit_ast_defects(flow: _PythonFlowState) -> list[dict[str, Any]]:
    for node in _tree_walk.walk(flow.tree):
        _check_if_assert_compare(node, flow)
        if isinstance(node, ast.Try):
            _check_try_double_os_close(node, flow)
        _check_for_and_bare_raise(node, flow)
        if isinstance(node, ast.Call):
            _check_call_regex_and_str(node, flow)
            if _check_call_tarfile_extract(node, flow):
                continue
            _check_call_yaml_load(node, flow)

    seen: set[tuple[str, str, int]] = set()
    uniq: list[dict[str, Any]] = []
    for item in flow.findings:
        key = (item["scar_type"], item["file"], item["line"])
        if key not in seen:
            seen.add(key)
            uniq.append(item)
    return uniq
