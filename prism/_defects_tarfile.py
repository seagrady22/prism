"""Scoped flow-sensitive PEP 706 tarfile handle & extraction_filter analyzer for ``prism.defects``.

Tracks exact scope-bound ``tarfile.open()`` / ``TarFile()`` handles (including aliases,
function-local/try imports, chained/conditional/walrus bindings, handle aliases, inline
``tarfile.open(...).extract(...)``, and nested closures) and flow-sensitive PEP 706
``extraction_filter`` / ``hasattr(tarfile, "data_filter"|"tar_filter")`` guards while
failing closed on shadowing, monkeypatching, escapes, or mutation.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass

from prism import _tree_walk

__all__ = [
    "TarfileAnalysisResult",
    "analyze_tarfile_scopes",
]

_CALLABLE_PATCH_DUNDERS: frozenset[str] = frozenset(
    {"__code__", "__defaults__", "__kwdefaults__", "__closure__", "__globals__", "__dict__", "__class__", "__call__"}
)
_REFLECT_OR_PATCH_NAMES: frozenset[str] = frozenset(
    {"import_module", "__import__", "get", "pop", "setdefault", "patch", "object", "setattr", "delattr", "getattr"}
)
_PEP706_BUILTINS: frozenset[str] = frozenset({"getattr", "hasattr", "setattr", "delattr"})
_SAFE_TAR_DATA_ATTRS: frozenset[str] = frozenset({"extraction_filter", "members", "name", "mode"})
_SAFE_TAR_CALL_ATTRS: frozenset[str] = frozenset(
    {"extractall", "extract", "getmembers", "getnames", "getmember", "close", "next", "extractfile"}
)


@dataclass(frozen=True)
class TarfileAnalysisResult:
    exact_extract_call_ids: set[int]
    exact_extractall_call_ids: set[int]
    pep706_filtered_extract_call_ids: set[int]


def _collect_scope_stmts(stmts: list[ast.stmt], try_types: tuple[type, ...]) -> list[ast.stmt]:
    out: list[ast.stmt] = []
    for st in stmts:
        out.append(st)
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(st, ast.If):
            out.extend(_collect_scope_stmts(st.body, try_types))
            out.extend(_collect_scope_stmts(st.orelse, try_types))
        elif isinstance(st, try_types):
            out.extend(_collect_scope_stmts(st.body, try_types))
            for h in st.handlers:
                out.extend(_collect_scope_stmts(h.body, try_types))
            out.extend(_collect_scope_stmts(st.orelse, try_types))
            out.extend(_collect_scope_stmts(st.finalbody, try_types))
        elif isinstance(st, (ast.With, ast.AsyncWith)):
            out.extend(_collect_scope_stmts(st.body, try_types))
        elif isinstance(st, (ast.For, ast.AsyncFor, ast.While)):
            out.extend(_collect_scope_stmts(st.body, try_types))
            out.extend(_collect_scope_stmts(st.orelse, try_types))
        elif hasattr(st, "cases"):
            for mc in getattr(st, "cases", []):
                out.extend(_collect_scope_stmts(mc.body, try_types))
    return out


def _collect_expr_nodes_in_scope(stmts: list[ast.stmt]) -> list[ast.AST]:
    """Collect all non-statement expression nodes directly evaluated in `stmts` (not entering nested defs/classes)."""
    out: list[ast.AST] = []
    stack: list[ast.AST] = list(stmts)
    while stack:
        cur = stack.pop()
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        out.append(cur)
        stack.extend(_tree_walk.iter_child_nodes(cur))
    return out


def _is_tar_open_expr(
    expr: ast.expr | None,
    mod_aliases: set[str],
    fn_aliases: set[str],
) -> bool:
    if expr is None:
        return False
    if isinstance(expr, ast.IfExp):
        return _is_tar_open_expr(expr.body, mod_aliases, fn_aliases) and _is_tar_open_expr(
            expr.orelse, mod_aliases, fn_aliases
        )
    if not isinstance(expr, ast.Call):
        return False
    f = expr.func
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
        return f.value.id in mod_aliases and f.attr in ("open", "TarFile")
    if isinstance(f, ast.Name):
        return f.id in fn_aliases
    return False


def _target_store_names(node: ast.AST) -> list[str]:
    return [
        inner.id
        for inner in _tree_walk.walk(node)
        if isinstance(inner, ast.Name) and isinstance(inner.ctx, (ast.Store, ast.Del))
    ]


def _collect_invalidated_vars(sub_stmts: list[ast.stmt]) -> set[str]:
    """Conservatively collect every variable whose handle or extraction_filter could be mutated/reset."""
    inv: set[str] = set()
    for sn in _collect_expr_nodes_in_scope(sub_stmts):
        if isinstance(sn, ast.Name) and isinstance(sn.ctx, (ast.Store, ast.Del)):
            inv.add(sn.id)
        elif isinstance(sn, ast.Attribute) and sn.attr == "extraction_filter":
            if isinstance(sn.ctx, (ast.Store, ast.Del)) and isinstance(sn.value, ast.Name):
                inv.add(sn.value.id)
    return inv


def _invalidate_attr_store_targets(tgt: ast.AST, cur: set[str]) -> None:
    for inner in _tree_walk.walk(tgt):
        if isinstance(inner, ast.Attribute) and inner.attr == "extraction_filter" and isinstance(inner.value, ast.Name):
            cur.discard(inner.value.id)
        elif isinstance(inner, ast.Name) and isinstance(inner.ctx, (ast.Store, ast.Del)):
            cur.discard(inner.id)


def _detect_tarfile_filter_mutation(tree: ast.Module) -> bool:
    """Fail-closed detector for any tarfile module escape, reflection, or filter monkeypatch."""
    all_tarfile_mod_names: set[str] = {"tarfile"}
    for imn in _tree_walk.walk(tree):
        if isinstance(imn, ast.Import):
            for al in imn.names:
                if al.name == "tarfile":
                    all_tarfile_mod_names.add(al.asname or "tarfile")
    allowed_tarfile_mod_load_ids: set[int] = set()
    mutated = False
    for tfn in _tree_walk.walk(tree):
        if isinstance(tfn, ast.ImportFrom) and tfn.level == 0 and tfn.module == "tarfile":
            if any(al.name.startswith("__") for al in tfn.names):
                mutated = True
        elif isinstance(tfn, ast.Attribute):
            if tfn.attr == "__globals__" or (
                tfn.attr in _CALLABLE_PATCH_DUNDERS and isinstance(tfn.ctx, (ast.Store, ast.Del))
            ):
                mutated = True
            elif tfn.attr in ("data_filter", "tar_filter", "tarinfo") and isinstance(tfn.ctx, (ast.Store, ast.Del)):
                mutated = True
            elif isinstance(tfn.value, ast.Name) and tfn.value.id in all_tarfile_mod_names:
                if isinstance(tfn.ctx, ast.Load) and tfn.attr not in ("__dict__", "__setattr__", "__delattr__"):
                    allowed_tarfile_mod_load_ids.add(id(tfn.value))
                else:
                    mutated = True
        elif isinstance(tfn, ast.Subscript):
            sl = tfn.slice
            if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
                if sl.value == "tarfile" or (
                    isinstance(tfn.ctx, (ast.Store, ast.Del)) and sl.value in ("data_filter", "tar_filter")
                ):
                    mutated = True
        elif isinstance(tfn, ast.Call):
            cf_name = (
                tfn.func.id
                if isinstance(tfn.func, ast.Name)
                else (tfn.func.attr if isinstance(tfn.func, ast.Attribute) else None)
            )
            if (
                isinstance(tfn.func, ast.Name)
                and tfn.func.id in ("getattr", "hasattr")
                and not tfn.keywords
                and len(tfn.args) >= 2
                and isinstance(tfn.args[0], ast.Name)
                and tfn.args[0].id in all_tarfile_mod_names
                and isinstance(tfn.args[1], ast.Constant)
                and isinstance(tfn.args[1].value, str)
                and not tfn.args[1].value.startswith("__")
            ):
                allowed_tarfile_mod_load_ids.add(id(tfn.args[0]))
            if cf_name in _REFLECT_OR_PATCH_NAMES:
                for arg in list(tfn.args) + [kw.value for kw in tfn.keywords]:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        if (
                            "tarfile." in arg.value
                            or arg.value in ("tarfile", "__globals__", "__dict__", "__code__", "__defaults__", "__kwdefaults__")
                            or (cf_name in ("setattr", "delattr") and arg.value in ("data_filter", "tar_filter"))
                        ):
                            mutated = True
    if not mutated:
        for tfn in _tree_walk.walk(tree):
            if (
                isinstance(tfn, ast.Name)
                and isinstance(tfn.ctx, ast.Load)
                and tfn.id in all_tarfile_mod_names
                and id(tfn) not in allowed_tarfile_mod_load_ids
            ):
                return True
    return mutated


class _TarfileScopeAnalyzer:
    """Per-file stateful analyzer resolving exact tarfile handles and PEP 706 filter dominance."""

    def __init__(self, tree: ast.Module, try_types: tuple[type, ...]) -> None:
        self.try_types = try_types
        self.exact_extract_call_ids: set[int] = set()
        self.exact_extractall_call_ids: set[int] = set()
        self.pep706_filtered_extract_call_ids: set[int] = set()
        self.filter_attrs_mutated = _detect_tarfile_filter_mutation(tree)
        self.tar_global_mutated: set[str] = set()
        for gn in _tree_walk.walk(tree):
            if isinstance(gn, ast.Global):
                self.tar_global_mutated.update(gn.names)

    def _discover_scope_bindings(
        self,
        stmts: list[ast.stmt],
        scope_stmts: list[ast.stmt],
        param_names: set[str],
        is_module_scope: bool,
        extra_non_tar_names: set[str] | None,
    ) -> tuple[set[str], set[str], set[str], set[str], set[str], set[str], bool, list[tuple[str, ast.expr]]]:
        local_mod_imports: set[str] = set()
        local_fn_imports: set[str] = set()
        local_filter_imports: set[str] = set()
        local_non_tar_import_names: set[str] = set(extra_non_tar_names or set())
        local_all_bound: set[str] = set(param_names)
        local_non_tar_vars: set[str] = set(param_names) | set(extra_non_tar_names or set())
        if is_module_scope:
            local_non_tar_vars.update(self.tar_global_mutated)
            local_non_tar_import_names.update(self.tar_global_mutated)
        has_local_wildcard = False
        tar_candidates: list[tuple[str, ast.expr]] = []

        for st in scope_stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                local_all_bound.add(st.name)
                local_non_tar_vars.add(st.name)
                local_non_tar_import_names.add(st.name)
            elif isinstance(st, ast.Import):
                for al in st.names:
                    b = al.asname or al.name.split(".", 1)[0]
                    local_all_bound.add(b)
                    local_non_tar_vars.add(b)
                    if al.name == "tarfile":
                        local_mod_imports.add(b)
                    else:
                        local_non_tar_import_names.add(b)
            elif isinstance(st, ast.ImportFrom):
                if any(al.name == "*" for al in st.names):
                    has_local_wildcard = True
                elif st.level == 0 and st.module == "tarfile":
                    for al in st.names:
                        b = al.asname or al.name
                        local_all_bound.add(b)
                        local_non_tar_vars.add(b)
                        if al.name in ("open", "TarFile"):
                            local_fn_imports.add(b)
                        elif al.name in ("data_filter", "tar_filter"):
                            local_filter_imports.add(b)
                        else:
                            local_non_tar_import_names.add(b)
                else:
                    for al in st.names:
                        b = al.asname or al.name
                        local_all_bound.add(b)
                        local_non_tar_vars.add(b)
                        local_non_tar_import_names.add(b)
            elif isinstance(st, (ast.Global, ast.Nonlocal)):
                local_all_bound.update(st.names)
                local_non_tar_vars.update(st.names)
                local_non_tar_import_names.update(st.names)
            elif isinstance(st, ast.Assign):
                if all(isinstance(t, ast.Name) for t in st.targets):
                    for t in st.targets:
                        assert isinstance(t, ast.Name)
                        local_all_bound.add(t.id)
                        local_non_tar_import_names.add(t.id)
                        tar_candidates.append((t.id, st.value))
                else:
                    for t in st.targets:
                        for nm in _target_store_names(t):
                            local_all_bound.add(nm)
                            local_non_tar_vars.add(nm)
                            local_non_tar_import_names.add(nm)
            elif isinstance(st, ast.AnnAssign):
                if isinstance(st.target, ast.Name):
                    local_all_bound.add(st.target.id)
                    local_non_tar_import_names.add(st.target.id)
                    if st.value is not None:
                        tar_candidates.append((st.target.id, st.value))
                    else:
                        local_non_tar_vars.add(st.target.id)
                else:
                    for nm in _target_store_names(st.target):
                        local_all_bound.add(nm)
                        local_non_tar_vars.add(nm)
                        local_non_tar_import_names.add(nm)
            elif isinstance(st, ast.AugAssign):
                for nm in _target_store_names(st.target):
                    local_all_bound.add(nm)
                    local_non_tar_vars.add(nm)
                    local_non_tar_import_names.add(nm)
            elif isinstance(st, ast.Delete):
                for dt in st.targets:
                    for nm in _target_store_names(dt):
                        local_all_bound.add(nm)
                        local_non_tar_vars.add(nm)
                        local_non_tar_import_names.add(nm)
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                for wi in st.items:
                    if isinstance(wi.optional_vars, ast.Name):
                        local_all_bound.add(wi.optional_vars.id)
                        local_non_tar_import_names.add(wi.optional_vars.id)
                        tar_candidates.append((wi.optional_vars.id, wi.context_expr))
                    elif wi.optional_vars is not None:
                        for nm in _target_store_names(wi.optional_vars):
                            local_all_bound.add(nm)
                            local_non_tar_vars.add(nm)
                            local_non_tar_import_names.add(nm)
            elif isinstance(st, (ast.For, ast.AsyncFor)):
                for nm in _target_store_names(st.target):
                    local_all_bound.add(nm)
                    local_non_tar_vars.add(nm)
                    local_non_tar_import_names.add(nm)
            elif isinstance(st, self.try_types):
                for h in st.handlers:
                    if h.name:
                        local_all_bound.add(h.name)
                        local_non_tar_vars.add(h.name)
                        local_non_tar_import_names.add(h.name)
            elif hasattr(st, "cases"):
                for mc in getattr(st, "cases", []):
                    for pat_node in _tree_walk.walk(mc.pattern):
                        for pat_attr in ("name", "rest"):
                            pv = getattr(pat_node, pat_attr, None)
                            if isinstance(pv, str) and type(pat_node).__name__ in ("MatchAs", "MatchStar", "MatchMapping"):
                                local_all_bound.add(pv)
                                local_non_tar_vars.add(pv)
                                local_non_tar_import_names.add(pv)

        for expr_n in _collect_expr_nodes_in_scope(stmts):
            if isinstance(expr_n, ast.NamedExpr) and isinstance(expr_n.target, ast.Name):
                nm = expr_n.target.id
                local_all_bound.add(nm)
                local_non_tar_import_names.add(nm)
                tar_candidates.append((nm, expr_n.value))

        return (
            local_mod_imports,
            local_fn_imports,
            local_filter_imports,
            local_non_tar_import_names,
            local_all_bound,
            local_non_tar_vars,
            has_local_wildcard,
            tar_candidates,
        )

    def _compute_pure_tar(
        self,
        inherited_tar: set[str],
        local_non_tar_vars: set[str],
        cand_by_name: dict[str, list[ast.expr]],
        eff_mod: set[str],
        eff_fn: set[str],
    ) -> set[str]:
        pure_tar: set[str] = set(inherited_tar)

        def _rhs_is_tar(rhs: ast.expr, known_tar: set[str]) -> bool:
            if _is_tar_open_expr(rhs, eff_mod, eff_fn):
                return True
            if isinstance(rhs, ast.Name) and rhs.id in known_tar:
                return True
            if isinstance(rhs, ast.NamedExpr):
                return _rhs_is_tar(rhs.value, known_tar)
            if isinstance(rhs, ast.IfExp):
                return _rhs_is_tar(rhs.body, known_tar) and _rhs_is_tar(rhs.orelse, known_tar)
            return False

        changed_tar = True
        while changed_tar:
            changed_tar = False
            for nm, rhs_list in cand_by_name.items():
                if nm in pure_tar or nm in local_non_tar_vars:
                    continue
                if rhs_list and all(_rhs_is_tar(r, pure_tar) for r in rhs_list):
                    pure_tar.add(nm)
                    changed_tar = True
        return pure_tar

    def _scan_exprs_for_extract(
        self,
        node: ast.AST,
        comp_shadowed: frozenset[str],
        pure_tar: set[str],
        eff_mod: set[str],
        eff_fn: set[str],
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
                self._scan_exprs_for_extract(d, comp_shadowed, pure_tar, eff_mod, eff_fn)
            for d in node.args.kw_defaults:
                if d is not None:
                    self._scan_exprs_for_extract(d, comp_shadowed, pure_tar, eff_mod, eff_fn)
            self._scan_exprs_for_extract(node.body, comp_shadowed | l_params, pure_tar, eff_mod, eff_fn)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            cur_sh = set(comp_shadowed)
            for gen in node.generators:
                self._scan_exprs_for_extract(gen.iter, frozenset(cur_sh), pure_tar, eff_mod, eff_fn)
                cur_sh.update(_target_store_names(gen.target))
                for if_e in gen.ifs:
                    self._scan_exprs_for_extract(if_e, frozenset(cur_sh), pure_tar, eff_mod, eff_fn)
            if isinstance(node, ast.DictComp):
                self._scan_exprs_for_extract(node.key, frozenset(cur_sh), pure_tar, eff_mod, eff_fn)
                self._scan_exprs_for_extract(node.value, frozenset(cur_sh), pure_tar, eff_mod, eff_fn)
            else:
                self._scan_exprs_for_extract(node.elt, frozenset(cur_sh), pure_tar, eff_mod, eff_fn)
            return
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("extract", "extractall"):
            recv = node.func.value
            target_ids = self.exact_extract_call_ids if node.func.attr == "extract" else self.exact_extractall_call_ids
            if isinstance(recv, ast.Name) and recv.id in pure_tar and recv.id not in comp_shadowed:
                target_ids.add(id(node))
            elif _is_tar_open_expr(recv, eff_mod - comp_shadowed, eff_fn - comp_shadowed):
                target_ids.add(id(node))
        for child in _tree_walk.iter_child_nodes(node):
            self._scan_exprs_for_extract(child, comp_shadowed, pure_tar, eff_mod, eff_fn)

    def _compute_untrackable_vars(
        self,
        stmts: list[ast.stmt],
        scope_stmts: list[ast.stmt],
        is_module_scope: bool,
        extra_non_tar_names: set[str] | None,
        local_all_bound: set[str],
        local_non_tar_vars: set[str],
        cand_by_name: dict[str, list[ast.expr]],
        eff_mod: set[str],
        eff_fn: set[str],
    ) -> tuple[set[str], set[str]]:
        untrackable_flags: set[str] = set(extra_non_tar_names or set())
        if is_module_scope:
            untrackable_flags.update(self.tar_global_mutated)
        for st_g in scope_stmts:
            if isinstance(st_g, (ast.Global, ast.Nonlocal)):
                untrackable_flags.update(st_g.names)

        for st_n in scope_stmts:
            if isinstance(st_n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                for sub_n in _tree_walk.walk(st_n):
                    if isinstance(sub_n, ast.Name):
                        untrackable_flags.add(sub_n.id)
        scope_exprs = _collect_expr_nodes_in_scope(stmts)
        for expr_n in scope_exprs:
            if isinstance(expr_n, ast.Lambda):
                for sub_n in _tree_walk.walk(expr_n.body):
                    if isinstance(sub_n, ast.Name):
                        untrackable_flags.add(sub_n.id)
            elif isinstance(expr_n, ast.GeneratorExp):
                lazy_parts: list[ast.AST] = [expr_n.elt]
                for gi, gen in enumerate(expr_n.generators):
                    if gi > 0:
                        lazy_parts.append(gen.iter)
                    lazy_parts.append(gen.target)
                    lazy_parts.extend(gen.ifs)
                for lp in lazy_parts:
                    for sub_n in _tree_walk.walk(lp):
                        if isinstance(sub_n, ast.NamedExpr) and isinstance(sub_n.target, ast.Name):
                            untrackable_flags.add(sub_n.target.id)
                        elif (
                            isinstance(sub_n, ast.Attribute)
                            and sub_n.attr == "extraction_filter"
                            and isinstance(sub_n.ctx, (ast.Store, ast.Del))
                            and isinstance(sub_n.value, ast.Name)
                        ):
                            untrackable_flags.add(sub_n.value.id)
        untrackable_pep706: set[str] = set(untrackable_flags)

        def _is_fresh_tar_open_expr(rhs: ast.expr) -> bool:
            if _is_tar_open_expr(rhs, eff_mod, eff_fn):
                return True
            if isinstance(rhs, ast.IfExp):
                return _is_fresh_tar_open_expr(rhs.body) and _is_fresh_tar_open_expr(rhs.orelse)
            return False

        multi_or_walrus_bound: set[str] = set()
        for st_a in scope_stmts:
            if isinstance(st_a, ast.Assign) and len(st_a.targets) > 1:
                for t_a in st_a.targets:
                    multi_or_walrus_bound.update(_target_store_names(t_a))
        for expr_w in scope_exprs:
            if isinstance(expr_w, ast.NamedExpr) and isinstance(expr_w.target, ast.Name):
                multi_or_walrus_bound.add(expr_w.target.id)
        for nm_b in local_all_bound:
            if (
                nm_b in local_non_tar_vars
                or nm_b in multi_or_walrus_bound
                or nm_b not in cand_by_name
                or not all(_is_fresh_tar_open_expr(r) for r in cand_by_name[nm_b])
            ):
                untrackable_pep706.add(nm_b)

        direct_call_func_ids: set[int] = {
            id(en.func) for en in scope_exprs if isinstance(en, ast.Call) and isinstance(en.func, ast.Attribute)
        }
        safe_attr_value_ids: set[int] = set()
        for expr_n in scope_exprs:
            if isinstance(expr_n, ast.Attribute) and isinstance(expr_n.value, ast.Name):
                if expr_n.attr in _SAFE_TAR_DATA_ATTRS or (
                    expr_n.attr in _SAFE_TAR_CALL_ATTRS and id(expr_n) in direct_call_func_ids
                ):
                    safe_attr_value_ids.add(id(expr_n.value))
                else:
                    untrackable_pep706.add(expr_n.value.id)
        def _is_callback_free_tar_open_expr(rhs: ast.expr) -> bool:
            if isinstance(rhs, ast.IfExp):
                return _is_callback_free_tar_open_expr(rhs.body) and _is_callback_free_tar_open_expr(rhs.orelse)
            if not isinstance(rhs, ast.Call):
                return False
            if any(isinstance(a, ast.Starred) for a in rhs.args) or len(rhs.args) > 2:
                return False
            for kw in rhs.keywords:
                if kw.arg is None or kw.arg not in ("name", "mode", "bufsize", "encoding", "errors"):
                    return False
            return True

        for st_f in scope_stmts:
            if (
                isinstance(st_f, ast.For)
                and isinstance(st_f.iter, ast.Name)
                and st_f.iter.id in cand_by_name
                and all(_is_callback_free_tar_open_expr(r) for r in cand_by_name[st_f.iter.id])
            ):
                safe_attr_value_ids.add(id(st_f.iter))
        for expr_n in scope_exprs:
            if (
                isinstance(expr_n, ast.Name)
                and isinstance(expr_n.ctx, ast.Load)
                and id(expr_n) not in safe_attr_value_ids
            ):
                untrackable_pep706.add(expr_n.id)

        return untrackable_flags, untrackable_pep706

    def _is_safe_pep706_rhs(
        self, rhs: ast.expr | None, eff_mod: set[str], eff_filters: set[str], eff_sh_builtins: set[str]
    ) -> bool:
        if rhs is None or self.filter_attrs_mutated:
            return False
        if isinstance(rhs, ast.Attribute) and isinstance(rhs.value, ast.Name):
            return rhs.value.id in eff_mod and rhs.attr in ("data_filter", "tar_filter")
        if isinstance(rhs, ast.Name):
            return rhs.id in eff_filters
        if (
            "getattr" not in eff_sh_builtins
            and isinstance(rhs, ast.Call)
            and isinstance(rhs.func, ast.Name)
            and rhs.func.id == "getattr"
            and not rhs.keywords
            and len(rhs.args) in (2, 3)
            and isinstance(rhs.args[0], ast.Name)
            and rhs.args[0].id in eff_mod
            and isinstance(rhs.args[1], ast.Constant)
            and isinstance(rhs.args[1].value, str)
            and rhs.args[1].value in ("data_filter", "tar_filter")
            and (len(rhs.args) == 2 or not any(isinstance(n, ast.NamedExpr) for n in _tree_walk.walk(rhs.args[2])))
        ):
            return True
        return False

    def _is_pep706_hasattr_test(self, test: ast.expr, eff_mod: set[str], eff_sh_builtins: set[str]) -> bool:
        return (
            not self.filter_attrs_mutated
            and "hasattr" not in eff_sh_builtins
            and isinstance(test, ast.Call)
            and isinstance(test.func, ast.Name)
            and test.func.id == "hasattr"
            and not test.keywords
            and len(test.args) == 2
            and isinstance(test.args[0], ast.Name)
            and test.args[0].id in eff_mod
            and isinstance(test.args[1], ast.Constant)
            and isinstance(test.args[1].value, str)
            and test.args[1].value in ("data_filter", "tar_filter")
        )

    def _branch_safe_extract_receivers(
        self, branch_stmts: list[ast.stmt], eff_mod: set[str], eff_filters: set[str], eff_sh_builtins: set[str]
    ) -> set[str]:
        recvs: set[str] = set()
        for en in _collect_expr_nodes_in_scope(branch_stmts):
            if (
                isinstance(en, ast.Call)
                and isinstance(en.func, ast.Attribute)
                and en.func.attr in ("extractall", "extract")
                and isinstance(en.func.value, ast.Name)
            ):
                for kw in en.keywords:
                    if kw.arg == "filter":
                        if (
                            isinstance(kw.value, ast.Constant)
                            and isinstance(kw.value.value, str)
                            and kw.value.value in ("data", "tar")
                        ) or self._is_safe_pep706_rhs(kw.value, eff_mod, eff_filters, eff_sh_builtins):
                            recvs.add(en.func.value.id)
                            break
        return recvs

    def _mark_fallback_extract_calls(self, branch_stmts: list[ast.stmt], safe_recvs: set[str]) -> None:
        if not safe_recvs:
            return
        for en in _collect_expr_nodes_in_scope(branch_stmts):
            if (
                isinstance(en, ast.Call)
                and isinstance(en.func, ast.Attribute)
                and en.func.attr in ("extractall", "extract")
                and isinstance(en.func.value, ast.Name)
                and en.func.value.id in safe_recvs
                and not any(kw.arg == "filter" for kw in en.keywords)
            ):
                self.pep706_filtered_extract_call_ids.add(id(en))

    def _eval_pep706_expr(
        self,
        node: ast.AST,
        cur: set[str],
        comp_shadowed: frozenset[str],
        flags: set[str] | None = None,
    ) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return
        if isinstance(node, ast.Lambda):
            for d in node.args.defaults:
                self._eval_pep706_expr(d, cur, comp_shadowed, flags)
            for d in node.args.kw_defaults:
                if d is not None:
                    self._eval_pep706_expr(d, cur, comp_shadowed, flags)
            return
        if isinstance(node, ast.GeneratorExp):
            if node.generators:
                self._eval_pep706_expr(node.generators[0].iter, cur, comp_shadowed, flags)
            for sn in _tree_walk.walk(node):
                if isinstance(sn, ast.NamedExpr) and isinstance(sn.target, ast.Name):
                    cur.discard(sn.target.id)
                    if flags is not None:
                        flags.discard(sn.target.id)
                elif (
                    isinstance(sn, ast.Attribute)
                    and sn.attr == "extraction_filter"
                    and isinstance(sn.ctx, (ast.Store, ast.Del))
                    and isinstance(sn.value, ast.Name)
                ):
                    cur.discard(sn.value.id)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp)):
            cur_sh = set(comp_shadowed)
            for gen in node.generators:
                self._eval_pep706_expr(gen.iter, cur, frozenset(cur_sh), flags)
                _invalidate_attr_store_targets(gen.target, cur)
                cur_sh.update(_target_store_names(gen.target))
                for if_e in gen.ifs:
                    self._eval_pep706_expr(if_e, cur, frozenset(cur_sh), flags)
            if isinstance(node, ast.DictComp):
                self._eval_pep706_expr(node.key, cur, frozenset(cur_sh), flags)
                self._eval_pep706_expr(node.value, cur, frozenset(cur_sh), flags)
            else:
                self._eval_pep706_expr(node.elt, cur, frozenset(cur_sh), flags)
            return
        if isinstance(node, ast.NamedExpr):
            self._eval_pep706_expr(node.value, cur, comp_shadowed, flags)
            if isinstance(node.target, ast.Name):
                cur.discard(node.target.id)
                if flags is not None:
                    flags.discard(node.target.id)
            return
        if isinstance(node, ast.Call):
            self._eval_pep706_expr(node.func, cur, comp_shadowed, flags)
            for a in node.args:
                self._eval_pep706_expr(a, cur, comp_shadowed, flags)
            for kw in node.keywords:
                self._eval_pep706_expr(kw.value, cur, comp_shadowed, flags)
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr in ("extractall", "extract")
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in cur
                and node.func.value.id not in comp_shadowed
            ):
                self.pep706_filtered_extract_call_ids.add(id(node))
            return
        for ch in _tree_walk.iter_child_nodes(node):
            self._eval_pep706_expr(ch, cur, comp_shadowed, flags)

    def _walk_pep706_stmts(
        self,
        stmt_list: list[ast.stmt],
        cur: set[str],
        *,
        hasattr_flags: set[str] | None,
        local_all_bound: set[str],
        untrackable_flags: set[str],
        untrackable_pep706: set[str],
        eff_mod: set[str],
        eff_filters: set[str],
        eff_sh_builtins: set[str],
    ) -> set[str]:
        kw = dict(
            local_all_bound=local_all_bound,
            untrackable_flags=untrackable_flags,
            untrackable_pep706=untrackable_pep706,
            eff_mod=eff_mod,
            eff_filters=eff_filters,
            eff_sh_builtins=eff_sh_builtins,
        )
        cur = set(cur) - untrackable_pep706
        flags: set[str] = set(hasattr_flags or set()) - untrackable_flags
        for st in stmt_list:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in st.decorator_list:
                    self._eval_pep706_expr(dec, cur, frozenset(), flags)
                for d in st.args.defaults:
                    self._eval_pep706_expr(d, cur, frozenset(), flags)
                for d in st.args.kw_defaults:
                    if d is not None:
                        self._eval_pep706_expr(d, cur, frozenset(), flags)
                cur.discard(st.name)
                flags.discard(st.name)
                continue
            if isinstance(st, ast.ClassDef):
                for dec in st.decorator_list:
                    self._eval_pep706_expr(dec, cur, frozenset(), flags)
                for b in st.bases:
                    self._eval_pep706_expr(b, cur, frozenset(), flags)
                for k in st.keywords:
                    self._eval_pep706_expr(k.value, cur, frozenset(), flags)
                cur.discard(st.name)
                flags.discard(st.name)
                continue
            if isinstance(st, ast.Assign):
                self._eval_pep706_expr(st.value, cur, frozenset(), flags)
                safe_rhs = self._is_safe_pep706_rhs(st.value, eff_mod, eff_filters, eff_sh_builtins)
                is_hasattr_rhs = self._is_pep706_hasattr_test(st.value, eff_mod, eff_sh_builtins)
                for tgt in st.targets:
                    if (
                        isinstance(tgt, ast.Attribute)
                        and tgt.attr == "extraction_filter"
                        and isinstance(tgt.value, ast.Name)
                    ):
                        if safe_rhs and tgt.value.id in local_all_bound and tgt.value.id not in untrackable_pep706:
                            cur.add(tgt.value.id)
                        else:
                            cur.discard(tgt.value.id)
                    elif (
                        isinstance(tgt, ast.Name)
                        and is_hasattr_rhs
                        and tgt.id in local_all_bound
                        and tgt.id not in untrackable_flags
                    ):
                        cur.discard(tgt.id)
                        flags.add(tgt.id)
                    else:
                        _invalidate_attr_store_targets(tgt, cur)
                        for nm in _target_store_names(tgt):
                            flags.discard(nm)
                continue
            if isinstance(st, ast.AnnAssign):
                if st.value is not None:
                    self._eval_pep706_expr(st.value, cur, frozenset(), flags)
                if (
                    isinstance(st.target, ast.Attribute)
                    and st.target.attr == "extraction_filter"
                    and isinstance(st.target.value, ast.Name)
                ):
                    if (
                        st.value is not None
                        and self._is_safe_pep706_rhs(st.value, eff_mod, eff_filters, eff_sh_builtins)
                        and st.target.value.id in local_all_bound
                        and st.target.value.id not in untrackable_pep706
                    ):
                        cur.add(st.target.value.id)
                    else:
                        cur.discard(st.target.value.id)
                elif (
                    isinstance(st.target, ast.Name)
                    and st.value is not None
                    and self._is_pep706_hasattr_test(st.value, eff_mod, eff_sh_builtins)
                    and st.target.id in local_all_bound
                    and st.target.id not in untrackable_flags
                ):
                    cur.discard(st.target.id)
                    flags.add(st.target.id)
                else:
                    _invalidate_attr_store_targets(st.target, cur)
                    for nm in _target_store_names(st.target):
                        flags.discard(nm)
                continue
            if isinstance(st, ast.AugAssign):
                self._eval_pep706_expr(st.value, cur, frozenset(), flags)
                _invalidate_attr_store_targets(st.target, cur)
                for nm in _target_store_names(st.target):
                    flags.discard(nm)
                continue
            if isinstance(st, ast.Delete):
                for dt in st.targets:
                    _invalidate_attr_store_targets(dt, cur)
                    for nm in _target_store_names(dt):
                        flags.discard(nm)
                continue
            if isinstance(st, (ast.With, ast.AsyncWith)):
                for wi in st.items:
                    self._eval_pep706_expr(wi.context_expr, cur, frozenset(), flags)
                    if wi.optional_vars is not None:
                        _invalidate_attr_store_targets(wi.optional_vars, cur)
                        for nm in _target_store_names(wi.optional_vars):
                            flags.discard(nm)
                pre_with = set(cur)
                body_inv = _collect_invalidated_vars(st.body)
                body_out = self._walk_pep706_stmts(st.body, set(cur), hasattr_flags=flags, **kw)
                cur = (pre_with & body_out) - body_inv
                flags -= body_inv
                continue
            if isinstance(st, ast.If):
                self._eval_pep706_expr(st.test, cur, frozenset(), flags)
                b_out = self._walk_pep706_stmts(st.body, set(cur), hasattr_flags=flags, **kw)
                e_out = self._walk_pep706_stmts(st.orelse, set(cur), hasattr_flags=flags, **kw)
                test_is_hasattr = self._is_pep706_hasattr_test(st.test, eff_mod, eff_sh_builtins) or (
                    isinstance(st.test, ast.Name) and st.test.id in flags
                )
                neg_test_is_hasattr = (
                    isinstance(st.test, ast.UnaryOp)
                    and isinstance(st.test.op, ast.Not)
                    and (
                        self._is_pep706_hasattr_test(st.test.operand, eff_mod, eff_sh_builtins)
                        or (isinstance(st.test.operand, ast.Name) and st.test.operand.id in flags)
                    )
                )
                if test_is_hasattr and st.orelse:
                    self._mark_fallback_extract_calls(
                        st.orelse, self._branch_safe_extract_receivers(st.body, eff_mod, eff_filters, eff_sh_builtins)
                    )
                elif neg_test_is_hasattr and st.orelse:
                    self._mark_fallback_extract_calls(
                        st.body, self._branch_safe_extract_receivers(st.orelse, eff_mod, eff_filters, eff_sh_builtins)
                    )
                if (
                    test_is_hasattr
                    and not st.orelse
                    and len(st.body) == 1
                    and isinstance(st.body[0], ast.Assign)
                    and all(
                        isinstance(t, ast.Attribute)
                        and t.attr == "extraction_filter"
                        and isinstance(t.value, ast.Name)
                        for t in st.body[0].targets
                    )
                    and self._is_safe_pep706_rhs(st.body[0].value, eff_mod, eff_filters, eff_sh_builtins)
                ):
                    cur = b_out
                else:
                    cur = b_out & e_out
                flags -= _collect_invalidated_vars(st.body + st.orelse)
                continue
            if isinstance(st, (ast.For, ast.AsyncFor)):
                self._eval_pep706_expr(st.iter, cur, frozenset(), flags)
                loop_inv = _collect_invalidated_vars(st.body) | set(_target_store_names(st.target))
                for inner in _tree_walk.walk(st.target):
                    if isinstance(inner, ast.Attribute) and inner.attr == "extraction_filter" and isinstance(inner.value, ast.Name):
                        loop_inv.add(inner.value.id)
                loop_in = cur - loop_inv
                loop_flags = flags - loop_inv
                self._walk_pep706_stmts(st.body, set(loop_in), hasattr_flags=loop_flags, **kw)
                if st.orelse:
                    e_out = self._walk_pep706_stmts(st.orelse, set(loop_in), hasattr_flags=loop_flags, **kw)
                    cur = loop_in & e_out
                else:
                    cur = loop_in
                flags = loop_flags - _collect_invalidated_vars(st.orelse)
                continue
            if isinstance(st, ast.While):
                loop_inv = _collect_invalidated_vars(st.body) | _collect_invalidated_vars([ast.Expr(st.test)])
                loop_in = cur - loop_inv
                loop_flags = flags - loop_inv
                self._eval_pep706_expr(st.test, set(loop_in), frozenset(), set(loop_flags))
                self._walk_pep706_stmts(st.body, set(loop_in), hasattr_flags=loop_flags, **kw)
                if st.orelse:
                    e_out = self._walk_pep706_stmts(st.orelse, set(loop_in), hasattr_flags=loop_flags, **kw)
                    cur = loop_in & e_out
                else:
                    cur = loop_in
                flags = loop_flags - _collect_invalidated_vars(st.orelse)
                continue
            if isinstance(st, self.try_types):
                pre_try = set(cur)
                body_inv = _collect_invalidated_vars(st.body)
                t_out = self._walk_pep706_stmts(st.body, set(pre_try), hasattr_flags=flags, **kw)
                self._walk_pep706_stmts(st.orelse, set(t_out), hasattr_flags=flags - body_inv, **kw)
                h_base = pre_try - body_inv
                h_flags_base = flags - body_inv
                is_try_star = hasattr(ast, "TryStar") and isinstance(st, ast.TryStar)
                cum_type_inv: set[str] = set()
                for h in st.handlers:
                    h_in = h_base - cum_type_inv
                    h_flags_in = h_flags_base - cum_type_inv
                    if h.type is not None:
                        self._eval_pep706_expr(h.type, h_in, frozenset(), h_flags_in)
                        cum_type_inv |= _collect_invalidated_vars([ast.Expr(h.type)])
                    if h.name:
                        h_in.discard(h.name)
                        h_flags_in.discard(h.name)
                    self._walk_pep706_stmts(h.body, h_in, hasattr_flags=h_flags_in, **kw)
                    if is_try_star:
                        if h.name:
                            cum_type_inv.add(h.name)
                        cum_type_inv |= _collect_invalidated_vars(h.body)
                all_inv = body_inv | cum_type_inv | _collect_invalidated_vars([s for h in st.handlers for s in h.body] + st.orelse)
                after_try = pre_try - all_inv
                flags -= all_inv
                cur = self._walk_pep706_stmts(st.finalbody, after_try, hasattr_flags=flags, **kw) if st.finalbody else after_try
                flags -= _collect_invalidated_vars(st.finalbody)
                continue
            if hasattr(st, "cases"):
                self._eval_pep706_expr(st.subject, cur, frozenset(), flags)
                branch_outs: list[set[str]] = [set(cur)]
                pat_captured: set[str] = set()
                cum_guard_inv: set[str] = set()
                for mc in getattr(st, "cases", []):
                    c_in = set(cur) - cum_guard_inv - pat_captured
                    c_flags = set(flags) - cum_guard_inv - pat_captured
                    for pat_node in _tree_walk.walk(mc.pattern):
                        for pat_attr in ("name", "rest"):
                            pv = getattr(pat_node, pat_attr, None)
                            if isinstance(pv, str) and type(pat_node).__name__ in ("MatchAs", "MatchStar", "MatchMapping"):
                                pat_captured.add(pv)
                                c_in.discard(pv)
                                c_flags.discard(pv)
                    if mc.guard is not None:
                        self._eval_pep706_expr(mc.guard, c_in, frozenset(), c_flags)
                        cum_guard_inv |= _collect_invalidated_vars([ast.Expr(mc.guard)])
                    branch_outs.append(self._walk_pep706_stmts(mc.body, c_in, hasattr_flags=c_flags, **kw))
                cur = set.intersection(*branch_outs) - pat_captured - cum_guard_inv
                flags -= pat_captured | cum_guard_inv | _collect_invalidated_vars([s for mc in getattr(st, "cases", []) for s in mc.body])
                continue
            if isinstance(st, (ast.Import, ast.ImportFrom)):
                for al in st.names:
                    if al.name == "*":
                        cur.clear()
                        flags.clear()
                    else:
                        nm = al.asname or al.name.split(".", 1)[0]
                        cur.discard(nm)
                        flags.discard(nm)
                continue
            for ch in _tree_walk.iter_child_nodes(st):
                self._eval_pep706_expr(ch, cur, frozenset(), flags)
        return cur

    def analyze_scope(
        self,
        stmts: list[ast.stmt],
        param_names: set[str],
        enc_mod_aliases: set[str],
        enc_fn_aliases: set[str],
        enc_tar_vars: set[str],
        *,
        is_module_scope: bool = False,
        is_class_scope: bool = False,
        extra_non_tar_names: set[str] | None = None,
        enc_filter_aliases: set[str] | None = None,
        enc_shadowed_builtins: set[str] | None = None,
    ) -> None:
        scope_stmts = _collect_scope_stmts(stmts, self.try_types)
        (
            local_mod_imports,
            local_fn_imports,
            local_filter_imports,
            local_non_tar_import_names,
            local_all_bound,
            local_non_tar_vars,
            has_local_wildcard,
            tar_candidates,
        ) = self._discover_scope_bindings(stmts, scope_stmts, param_names, is_module_scope, extra_non_tar_names)

        enc_filters = set(enc_filter_aliases or set())
        enc_sh_builtins = set(enc_shadowed_builtins or set())
        role_conflict = (
            (local_mod_imports & local_fn_imports)
            | (local_mod_imports & local_filter_imports)
            | (local_fn_imports & local_filter_imports)
        )
        if has_local_wildcard:
            eff_mod: set[str] = set()
            eff_fn: set[str] = set()
            eff_filters: set[str] = set()
            eff_sh_builtins: set[str] = set(_PEP706_BUILTINS)
            inherited_tar: set[str] = set()
        else:
            eff_mod = ((enc_mod_aliases - local_all_bound) | local_mod_imports) - local_non_tar_import_names - role_conflict
            eff_fn = ((enc_fn_aliases - local_all_bound) | local_fn_imports) - local_non_tar_import_names - role_conflict
            eff_filters = ((enc_filters - local_all_bound) | local_filter_imports) - local_non_tar_import_names - role_conflict
            eff_mod -= param_names
            eff_fn -= param_names
            eff_filters -= param_names
            eff_sh_builtins = (
                enc_sh_builtins
                | (local_all_bound & _PEP706_BUILTINS)
                | (self.tar_global_mutated & _PEP706_BUILTINS)
            )
            inherited_tar = enc_tar_vars - local_all_bound

        cand_by_name: dict[str, list[ast.expr]] = {}
        for nm, rhs in tar_candidates:
            cand_by_name.setdefault(nm, []).append(rhs)

        pure_tar = self._compute_pure_tar(inherited_tar, local_non_tar_vars, cand_by_name, eff_mod, eff_fn)
        untrackable_flags, untrackable_pep706 = self._compute_untrackable_vars(
            stmts,
            scope_stmts,
            is_module_scope,
            extra_non_tar_names,
            local_all_bound,
            local_non_tar_vars,
            cand_by_name,
            eff_mod,
            eff_fn,
        )
        self._walk_pep706_stmts(
            stmts,
            set(),
            hasattr_flags=None,
            local_all_bound=local_all_bound,
            untrackable_flags=untrackable_flags,
            untrackable_pep706=untrackable_pep706,
            eff_mod=eff_mod,
            eff_filters=eff_filters,
            eff_sh_builtins=eff_sh_builtins,
        )

        child_enc_mod = enc_mod_aliases if is_class_scope else eff_mod
        child_enc_fn = enc_fn_aliases if is_class_scope else eff_fn
        child_enc_tar = enc_tar_vars if is_class_scope else pure_tar
        child_enc_filters = enc_filters if is_class_scope else eff_filters
        child_enc_sh_builtins = enc_sh_builtins if is_class_scope else eff_sh_builtins

        for st in scope_stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in st.decorator_list:
                    self._scan_exprs_for_extract(dec, frozenset(), pure_tar, eff_mod, eff_fn)
                for d in st.args.defaults:
                    self._scan_exprs_for_extract(d, frozenset(), pure_tar, eff_mod, eff_fn)
                for d in st.args.kw_defaults:
                    if d is not None:
                        self._scan_exprs_for_extract(d, frozenset(), pure_tar, eff_mod, eff_fn)
                child_params = {
                    a.arg
                    for a in (
                        st.args.posonlyargs
                        + st.args.args
                        + st.args.kwonlyargs
                        + ([st.args.vararg] if st.args.vararg else [])
                        + ([st.args.kwarg] if st.args.kwarg else [])
                    )
                }
                child_nonlocal_mut: set[str] = set()
                for nested_n in _tree_walk.walk(st):
                    if nested_n is not st and isinstance(nested_n, ast.Nonlocal):
                        child_nonlocal_mut.update(nested_n.names)
                self.analyze_scope(
                    st.body,
                    child_params,
                    child_enc_mod,
                    child_enc_fn,
                    child_enc_tar,
                    extra_non_tar_names=child_nonlocal_mut,
                    enc_filter_aliases=child_enc_filters,
                    enc_shadowed_builtins=child_enc_sh_builtins,
                )
            elif isinstance(st, ast.ClassDef):
                for dec in st.decorator_list:
                    self._scan_exprs_for_extract(dec, frozenset(), pure_tar, eff_mod, eff_fn)
                for b in st.bases:
                    self._scan_exprs_for_extract(b, frozenset(), pure_tar, eff_mod, eff_fn)
                for kw_node in st.keywords:
                    self._scan_exprs_for_extract(kw_node.value, frozenset(), pure_tar, eff_mod, eff_fn)
                self.analyze_scope(
                    st.body,
                    set(),
                    child_enc_mod,
                    child_enc_fn,
                    child_enc_tar,
                    is_class_scope=True,
                    enc_filter_aliases=child_enc_filters,
                    enc_shadowed_builtins=child_enc_sh_builtins,
                )
            else:
                for child in _tree_walk.iter_child_nodes(st):
                    if isinstance(child, (ast.stmt, ast.ExceptHandler)) or type(child).__name__ == "match_case":
                        continue
                    self._scan_exprs_for_extract(child, frozenset(), pure_tar, eff_mod, eff_fn)


def analyze_tarfile_scopes(tree: ast.Module, try_types: tuple[type, ...]) -> TarfileAnalysisResult:
    has_tarfile_import = False
    has_extract_call = False
    for node in _tree_walk.walk(tree):
        nt = type(node)
        if nt is ast.Import:
            for al in node.names:
                if al.name == "tarfile":
                    has_tarfile_import = True
                    break
        elif nt is ast.ImportFrom and node.level == 0 and node.module == "tarfile":
            has_tarfile_import = True
        elif nt is ast.Call:
            fn = node.func
            if type(fn) is ast.Attribute and (fn.attr == "extract" or fn.attr == "extractall"):
                has_extract_call = True
        if has_tarfile_import and has_extract_call:
            break
    if not (has_tarfile_import and has_extract_call):
        return TarfileAnalysisResult(set(), set(), set())
    analyzer = _TarfileScopeAnalyzer(tree, try_types)
    analyzer.analyze_scope(tree.body, set(), set(), set(), set(), is_module_scope=True)
    return TarfileAnalysisResult(
        exact_extract_call_ids=analyzer.exact_extract_call_ids,
        exact_extractall_call_ids=analyzer.exact_extractall_call_ids,
        pep706_filtered_extract_call_ids=analyzer.pep706_filtered_extract_call_ids,
    )
