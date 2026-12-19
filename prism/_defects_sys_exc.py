"""Active-exception ``sys.exc_info()`` / ``sys.exception()`` bare-raise guard analyzer for ``prism.defects``."""
from __future__ import annotations

import ast
from typing import Callable

from prism import _tree_walk

__all__ = [
    "collect_sys_guarded_bare_raise_lines",
]


def _expr_or_stmt_suspends(node: ast.AST) -> bool:
    """True if enclosing-scope evaluation of ``node`` suspends via yield/await/async constructs."""
    stack: list[ast.AST] = [node]
    while stack:
        sub = stack.pop()
        if isinstance(sub, (ast.Yield, ast.YieldFrom, ast.Await, ast.AsyncFor, ast.AsyncWith)):
            return True
        if isinstance(sub, ast.comprehension) and getattr(sub, "is_async", 0):
            return True
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stack.extend(sub.decorator_list)
            stack.extend(sub.args.defaults)
            stack.extend(d for d in sub.args.kw_defaults if d is not None)
            if sub.returns is not None:
                stack.append(sub.returns)
            for a in sub.args.posonlyargs + sub.args.args + sub.args.kwonlyargs:
                if a.annotation is not None:
                    stack.append(a.annotation)
            for va in (sub.args.vararg, sub.args.kwarg):
                if va is not None and va.annotation is not None:
                    stack.append(va.annotation)
            continue
        if isinstance(sub, ast.ClassDef):
            stack.extend(sub.decorator_list)
            stack.extend(sub.bases)
            stack.extend(kw.value for kw in sub.keywords)
            continue
        if isinstance(sub, ast.Lambda):
            stack.extend(sub.args.defaults)
            stack.extend(d for d in sub.args.kw_defaults if d is not None)
            continue
        stack.extend(_tree_walk.iter_child_nodes(sub))
    return False


def _extract_non_none_guard_names(test: ast.expr) -> set[str]:
    out: set[str] = set()
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        for v in test.values:
            out.update(_extract_non_none_guard_names(v))
    elif isinstance(test, ast.Compare) and len(test.ops) == 1 and len(test.comparators) == 1:
        op = test.ops[0]
        left, right = test.left, test.comparators[0]
        if isinstance(op, (ast.IsNot, ast.NotEq)):
            if isinstance(left, ast.Name) and isinstance(right, ast.Constant) and right.value is None:
                out.add(left.id)
            elif isinstance(right, ast.Name) and isinstance(left, ast.Constant) and left.value is None:
                out.add(right.id)
    return out


class _SysExcGuardAnalyzer:
    """Tracks bare ``raise`` lines guarded by active ``sys.exc_info()`` / ``sys.exception()`` checks."""

    def __init__(
        self,
        *,
        try_types: tuple[type, ...],
        iter_func_body_nodes: Callable[..., list[ast.AST]],
        has_module_wildcard_import: bool,
        nullable_type_names: set[str],
        stdlib_cb_mutated_attrs: set[str],
        stdlib_cb_rebound_names: set[str],
        sys_exc_info_aliases: set[str],
        sys_exception_aliases: set[str],
        sys_mod_aliases: set[str],
    ) -> None:
        self.try_types = try_types
        self.iter_func_body_nodes = iter_func_body_nodes
        self.has_module_wildcard_import = has_module_wildcard_import
        self.nullable_type_names = nullable_type_names
        self.stdlib_cb_mutated_attrs = stdlib_cb_mutated_attrs
        self.stdlib_cb_rebound_names = stdlib_cb_rebound_names
        self.sys_exc_info_aliases = sys_exc_info_aliases
        self.sys_exception_aliases = sys_exception_aliases
        self.sys_mod_aliases = sys_mod_aliases
        self.guarded_lines: set[int] = set()

    def _annotation_allows_none(
        self,
        ann: ast.expr | None,
        extra_nullable: frozenset[str] = frozenset(),
        _depth: int = 0,
    ) -> bool:
        if ann is None:
            return False
        if _depth > 4:
            return True
        for sub in _tree_walk.walk(ann):
            if isinstance(sub, ast.Constant):
                if sub.value is None:
                    return True
                if isinstance(sub.value, str):
                    try:
                        parsed = ast.parse(sub.value, mode="eval").body
                    except (SyntaxError, ValueError, RecursionError, MemoryError):
                        return True
                    if self._annotation_allows_none(parsed, extra_nullable, _depth + 1):
                        return True
            elif isinstance(sub, ast.Name) and (sub.id in self.nullable_type_names or sub.id in extra_nullable):
                return True
            elif isinstance(sub, ast.Attribute) and (sub.attr in self.nullable_type_names or sub.attr in extra_nullable):
                return True
        return False

    def _is_sys_exc_info_call(self, expr: ast.expr, shadowed: set[str]) -> bool:
        if self.has_module_wildcard_import or not isinstance(expr, ast.Call):
            return False
        if expr.args or expr.keywords:
            return False
        fn = expr.func
        if isinstance(fn, ast.Name):
            return (
                fn.id in self.sys_exc_info_aliases
                and fn.id not in self.stdlib_cb_rebound_names
                and fn.id not in shadowed
                and "exc_info" not in self.stdlib_cb_mutated_attrs
            )
        if (
            isinstance(fn, ast.Attribute)
            and fn.attr == "exc_info"
            and "exc_info" not in self.stdlib_cb_mutated_attrs
            and isinstance(fn.value, ast.Name)
            and fn.value.id in self.sys_mod_aliases
            and fn.value.id not in self.stdlib_cb_rebound_names
            and fn.value.id not in shadowed
        ):
            return True
        return False

    def _is_sys_exc_value_expr(self, expr: ast.expr, shadowed: set[str]) -> bool:
        if self.has_module_wildcard_import:
            return False
        if isinstance(expr, ast.Call) and not expr.args and not expr.keywords:
            fn = expr.func
            if isinstance(fn, ast.Name):
                return (
                    fn.id in self.sys_exception_aliases
                    and fn.id not in self.stdlib_cb_rebound_names
                    and fn.id not in shadowed
                    and "exception" not in self.stdlib_cb_mutated_attrs
                )
            if (
                isinstance(fn, ast.Attribute)
                and fn.attr == "exception"
                and "exception" not in self.stdlib_cb_mutated_attrs
                and isinstance(fn.value, ast.Name)
                and fn.value.id in self.sys_mod_aliases
                and fn.value.id not in self.stdlib_cb_rebound_names
                and fn.value.id not in shadowed
            ):
                return True
        if (
            isinstance(expr, ast.Subscript)
            and self._is_sys_exc_info_call(expr.value, shadowed)
            and isinstance(expr.slice, ast.Constant)
            and type(expr.slice.value) is int
            and expr.slice.value in (0, 1, 2)
        ):
            return True
        return False

    def _is_active_exc_guard_test(
        self,
        test: ast.expr,
        shadowed: set[str],
        non_none_names: set[str],
        reassigned: set[str],
    ) -> bool:
        if _expr_or_stmt_suspends(test):
            return False
        if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
            augmented = non_none_names | (_extract_non_none_guard_names(test) - reassigned)
            return any(self._is_active_exc_guard_test(v, shadowed, augmented, reassigned) for v in test.values)
        if self._is_sys_exc_value_expr(test, shadowed):
            return True
        if (
            isinstance(test, ast.Call)
            and isinstance(test.func, ast.Name)
            and test.func.id == "any"
            and "any" not in shadowed
            and "any" not in self.stdlib_cb_rebound_names
            and len(test.args) == 1
            and not test.keywords
            and self._is_sys_exc_info_call(test.args[0], shadowed)
        ):
            return True
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and len(test.comparators) == 1:
            op = test.ops[0]
            left, right = test.left, test.comparators[0]
            if isinstance(op, (ast.IsNot, ast.NotEq)):
                if self._is_sys_exc_value_expr(left, shadowed) and isinstance(right, ast.Constant) and right.value is None:
                    return True
                if self._is_sys_exc_value_expr(right, shadowed) and isinstance(left, ast.Constant) and left.value is None:
                    return True
            elif isinstance(op, ast.Is):
                if self._is_sys_exc_value_expr(right, shadowed) and isinstance(left, ast.Name) and left.id in non_none_names:
                    return True
                if self._is_sys_exc_value_expr(left, shadowed) and isinstance(right, ast.Name) and right.id in non_none_names:
                    return True
        return False

    def _collect_scope_bindings(
        self,
        stmts: list[ast.stmt],
        active_except_as: frozenset[str],
        local_shadowed: set[str],
        maybe_none: set[str],
        except_derived: set[str],
    ) -> None:
        for st in stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                local_shadowed.add(st.name)
                maybe_none.add(st.name)
                continue
            if isinstance(st, ast.Import):
                for al in st.names:
                    b = al.asname or al.name.split(".", 1)[0]
                    local_shadowed.add(b)
                    maybe_none.add(b)
                continue
            if isinstance(st, ast.ImportFrom):
                for al in st.names:
                    b = al.asname or al.name
                    local_shadowed.add(b)
                    maybe_none.add(b)
                continue
            if isinstance(st, ast.Assign):
                is_except_alias = (
                    len(st.targets) == 1
                    and isinstance(st.targets[0], ast.Name)
                    and isinstance(st.value, ast.Name)
                    and st.value.id in active_except_as
                )
                for tgt in st.targets:
                    for inner in _tree_walk.walk(tgt):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                            local_shadowed.add(inner.id)
                            if is_except_alias and inner is st.targets[0]:
                                except_derived.add(inner.id)
                            else:
                                maybe_none.add(inner.id)
            elif isinstance(st, ast.AnnAssign):
                if isinstance(st.target, ast.Name):
                    local_shadowed.add(st.target.id)
                    if st.value is not None:
                        if isinstance(st.value, ast.Name) and st.value.id in active_except_as:
                            except_derived.add(st.target.id)
                        else:
                            maybe_none.add(st.target.id)
            elif isinstance(st, ast.AugAssign):
                if isinstance(st.target, ast.Name):
                    local_shadowed.add(st.target.id)
                    maybe_none.add(st.target.id)
            elif isinstance(st, ast.Delete):
                for dt in st.targets:
                    for inner in _tree_walk.walk(dt):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Del):
                            local_shadowed.add(inner.id)
                            maybe_none.add(inner.id)
            for child in _tree_walk.iter_child_nodes(st):
                if isinstance(child, (ast.stmt, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                    continue
                for sub_e in self.iter_func_body_nodes([child]):
                    if isinstance(sub_e, ast.NamedExpr) and isinstance(sub_e.target, ast.Name):
                        local_shadowed.add(sub_e.target.id)
                        maybe_none.add(sub_e.target.id)
            if isinstance(st, ast.If):
                self._collect_scope_bindings(st.body, active_except_as, local_shadowed, maybe_none, except_derived)
                self._collect_scope_bindings(st.orelse, active_except_as, local_shadowed, maybe_none, except_derived)
            elif isinstance(st, self.try_types):
                self._collect_scope_bindings(st.body, active_except_as, local_shadowed, maybe_none, except_derived)
                for h in st.handlers:
                    h_rebound = False
                    if h.name:
                        local_shadowed.add(h.name)
                        for sub_h in self.iter_func_body_nodes(h.body):
                            if isinstance(sub_h, ast.Name) and isinstance(sub_h.ctx, (ast.Store, ast.Del)) and sub_h.id == h.name:
                                h_rebound = True
                                break
                    next_exc = active_except_as | ({h.name} if h.name and not h_rebound else set())
                    self._collect_scope_bindings(h.body, next_exc, local_shadowed, maybe_none, except_derived)
                self._collect_scope_bindings(st.orelse, active_except_as, local_shadowed, maybe_none, except_derived)
                self._collect_scope_bindings(st.finalbody, active_except_as, local_shadowed, maybe_none, except_derived)
            elif isinstance(st, (ast.For, ast.AsyncFor)):
                for inner in _tree_walk.walk(st.target):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                        local_shadowed.add(inner.id)
                        maybe_none.add(inner.id)
                self._collect_scope_bindings(st.body, active_except_as, local_shadowed, maybe_none, except_derived)
                self._collect_scope_bindings(st.orelse, active_except_as, local_shadowed, maybe_none, except_derived)
            elif isinstance(st, ast.While):
                self._collect_scope_bindings(st.body, active_except_as, local_shadowed, maybe_none, except_derived)
                self._collect_scope_bindings(st.orelse, active_except_as, local_shadowed, maybe_none, except_derived)
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                for wi in st.items:
                    if wi.optional_vars is not None:
                        for inner in _tree_walk.walk(wi.optional_vars):
                            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                                local_shadowed.add(inner.id)
                                maybe_none.add(inner.id)
                self._collect_scope_bindings(st.body, active_except_as, local_shadowed, maybe_none, except_derived)
            elif hasattr(st, "cases"):
                for mc in getattr(st, "cases", []):
                    for pat_node in _tree_walk.walk(mc.pattern):
                        nm = getattr(pat_node, "name", None)
                        if isinstance(nm, str):
                            local_shadowed.add(nm)
                            maybe_none.add(nm)
                    self._collect_scope_bindings(mc.body, active_except_as, local_shadowed, maybe_none, except_derived)

    def walk(
        self,
        stmts: list[ast.stmt],
        shadowed: set[str],
        non_none_names: set[str],
        reassigned: set[str],
        in_guard: bool,
        extra_nullable: frozenset[str] = frozenset(),
    ) -> None:
        cur_guard = in_guard
        for st in stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                tp_names = {
                    tp.name for tp in getattr(st, "type_params", ()) if isinstance(getattr(tp, "name", None), str)
                }
                fn_extra_nullable = extra_nullable | tp_names
                pos_args = list(st.args.posonlyargs) + list(st.args.args)
                n_def = len(st.args.defaults)
                defaulted_pos = {a.arg for a in pos_args[len(pos_args) - n_def :]} if n_def else set()
                defaulted_kw = {
                    a.arg for a, d in zip(st.args.kwonlyargs, st.args.kw_defaults) if d is not None
                }
                all_params = pos_args + list(st.args.kwonlyargs)
                fn_shadowed: set[str] = set(shadowed) | {a.arg for a in all_params}
                if st.args.vararg is not None:
                    fn_shadowed.add(st.args.vararg.arg)
                if st.args.kwarg is not None:
                    fn_shadowed.add(st.args.kwarg.arg)
                fn_reassigned: set[str] = set()
                for nested in _tree_walk.walk(st):
                    if nested is not st and isinstance(nested, ast.Nonlocal):
                        fn_reassigned.update(nested.names)
                fn_maybe_none: set[str] = set(defaulted_pos) | set(defaulted_kw) | set(fn_reassigned)
                for a in all_params:
                    if self._annotation_allows_none(a.annotation, fn_extra_nullable):
                        fn_maybe_none.add(a.arg)
                fn_except_derived: set[str] = set()
                fn_body_mutated: set[str] = set()
                self._collect_scope_bindings(st.body, frozenset(), fn_shadowed, fn_body_mutated, fn_except_derived)
                fn_reassigned |= fn_body_mutated
                fn_maybe_none |= fn_body_mutated
                fn_non_none = ({a.arg for a in all_params} | fn_except_derived) - fn_maybe_none
                self.walk(st.body, fn_shadowed, fn_non_none, fn_reassigned, False, fn_extra_nullable)
                if _expr_or_stmt_suspends(st):
                    cur_guard = False
                continue
            if isinstance(st, ast.ClassDef):
                cls_extra: set[str] = {
                    tp.name for tp in getattr(st, "type_params", ()) if isinstance(getattr(tp, "name", None), str)
                }
                self.walk(st.body, shadowed, set(), set(), False, extra_nullable | cls_extra)
                if _expr_or_stmt_suspends(st):
                    cur_guard = False
                continue
            if isinstance(st, ast.Raise) and st.exc is None and cur_guard:
                self.guarded_lines.add(st.lineno)
                continue
            if isinstance(st, ast.If):
                test_suspends = _expr_or_stmt_suspends(st.test)
                guard_here = (not test_suspends) and (
                    cur_guard or self._is_active_exc_guard_test(st.test, shadowed, non_none_names, reassigned)
                )
                body_non_none = (
                    non_none_names
                    if test_suspends
                    else (non_none_names | (_extract_non_none_guard_names(st.test) - reassigned))
                )
                self.walk(st.body, shadowed, body_non_none, reassigned, guard_here, extra_nullable)
                self.walk(st.orelse, shadowed, non_none_names, reassigned, cur_guard and not test_suspends, extra_nullable)
            elif isinstance(st, self.try_types):
                try_body_suspends = any(_expr_or_stmt_suspends(s) for s in st.body)
                any_handler_suspends = any(
                    (h.type is not None and _expr_or_stmt_suspends(h.type))
                    or any(_expr_or_stmt_suspends(s) for s in h.body)
                    for h in st.handlers
                )
                orelse_suspends = any(_expr_or_stmt_suspends(s) for s in st.orelse)
                self.walk(st.body, shadowed, non_none_names, reassigned, cur_guard, extra_nullable)
                prior_handler_type_suspends = False
                for h in st.handlers:
                    if h.type is not None and _expr_or_stmt_suspends(h.type):
                        prior_handler_type_suspends = True
                    self.walk(
                        h.body,
                        shadowed,
                        non_none_names,
                        reassigned,
                        cur_guard and not try_body_suspends and not prior_handler_type_suspends,
                        extra_nullable,
                    )
                self.walk(st.orelse, shadowed, non_none_names, reassigned, cur_guard and not try_body_suspends, extra_nullable)
                self.walk(
                    st.finalbody,
                    shadowed,
                    non_none_names,
                    reassigned,
                    cur_guard and not (try_body_suspends or any_handler_suspends or orelse_suspends),
                    extra_nullable,
                )
            elif isinstance(st, (ast.For, ast.AsyncFor, ast.While)):
                loop_guard = cur_guard and not _expr_or_stmt_suspends(st)
                self.walk(st.body, shadowed, non_none_names, reassigned, loop_guard, extra_nullable)
                self.walk(st.orelse, shadowed, non_none_names, reassigned, loop_guard, extra_nullable)
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                with_guard = cur_guard and not isinstance(st, ast.AsyncWith) and not any(
                    _expr_or_stmt_suspends(wi.context_expr) for wi in st.items
                )
                self.walk(st.body, shadowed, non_none_names, reassigned, with_guard, extra_nullable)
            elif hasattr(st, "cases"):
                subj_suspends = _expr_or_stmt_suspends(getattr(st, "subject"))
                prior_case_guard_suspends = False
                for mc in getattr(st, "cases", []):
                    mc_guard = getattr(mc, "guard", None)
                    if mc_guard is not None and _expr_or_stmt_suspends(mc_guard):
                        prior_case_guard_suspends = True
                    self.walk(
                        mc.body,
                        shadowed,
                        non_none_names,
                        reassigned,
                        cur_guard and not subj_suspends and not prior_case_guard_suspends,
                        extra_nullable,
                    )
            if _expr_or_stmt_suspends(st):
                cur_guard = False


def collect_sys_guarded_bare_raise_lines(
    tree: ast.Module,
    *,
    try_types: tuple[type, ...],
    iter_func_body_nodes: Callable[..., list[ast.AST]],
    has_module_wildcard_import: bool,
    nullable_type_names: set[str],
    stdlib_cb_mutated_attrs: set[str],
    stdlib_cb_rebound_names: set[str],
    sys_exc_info_aliases: set[str],
    sys_exception_aliases: set[str],
    sys_mod_aliases: set[str],
) -> set[int]:
    analyzer = _SysExcGuardAnalyzer(
        try_types=try_types,
        iter_func_body_nodes=iter_func_body_nodes,
        has_module_wildcard_import=has_module_wildcard_import,
        nullable_type_names=nullable_type_names,
        stdlib_cb_mutated_attrs=stdlib_cb_mutated_attrs,
        stdlib_cb_rebound_names=stdlib_cb_rebound_names,
        sys_exc_info_aliases=sys_exc_info_aliases,
        sys_exception_aliases=sys_exception_aliases,
        sys_mod_aliases=sys_mod_aliases,
    )
    analyzer.walk(tree.body, set(), set(), set(), False)
    return analyzer.guarded_lines
