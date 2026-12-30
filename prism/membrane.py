"""Pure-stdlib AST Membrane Detector & Valence-0 Scope Router (`prism.membrane`).

Maps a codebase's architectural boundaries without any LLM calls, external dependencies,
or repository-specific hints, partitioning structural seams into the Membrane Triple:

  - **Exterior (`E_M`):** Parent base classes calling overridden leaves, shared state/registry
    modules ranked strictly by intra-repo AST import fan-in.
  - **Boundary (`∂M`):** Public & `@abstractmethod` ABI contracts that subtrees plug into
    and that must not be silently renamed or broken.
  - **Interior (`I_M`):** Concrete leaf spans where silent non-raising defects hide.

`extract_membrane(...)` runs in-memory (`<1 ms` on focused subtrees) over already-loaded
sources; `extract_membrane_from_repo(...)` safely scans local Python files under a repo root
using TOCTOU-safe `dir_fd` + `O_NOFOLLOW` traversal, unconditional sensitive-path deny-lists
(with full parent-root path context), incremental per-file/aggregate byte ceilings (charging
every byte read and deduplicating hardlinks before reading), and single-pass exact Python AST
indexing with O(imports + classes) statement-ordered binding histories and persistent DAG-safe
re-export memoization (skeletonizing only focused and ancestor seam files). Also provides
deterministic `<1 ms` scope routing (`recommend_scope`: `surgical` vs `wide`) so Lost-Wax
Reasoning (`prism reason --membrane --scope auto|surgical|wide`) matches its blast radius
before casting.
"""
from __future__ import annotations

import ast
from bisect import bisect_left
from collections import OrderedDict, deque
import errno
import hashlib
import os
from pathlib import Path
import re
import stat
from typing import Any, Callable, Iterator, Mapping, Sequence

from prism.security_gate import _matches_deny_list
from prism.skeleton import extract_file_skeleton, hydrate_spans

__all__ = [
    "SCOPE_CHOICES",
    "extract_membrane",
    "extract_membrane_from_repo",
    "recommend_scope",
]

SCOPE_CHOICES: tuple[str, ...] = ("auto", "surgical", "wide")

_SKIP_DIRS: frozenset[str] = frozenset({
    ".git", ".hg", ".svn", ".venv", "venv", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".tox", ".eggs", "__pycache__", "node_modules",
    "examples", "docs", "scripts", "bench", "benchmarks", "build", "dist",
    "site", "notes", "assets",
})

_WIDE_TASK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("deprecation_or_migration", re.compile(r"\b(deprecat\w*|migrat\w*|drop\s+support|remove\s+deprecated)\b", re.IGNORECASE)),
    ("cross_module_refactor", re.compile(r"\b(refactor\w*|restructur\w*|consolidat\w*|unif\w*|sweep|rename\w*\s+across)\b", re.IGNORECASE)),
    ("shared_architecture", re.compile(r"\b(across\s+all|every\s+subclass|all\s+subclasses|all\s+transports|shared\s+index|shared\s+registry|plugin\s+registry|multi[- ]file)\b", re.IGNORECASE)),
)

_SURGICAL_TASK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("targeted_bugfix", re.compile(r"\b(fix\b|bug\b|crash\w*|regression|edge\s+case|typo|off[- ]by[- ]one|null|none|empty)\b", re.IGNORECASE)),
    ("error_or_grammar_contract", re.compile(r"\b(error\s+message|invalid\s+syntax|caret|tokenizer|parser\s+error|reject\w*|escape|security|injection)\b", re.IGNORECASE)),
)

_STOP_QUERY: frozenset[str] = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "self", "def", "class",
    "import", "test", "tests", "true", "false", "none", "return", "when", "into",
})

_BUILTIN_BASES: frozenset[str] = frozenset({
    "object", "ABC", "Generic", "Protocol", "Exception", "BaseException",
    "RuntimeError", "ValueError", "TypeError", "KeyError", "OSError",
    "Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "NamedTuple", "TypedDict",
    "dict", "list", "tuple", "set", "frozenset", "str", "int", "float", "bytes", "type",
})

_TRUNC_SUFFIX = "\n... [truncated]"
_AST_CACHE_MAX_ENTRIES = 1024
_READ_CHUNK_BYTES = 65536
_STAR_EXPORTER_BFS_CAP = 64
_STAR_EXPORTER_WORK_CAP = 128
_MOD_EXPORT_CACHE_MAX = 8192
_LOCAL_STAR_REACH_MAX_ENTRIES = 512
_LOCAL_STAR_REACH_MAX_ELEMS = 8192
_MAX_RESOLVE_DEPTH = 512
# Compact per-content AST summary cache: keyed by `(len(src), blake2b16)` with ZERO pre-concatenated `rel::...` strings!
_AST_SUMMARY_CACHE: OrderedDict[tuple[int, bytes], tuple[Any, ...] | None] = OrderedDict()


def _is_test_path(rel: str) -> bool:
    p = Path(rel)
    parts = [x.lower() for x in p.parts]
    return (
        "tests" in parts
        or "test" in parts
        or p.name.lower().startswith("test")
        or p.name.lower().endswith("_test.py")
    )


def _cap_block(text: str, max_chars: int) -> str:
    """Strictly bound *text* to at most *max_chars* characters (including any truncation marker)."""
    limit = max(0, int(max_chars))
    if limit <= 0:
        return ""
    s = str(text or "")
    if len(s) <= limit:
        return s
    if limit <= len(_TRUNC_SUFFIX):
        return s[:limit]
    avail = limit - len(_TRUNC_SUFFIX)
    cut = s.rfind("\n", 0, avail)
    if cut < avail // 2:
        cut = avail
    return s[:cut] + _TRUNC_SUFFIX


def _query_terms(text: str) -> set[str]:
    out: set[str] = set()
    for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", str(text or "")):
        parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|[0-9]+", tok)
        for p in (tok, *parts):
            pl = p.lower()
            if len(pl) >= 3 and pl not in _STOP_QUERY:
                out.add(pl)
    return out


def _extract_base_ref(expr: ast.expr) -> tuple[str | None, str | None]:
    """Unwrap generic subscripts recursively (`pkg.Base[int, str]` -> `('pkg', 'Base')`)."""
    cur: ast.expr = expr
    while isinstance(cur, ast.Subscript):
        cur = cur.value
    if isinstance(cur, ast.Name):
        return (None, cur.id)
    if isinstance(cur, ast.Attribute):
        parts: list[str] = []
        node: ast.expr = cur.value
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            parts.append(node.id)
            parts.reverse()
            return (".".join(parts), cur.attr)
        return (None, cur.attr)
    return (None, None)


def _extract_static_str_seq(expr: ast.expr | None) -> list[str] | None:
    """Extract a static list/tuple/set of string literals (used for `__all__` export restrictions)."""
    if not isinstance(expr, (ast.List, ast.Tuple, ast.Set)):
        return None
    out: list[str] = []
    for elt in expr.elts:
        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
            out.append(elt.value)
        else:
            return None
    return out


def _iter_assigned_names(target: ast.expr) -> Iterator[str]:
    """Iteratively yield bare `ast.Name` identifiers bound by an assignment target (zero Python recursion)."""
    work: list[ast.AST] = [target]
    while work:
        cur = work.pop()
        if isinstance(cur, ast.Name):
            yield cur.id
        elif isinstance(cur, (ast.Tuple, ast.List)):
            for elt in reversed(cur.elts):
                work.append(elt)
        elif isinstance(cur, ast.Starred):
            work.append(cur.value)


def _is_self_subscript_alias(target_name: str, value: ast.expr | None) -> bool:
    """Return True for generic self-specialization like `Base = Base[int]` so existing bindings stay intact."""
    if not isinstance(value, ast.Subscript):
        return False
    cur: ast.expr = value
    while isinstance(cur, ast.Subscript):
        cur = cur.value
    return isinstance(cur, ast.Name) and cur.id == target_name


def _collect_module_stdlib_bindings(tree: ast.Module) -> tuple[dict[str, str], set[str], int, set[str]]:
    """Iteratively scan module-scope bindings once (`O(stmts)`, zero recursion) for stdlib `types`/`typing` origins.

    Returns `(verified_origins, mod_bound_names, last_star_top_idx, tainted_stdlib_mods)`:
      - `verified_origins[local_name]` is one of `"types.GenericAlias"`, `"typing.Generic"`,
        `"module.types"`, `"module.typing"` ONLY when bound exclusively by that stdlib import,
        never rebound/deleted/overwritten anywhere else at module scope, after any module star-import,
        and not belonging to a monkeypatched (`tainted_stdlib_mods`) stdlib module.
      - `mod_bound_names` contains every name bound/deleted at module scope.
      - `tainted_stdlib_mods` contains `"types"` / `"typing"` if any attribute of a `module.types` /
        `module.typing` binding is assigned, augmented, or deleted in the module (blocks method-local re-imports too!).
    """
    origins: dict[str, set[str]] = {}
    max_imp_idx: dict[str, int] = {}
    mod_bound: set[str] = set()
    attr_mutated: list[tuple[str, str, int]] = []
    last_star_top_idx = -1

    def _mark_other(name: str) -> None:
        mod_bound.add(name)
        origins.setdefault(name, set()).add("other")

    def _collect_target_names(node: ast.AST, top_idx: int) -> None:
        t_stack: list[ast.AST] = [node]
        while t_stack:
            cur = t_stack.pop()
            if isinstance(cur, ast.Name):
                _mark_other(cur.id)
            elif isinstance(cur, ast.Attribute):
                if isinstance(cur.value, ast.Name):
                    attr_mutated.append((cur.value.id, cur.attr, top_idx))
                else:
                    _scan_expr_walrus(cur.value)
            elif isinstance(cur, (ast.Tuple, ast.List)):
                t_stack.extend(cur.elts)
            elif isinstance(cur, ast.Starred):
                t_stack.append(cur.value)
            else:
                _scan_expr_walrus(cur)

    def _scan_expr_walrus(root_node: ast.AST) -> None:
        e_stack: list[ast.AST] = [root_node]
        while e_stack:
            cur = e_stack.pop()
            if isinstance(cur, ast.Lambda):
                for d in cur.args.defaults:
                    e_stack.append(d)
                for d in cur.args.kw_defaults:
                    if d is not None:
                        e_stack.append(d)
                continue
            if isinstance(cur, ast.NamedExpr):
                if isinstance(cur.target, ast.Name):
                    _mark_other(cur.target.id)
                e_stack.append(cur.value)
                continue
            e_stack.extend(ast.iter_child_nodes(cur))

    def _scan_nested_def_header(st: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> None:
        for dec in st.decorator_list:
            _scan_expr_walrus(dec)
        if isinstance(st, ast.ClassDef):
            for b in st.bases:
                _scan_expr_walrus(b)
            for kw in st.keywords:
                _scan_expr_walrus(kw.value)
        else:
            for d in st.args.defaults:
                _scan_expr_walrus(d)
            for d in st.args.kw_defaults:
                if d is not None:
                    _scan_expr_walrus(d)
            if st.returns is not None:
                _scan_expr_walrus(st.returns)
            for a in (*st.args.posonlyargs, *st.args.args, *st.args.kwonlyargs):
                if a.annotation is not None:
                    _scan_expr_walrus(a.annotation)
            if st.args.vararg is not None and st.args.vararg.annotation is not None:
                _scan_expr_walrus(st.args.vararg.annotation)
            if st.args.kwarg is not None and st.args.kwarg.annotation is not None:
                _scan_expr_walrus(st.args.kwarg.annotation)

    stmt_stack: list[tuple[ast.stmt, int]] = [
        (top_stmt, top_idx) for top_idx, top_stmt in reversed(list(enumerate(tree.body)))
    ]
    while stmt_stack:
        st, top_idx = stmt_stack.pop()
        if isinstance(st, ast.Import):
            for a in st.names:
                local_name = a.asname or a.name.split(".", 1)[0]
                mod_bound.add(local_name)
                if a.name in ("types", "typing"):
                    origins.setdefault(local_name, set()).add(f"module.{a.name}")
                    max_imp_idx[local_name] = max(max_imp_idx.get(local_name, -1), top_idx)
                else:
                    origins.setdefault(local_name, set()).add("other")
            continue
        if isinstance(st, ast.ImportFrom):
            if st.level == 0 and st.module in ("types", "typing"):
                for a in st.names:
                    if a.name == "*":
                        last_star_top_idx = max(last_star_top_idx, top_idx)
                        continue
                    local_name = a.asname or a.name
                    mod_bound.add(local_name)
                    if (st.module == "types" and a.name == "GenericAlias") or (
                        st.module == "typing" and a.name == "Generic"
                    ):
                        origins.setdefault(local_name, set()).add(f"{st.module}.{a.name}")
                        max_imp_idx[local_name] = max(max_imp_idx.get(local_name, -1), top_idx)
                    else:
                        origins.setdefault(local_name, set()).add("other")
            else:
                for a in st.names:
                    if a.name == "*":
                        last_star_top_idx = max(last_star_top_idx, top_idx)
                    else:
                        _mark_other(a.asname or a.name)
            continue
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            _mark_other(st.name)
            _scan_nested_def_header(st)
            continue
        if isinstance(st, ast.Assign):
            for tgt in st.targets:
                _collect_target_names(tgt, top_idx)
            _scan_expr_walrus(st.value)
            continue
        if isinstance(st, ast.AnnAssign):
            if st.value is not None:
                _collect_target_names(st.target, top_idx)
                _scan_expr_walrus(st.value)
            elif isinstance(st.target, ast.Attribute):
                _scan_expr_walrus(st.target.value)
            elif not isinstance(st.target, ast.Name):
                _scan_expr_walrus(st.target)
            if st.annotation is not None:
                _scan_expr_walrus(st.annotation)
            continue
        if isinstance(st, ast.AugAssign):
            _collect_target_names(st.target, top_idx)
            _scan_expr_walrus(st.value)
            continue
        if isinstance(st, ast.Delete):
            for tgt in st.targets:
                _collect_target_names(tgt, top_idx)
            continue
        if isinstance(st, (ast.For, ast.AsyncFor)):
            _collect_target_names(st.target, top_idx)
            _scan_expr_walrus(st.iter)
        elif isinstance(st, (ast.With, ast.AsyncWith)):
            for it in st.items:
                _scan_expr_walrus(it.context_expr)
                if it.optional_vars is not None:
                    _collect_target_names(it.optional_vars, top_idx)
        elif isinstance(st, (ast.If, ast.While)):
            _scan_expr_walrus(st.test)
        elif isinstance(st, ast.Expr):
            _scan_expr_walrus(st.value)
        elif isinstance(st, ast.Assert):
            _scan_expr_walrus(st.test)
            if st.msg is not None:
                _scan_expr_walrus(st.msg)
        elif isinstance(st, ast.Raise):
            if st.exc is not None:
                _scan_expr_walrus(st.exc)
            if st.cause is not None:
                _scan_expr_walrus(st.cause)
        elif getattr(st, "subject", None) is not None:
            _scan_expr_walrus(st.subject)
        for c in reversed(getattr(st, "cases", None) or ()):
            pat = getattr(c, "pattern", None)
            if pat is not None:
                for pnode in ast.walk(pat):
                    if isinstance(pnode, (ast.MatchAs, ast.MatchStar)) and pnode.name:
                        _mark_other(pnode.name)
                    elif isinstance(pnode, ast.MatchMapping) and pnode.rest:
                        _mark_other(pnode.rest)
            guard = getattr(c, "guard", None)
            if guard is not None:
                _scan_expr_walrus(guard)
            cbody = getattr(c, "body", None)
            if isinstance(cbody, list):
                for child_st in reversed(cbody):
                    stmt_stack.append((child_st, top_idx))
        for h in reversed(getattr(st, "handlers", None) or ()):
            if getattr(h, "type", None) is not None:
                _scan_expr_walrus(h.type)
            if getattr(h, "name", None):
                _mark_other(h.name)
            hbody = getattr(h, "body", None)
            if isinstance(hbody, list):
                for child_st in reversed(hbody):
                    stmt_stack.append((child_st, top_idx))
        for attr in ("finalbody", "orelse", "body"):
            sub = getattr(st, attr, None)
            if isinstance(sub, list):
                for child_st in reversed(sub):
                    stmt_stack.append((child_st, top_idx))

    first_taint_idx: dict[str, int] = {}
    for nm, attr, t_idx in attr_mutated:
        nm_origs = origins.get(nm, ())
        if attr == "GenericAlias" and "module.types" in nm_origs:
            first_taint_idx["types"] = min(first_taint_idx.get("types", 10**9), t_idx)
        elif attr == "Generic" and "module.typing" in nm_origs:
            first_taint_idx["typing"] = min(first_taint_idx.get("typing", 10**9), t_idx)
    tainted_stdlib_mods = set(first_taint_idx.keys())

    verified: dict[str, str] = {}
    for nm, vals in origins.items():
        if len(vals) == 1:
            only = next(iter(vals))
            m_idx = max_imp_idx.get(nm, -1)
            if only != "other" and m_idx > last_star_top_idx:
                if only == "module.types" and "types" in tainted_stdlib_mods:
                    continue
                if only == "module.typing" and "typing" in tainted_stdlib_mods:
                    continue
                if only == "types.GenericAlias" and m_idx >= first_taint_idx.get("types", 10**9):
                    continue
                if only == "typing.Generic" and m_idx >= first_taint_idx.get("typing", 10**9):
                    continue
                verified[nm] = only
    return verified, mod_bound, last_star_top_idx, tainted_stdlib_mods


def _is_delegating_class_getitem(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    class_name: str,
    stdlib_origins: Mapping[str, str],
    mod_bound: set[str],
    last_star_top_idx: int,
    tainted_stdlib_mods: set[str],
) -> bool:
    """Iteratively check (zero recursion) whether `__class_getitem__` strictly delegates to verified stdlib generic machinery.

    Rejects `async def`, generators, `@staticmethod` / non-`classmethod` decorators, formal-parameter or
    local rebinding of `cls` / `super` / stdlib symbols (including `match` guards and nested def/class
    enclosing-scope headers), unverified/shadowed/monkeypatched `Generic`/`GenericAlias`/`types`/`typing`,
    and non-standard `super(...)` / `GenericAlias(...)` arguments, while allowing `cls.attr = ...`, verified
    method-local stdlib imports, and comprehension-scoped loop targets (`for cls in ...`).
    """
    if not isinstance(fn_node, ast.FunctionDef):
        return False
    for dec in fn_node.decorator_list:
        if not (isinstance(dec, ast.Name) and dec.id == "classmethod" and "classmethod" not in mod_bound and last_star_top_idx == -1):
            return False

    pos_args = list(fn_node.args.posonlyargs) + list(fn_node.args.args)
    if not pos_args:
        return False
    cls_param = pos_args[0].arg

    returns: list[ast.Return] = []
    fn_bound: set[str] = set()
    local_origins: dict[str, set[str]] = {}
    local_attr_mutated: set[tuple[str, str]] = set()
    aborted = False

    def _mark_local_other(name: str) -> None:
        fn_bound.add(name)
        local_origins.setdefault(name, set()).add("other")

    # Seed `fn_bound` with all formal parameters except `cls_param` so parameter shadows (e.g. `GA=...`, `super=...`) cannot spoof!
    for param in (*pos_args[1:], *fn_node.args.kwonlyargs):
        _mark_local_other(param.arg)
    if fn_node.args.vararg is not None:
        _mark_local_other(fn_node.args.vararg.arg)
    if fn_node.args.kwarg is not None:
        _mark_local_other(fn_node.args.kwarg.arg)

    def _scan_expr(root_expr: ast.AST, *, in_comp: bool = False) -> None:
        nonlocal aborted
        if aborted:
            return
        e_stack: list[tuple[ast.AST, bool]] = [(root_expr, in_comp)]
        while e_stack:
            expr, cur_comp = e_stack.pop()
            if isinstance(expr, (ast.Yield, ast.YieldFrom)):
                if not cur_comp:
                    aborted = True
                    return
                continue
            if isinstance(expr, ast.Lambda):
                for d in expr.args.defaults:
                    e_stack.append((d, cur_comp))
                for d in expr.args.kw_defaults:
                    if d is not None:
                        e_stack.append((d, cur_comp))
                continue
            if isinstance(expr, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                # Only the outermost generator's `iter` evaluates in the enclosing scope; comprehension targets stay local,
                # while PEP 572 `NamedExpr` anywhere inside binds in the enclosing function scope!
                gens = expr.generators
                if gens:
                    e_stack.append((gens[0].iter, cur_comp))
                    for g_i, g in enumerate(gens):
                        if g_i > 0:
                            e_stack.append((g.iter, True))
                        e_stack.append((g.target, True))
                        for cond in g.ifs:
                            e_stack.append((cond, True))
                if isinstance(expr, ast.DictComp):
                    e_stack.append((expr.key, True))
                    e_stack.append((expr.value, True))
                else:
                    e_stack.append((expr.elt, True))
                continue
            if isinstance(expr, ast.NamedExpr):
                if isinstance(expr.target, ast.Name):
                    _mark_local_other(expr.target.id)
                e_stack.append((expr.value, cur_comp))
                continue
            if not cur_comp:
                if isinstance(expr, ast.Name) and isinstance(expr.ctx, (ast.Store, ast.Del)):
                    _mark_local_other(expr.id)
                    continue
                if isinstance(expr, ast.Attribute) and isinstance(expr.ctx, (ast.Store, ast.Del)):
                    if expr.attr == "__class_getitem__":
                        aborted = True
                        return
                    if isinstance(expr.value, ast.Name):
                        if expr.value.id != cls_param:
                            local_attr_mutated.add((expr.value.id, expr.attr))
                    else:
                        e_stack.append((expr.value, False))
                    continue
            for child in ast.iter_child_nodes(expr):
                e_stack.append((child, cur_comp))

    def _scan_nested_header(st: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> None:
        for dec in st.decorator_list:
            _scan_expr(dec)
        if isinstance(st, ast.ClassDef):
            for b in st.bases:
                _scan_expr(b)
            for kw in st.keywords:
                _scan_expr(kw.value)
        else:
            for d in st.args.defaults:
                _scan_expr(d)
            for d in st.args.kw_defaults:
                if d is not None:
                    _scan_expr(d)
            if st.returns is not None:
                _scan_expr(st.returns)
            for a in (*st.args.posonlyargs, *st.args.args, *st.args.kwonlyargs):
                if a.annotation is not None:
                    _scan_expr(a.annotation)
            if st.args.vararg is not None and st.args.vararg.annotation is not None:
                _scan_expr(st.args.vararg.annotation)
            if st.args.kwarg is not None and st.args.kwarg.annotation is not None:
                _scan_expr(st.args.kwarg.annotation)

    b_stack: list[ast.stmt] = list(reversed(fn_node.body))
    while b_stack and not aborted:
        st = b_stack.pop()
        if isinstance(st, ast.Return):
            returns.append(st)
            if st.value is not None:
                _scan_expr(st.value)
            continue
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            _mark_local_other(st.name)
            _scan_nested_header(st)
            continue
        if isinstance(st, ast.Import):
            for a in st.names:
                ln = a.asname or a.name.split(".", 1)[0]
                fn_bound.add(ln)
                if a.name in ("types", "typing"):
                    local_origins.setdefault(ln, set()).add(f"module.{a.name}")
                else:
                    local_origins.setdefault(ln, set()).add("other")
            continue
        if isinstance(st, ast.ImportFrom):
            if st.level == 0 and st.module in ("types", "typing"):
                for a in st.names:
                    if a.name == "*":
                        aborted = True
                        break
                    ln = a.asname or a.name
                    fn_bound.add(ln)
                    if (st.module == "types" and a.name == "GenericAlias") or (
                        st.module == "typing" and a.name == "Generic"
                    ):
                        local_origins.setdefault(ln, set()).add(f"{st.module}.{a.name}")
                    else:
                        local_origins.setdefault(ln, set()).add("other")
            else:
                for a in st.names:
                    if a.name == "*":
                        aborted = True
                        break
                    _mark_local_other(a.asname or a.name)
            continue
        if isinstance(st, (ast.Global, ast.Nonlocal)):
            for nm in st.names:
                _mark_local_other(nm)
            continue
        if isinstance(st, ast.AnnAssign):
            if st.value is not None:
                _scan_expr(st.target)
                _scan_expr(st.value)
            elif isinstance(st.target, ast.Name):
                _mark_local_other(st.target.id)
            elif isinstance(st.target, ast.Attribute):
                _scan_expr(st.target.value)
            else:
                _scan_expr(st.target)
            if st.annotation is not None:
                _scan_expr(st.annotation)
            continue
        for field_name, field_val in ast.iter_fields(st):
            if field_name in ("body", "orelse", "finalbody", "handlers", "cases"):
                continue
            if isinstance(field_val, ast.AST):
                _scan_expr(field_val)
            elif isinstance(field_val, list):
                for item in field_val:
                    if isinstance(item, ast.AST):
                        _scan_expr(item)
            if aborted:
                break
        if aborted:
            break
        for c in reversed(getattr(st, "cases", None) or ()):
            pat = getattr(c, "pattern", None)
            if pat is not None:
                for pnode in ast.walk(pat):
                    if isinstance(pnode, (ast.MatchAs, ast.MatchStar)) and pnode.name:
                        _mark_local_other(pnode.name)
                    elif isinstance(pnode, ast.MatchMapping) and pnode.rest:
                        _mark_local_other(pnode.rest)
            guard = getattr(c, "guard", None)
            if guard is not None:
                _scan_expr(guard)
            cbody = getattr(c, "body", None)
            if isinstance(cbody, list):
                b_stack.extend(reversed(cbody))
        for h in reversed(getattr(st, "handlers", None) or ()):
            if getattr(h, "type", None) is not None:
                _scan_expr(h.type)
            if getattr(h, "name", None):
                _mark_local_other(h.name)
            hbody = getattr(h, "body", None)
            if isinstance(hbody, list):
                b_stack.extend(reversed(hbody))
        for attr in ("finalbody", "orelse", "body"):
            sub = getattr(st, attr, None)
            if isinstance(sub, list):
                b_stack.extend(reversed(sub))

    if aborted or not returns or cls_param in fn_bound:
        return False

    local_tainted_mods: set[str] = set()
    for nm, attr in local_attr_mutated:
        if attr == "GenericAlias":
            if nm in fn_bound:
                if "module.types" in local_origins.get(nm, ()):
                    local_tainted_mods.add("types")
            elif stdlib_origins.get(nm) == "module.types":
                local_tainted_mods.add("types")
        elif attr == "Generic":
            if nm in fn_bound:
                if "module.typing" in local_origins.get(nm, ()):
                    local_tainted_mods.add("typing")
            elif stdlib_origins.get(nm) == "module.typing":
                local_tainted_mods.add("typing")
    call_time_tainted = tainted_stdlib_mods | local_tainted_mods

    def _verified_origin(name: str) -> str | None:
        if name in fn_bound:
            vals = local_origins.get(name)
            if not vals or len(vals) != 1:
                return None
            only = next(iter(vals))
            if only == "other":
                return None
            if (only in ("types.GenericAlias", "module.types") and "types" in call_time_tainted) or (
                only in ("typing.Generic", "module.typing") and "typing" in call_time_tainted
            ):
                return None
            return only
        only = stdlib_origins.get(name)
        if only is None:
            return None
        # Module-level `stdlib_origins` already enforced pre-taint vs post-taint rules; additionally block
        # module-attribute access if the method itself mutated `types.GenericAlias` / `typing.Generic`!
        if (only == "module.types" and "types" in local_tainted_mods) or (
            only == "module.typing" and "typing" in local_tainted_mods
        ):
            return None
        return only

    for ret in returns:
        val = ret.value
        if val is None or not isinstance(val, ast.Call):
            return False
        func = val.func
        if isinstance(func, ast.Attribute) and func.attr == "__class_getitem__":
            recv = func.value
            if isinstance(recv, ast.Call) and isinstance(recv.func, ast.Name) and recv.func.id == "super":
                if "super" in fn_bound or "super" in mod_bound or last_star_top_idx != -1 or recv.keywords:
                    return False
                if len(recv.args) == 0:
                    continue
                if (
                    len(recv.args) == 2
                    and isinstance(recv.args[0], ast.Name)
                    and recv.args[0].id == class_name
                    and class_name not in fn_bound
                    and isinstance(recv.args[1], ast.Name)
                    and recv.args[1].id == cls_param
                ):
                    continue
                return False
            if isinstance(recv, ast.Name):
                if _verified_origin(recv.id) == "typing.Generic":
                    continue
                return False
            if isinstance(recv, ast.Attribute) and recv.attr == "Generic" and isinstance(recv.value, ast.Name):
                if _verified_origin(recv.value.id) == "module.typing":
                    continue
                return False
            return False
        is_verified_alias = False
        if isinstance(func, ast.Name):
            is_verified_alias = _verified_origin(func.id) == "types.GenericAlias"
        elif isinstance(func, ast.Attribute) and func.attr == "GenericAlias" and isinstance(func.value, ast.Name):
            is_verified_alias = _verified_origin(func.value.id) == "module.types"
        if is_verified_alias:
            if (
                not val.keywords
                and len(val.args) == 2
                and isinstance(val.args[0], ast.Name)
                and val.args[0].id == cls_param
            ):
                continue
            return False
        return False
    return True


def _build_module_index(rels: Sequence[str]) -> dict[str, str]:
    """Map Python dotted module names (including optional `src/`-stripped aliases) to repo-relative paths."""
    full_map: dict[str, str] = {}
    alias_counts: dict[str, list[str]] = {}
    for rel in rels:
        p = Path(rel)
        parts = list(p.with_suffix("").parts)
        if not parts:
            continue
        if p.name == "__init__.py":
            parts = parts[:-1]
            if not parts:
                continue
        mod = ".".join(parts)
        full_map[mod] = rel
        if len(parts) >= 2 and parts[0] in ("src", "lib"):
            stripped = ".".join(parts[1:])
            alias_counts.setdefault(stripped, []).append(rel)
    for alias, targets in alias_counts.items():
        if alias not in full_map and len(targets) == 1:
            full_map[alias] = targets[0]
    return full_map


def _pkg_parts_for(rel: str) -> list[str]:
    p = Path(rel)
    parts = list(p.with_suffix("").parts)
    if not parts:
        return []
    return parts[:-1]


def _module_name_for(rel: str) -> str:
    p = Path(rel)
    parts = list(p.with_suffix("").parts)
    if not parts:
        return ""
    if p.name == "__init__.py":
        parts = parts[:-1]
    return ".".join(parts)


def _resolve_import_target(
    cur_rel: str,
    module: str | None,
    level: int,
    mod_to_rel: Mapping[str, str],
) -> tuple[str, str | None]:
    """Resolve an `ImportFrom` base module string against `cur_rel` and `mod_to_rel`."""
    mod_parts = [x for x in (module or "").split(".") if x]
    if level > 0:
        pkg = _pkg_parts_for(cur_rel)
        drop = level - 1
        if drop > len(pkg):
            return ("", None)
        base = pkg[: len(pkg) - drop]
        full_parts = [*base, *mod_parts]
    else:
        full_parts = mod_parts
    dotted = ".".join(full_parts)
    if dotted in mod_to_rel:
        return (dotted, mod_to_rel[dotted])
    if len(full_parts) >= 2 and full_parts[0] in ("src", "lib"):
        alt = ".".join(full_parts[1:])
        if alt in mod_to_rel:
            return (alt, mod_to_rel[alt])
    return (dotted, None)


def _collect_import_specs_ordered(tree: ast.Module) -> tuple[tuple[tuple[int, Any], ...], tuple[Any, ...]]:
    """Collect `(module_level_indexed_imports, all_imports)` strictly in forward source order.

    Each module-level import carries its top-level `stmt_idx` so classes resolve against the
    bindings active AT that class's statement position (never retroactively overwritten by
    imports declared later in the file). `all_imports` captures every import (including nested
    function/class lazy imports) for exact AST `import_fan_in`.
    """
    mod_specs: list[tuple[int, Any]] = []
    all_specs: list[Any] = []
    work: list[tuple[ast.stmt, int, bool]] = [
        (top_stmt, top_idx, False) for top_idx, top_stmt in reversed(list(enumerate(tree.body)))
    ]
    while work:
        node, top_idx, nested_scope = work.pop()
        if isinstance(node, ast.Import):
            spec = ("import", tuple((a.name, a.asname) for a in node.names))
            all_specs.append(spec)
            if not nested_scope:
                mod_specs.append((top_idx, spec))
            continue
        if isinstance(node, ast.ImportFrom):
            spec = ("from", node.module, int(node.level or 0), tuple((a.name, a.asname) for a in node.names))
            all_specs.append(spec)
            if not nested_scope:
                mod_specs.append((top_idx, spec))
            continue
        child_nested = nested_scope or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        cases = getattr(node, "cases", None)
        if isinstance(cases, list):
            for c in reversed(cases):
                cbody = getattr(c, "body", None)
                if isinstance(cbody, list):
                    for ch in reversed(cbody):
                        work.append((ch, top_idx, child_nested))
        finalbody = getattr(node, "finalbody", None)
        if isinstance(finalbody, list):
            for ch in reversed(finalbody):
                work.append((ch, top_idx, child_nested))
        orelse = getattr(node, "orelse", None)
        if isinstance(orelse, list):
            for ch in reversed(orelse):
                work.append((ch, top_idx, child_nested))
        handlers = getattr(node, "handlers", None)
        if isinstance(handlers, list):
            for h in reversed(handlers):
                hbody = getattr(h, "body", None)
                if isinstance(hbody, list):
                    for ch in reversed(hbody):
                        work.append((ch, top_idx, child_nested))
        body = getattr(node, "body", None)
        if isinstance(body, list):
            for ch in reversed(body):
                work.append((ch, top_idx, child_nested))
    return tuple(mod_specs), tuple(all_specs)


def _parse_file_ast_summary(src: str) -> tuple[Any, ...] | None:
    """Parse *src* once with Python's `ast.parse`, cached compactly by `(len(src), blake2b16)`.

    Stores ONLY compact raw identifiers, line numbers, static `__all__`, bare-name assignments,
    and import specs (zero pre-concatenated `rel::cls.meth` strings).
    """
    digest = hashlib.blake2b(src.encode("utf-8", "surrogatepass"), digest_size=16).digest()
    cache_key = (len(src), digest)
    if cache_key in _AST_SUMMARY_CACHE:
        _AST_SUMMARY_CACHE.move_to_end(cache_key)
        return _AST_SUMMARY_CACHE[cache_key]

    try:
        tree = ast.parse(src)
    except SyntaxError:
        result: tuple[Any, ...] | None = None
    else:
        classes: list[
            tuple[
                str,
                int,
                int,
                int,
                tuple[tuple[str | None, str], ...],
                tuple[tuple[str, int, int], ...],
                tuple[str, ...],
                bool,
            ]
        ] = []
        funcs: list[tuple[str, bool, int, int]] = []
        defs: set[str] = set()
        stdlib_origins, mod_bound_names, last_star_top_idx, tainted_stdlib_mods = _collect_module_stdlib_bindings(tree)
        # mod_assigns entries: `(top_idx, name, is_self_subscript)`
        mod_assigns: list[tuple[int, str, bool]] = []
        static_all: set[str] | None = None
        for top_idx, node in enumerate(tree.body):
            if isinstance(node, ast.ClassDef):
                base_refs: list[tuple[str | None, str]] = []
                for b in node.bases:
                    qual, bname = _extract_base_ref(b)
                    if bname:
                        base_refs.append((qual, bname))
                methods: list[tuple[str, int, int]] = []
                abstract_methods: list[str] = []
                has_custom_cgi = False
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        sline = item.lineno
                        eline = getattr(item, "end_lineno", sline)
                        methods.append((item.name, sline, eline))
                        if item.name == "__class_getitem__":
                            has_custom_cgi = not _is_delegating_class_getitem(
                                item,
                                class_name=node.name,
                                stdlib_origins=stdlib_origins,
                                mod_bound=mod_bound_names,
                                last_star_top_idx=last_star_top_idx,
                                tainted_stdlib_mods=tainted_stdlib_mods,
                            )
                        for dec in item.decorator_list:
                            dname = (
                                dec.id
                                if isinstance(dec, ast.Name)
                                else (dec.attr if isinstance(dec, ast.Attribute) else "")
                            )
                            if "abstract" in dname.lower():
                                abstract_methods.append(item.name)
                classes.append((
                    node.name,
                    top_idx,
                    node.lineno,
                    getattr(node, "end_lineno", node.lineno),
                    tuple(base_refs),
                    tuple(methods),
                    tuple(abstract_methods),
                    has_custom_cgi,
                ))
                defs.add(node.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                is_async = isinstance(node, ast.AsyncFunctionDef)
                if not node.name.startswith("_"):
                    defs.add(node.name)
                funcs.append((node.name, is_async, node.lineno, getattr(node, "end_lineno", node.lineno)))
                mod_assigns.append((top_idx, node.name, False))
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and _is_self_subscript_alias(tgt.id, node.value):
                        mod_assigns.append((top_idx, tgt.id, True))
                        if len(tgt.id) >= 4:
                            defs.add(tgt.id)
                        continue
                    for bname in _iter_assigned_names(tgt):
                        if bname == "__all__":
                            seq = _extract_static_str_seq(node.value)
                            static_all = set(seq) if seq is not None else None
                        else:
                            mod_assigns.append((top_idx, bname, False))
                            if len(bname) >= 4:
                                defs.add(bname)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                bname = node.target.id
                if bname == "__all__":
                    seq = _extract_static_str_seq(node.value)
                    static_all = set(seq) if seq is not None else None
                else:
                    if node.value is not None:
                        mod_assigns.append((top_idx, bname, _is_self_subscript_alias(bname, node.value)))
                    if len(bname) >= 4:
                        defs.add(bname)
            elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and node.target.id == "__all__":
                if isinstance(node.op, ast.Add) and static_all is not None:
                    seq = _extract_static_str_seq(node.value)
                    if seq is not None:
                        static_all.update(seq)
                    else:
                        static_all = None

        mod_imp_specs, all_imp_specs = _collect_import_specs_ordered(tree)
        export_all = frozenset(static_all) if static_all is not None else None
        result = (
            tuple(classes),
            tuple(funcs),
            frozenset(defs),
            mod_imp_specs,
            all_imp_specs,
            export_all,
            tuple(mod_assigns),
        )

    _AST_SUMMARY_CACHE[cache_key] = result
    if len(_AST_SUMMARY_CACHE) > _AST_CACHE_MAX_ENTRIES:
        _AST_SUMMARY_CACHE.popitem(last=False)
    return result


def _collect_all_import_files(rel: str, imp_specs: Sequence[Any], mod_to_rel: Mapping[str, str]) -> set[str]:
    """Compute exact intra-repo imported file set across all scopes (for `import_fan_in`)."""
    imp_files: set[str] = set()
    for spec in imp_specs:
        if spec[0] == "import":
            for full_name, _asname in spec[1]:
                target_rel = mod_to_rel.get(full_name)
                if target_rel is not None and target_rel != rel:
                    imp_files.add(target_rel)
                else:
                    parts = full_name.split(".")
                    for cut in range(len(parts) - 1, 0, -1):
                        t_rel = mod_to_rel.get(".".join(parts[:cut]))
                        if t_rel is not None and t_rel != rel:
                            imp_files.add(t_rel)
                            break
        else:
            _, module, level, names = spec
            base_mod, base_rel = _resolve_import_target(rel, module, level, mod_to_rel)
            for aname, _asname in names:
                if aname == "*":
                    if base_rel is not None and base_rel != rel:
                        imp_files.add(base_rel)
                    continue
                sub_mod = f"{base_mod}.{aname}" if base_mod else aname
                sub_rel = mod_to_rel.get(sub_mod)
                if sub_rel is not None and sub_rel != rel:
                    imp_files.add(sub_rel)
                elif base_rel is not None and base_rel != rel:
                    imp_files.add(base_rel)
    return imp_files


class _DemandASTIndex:
    """Single-pass exact Python AST class, def, and import-graph index (`O(imports + classes)` memory & `O(N+E)` resolution)."""

    def __init__(self, sources: Mapping[str, str], *, eager_all: bool = True) -> None:
        self.sources = sources
        self.mod_to_rel = _build_module_index(list(sources.keys()))
        self.parsed_files: set[str] = set()
        self.class_info: dict[tuple[str, str], dict[str, Any]] = {}
        self.classes_by_name_files: dict[str, list[str]] = {}
        self.file_defs: dict[str, set[str]] = {}
        self.file_export_all: dict[str, frozenset[str] | None] = {}
        self.file_imports_files: dict[str, set[str]] = {}
        self.file_mod_import_files: dict[str, set[str]] = {}
        # Compact statement-ordered binding histories (`O(imports + classes)` memory, ZERO per-class dict copies!):
        # name_history[rel][local_name] = (sorted_stmt_indices, [(kind, payload), ...])
        #   kind in ("local_class", "sym", "mod", "shadow")
        self.file_name_history: dict[str, dict[str, tuple[list[int], list[tuple[str, Any]]]]] = {}
        # Deduplicated per-inter-class-block star_history[rel] = (sorted_stmt_idxs, [target_rel, ...])
        self.file_star_history: dict[str, tuple[list[int], list[str]]] = {}
        # star_pos_by_rel[rel][target_rel] = sorted list of deduplicated star stmt_idxs
        self.file_star_pos_by_rel: dict[str, dict[str, list[int]]] = {}
        # Unresolved external `from <external> import *` stmt indices per file
        self.file_ext_star_indices: dict[str, list[int]] = {}
        # O(1) earliest import / star-import position per target file (eliminates O(N^2) fallback scans!)
        self.file_first_import_pos: dict[str, dict[str, int]] = {}
        self.file_first_star_pos: dict[str, dict[str, int]] = {}
        self.file_symbol_imports: dict[str, dict[str, tuple[str, str]]] = {}
        self.file_mod_imports: dict[str, dict[str, str]] = {}
        self.file_star_imports: dict[str, list[str]] = {}
        self._file_raw_summaries: dict[str, tuple[Any, ...] | None] = {}
        self._symbols_cache: dict[str, list[dict[str, Any]]] = {}
        self._bases_cache: dict[tuple[str, str], list[tuple[str, str]]] = {}
        self._subclasses_by_base: dict[tuple[str, str], set[tuple[str, str]]] | None = None
        # Persistent bounded LRU caches (`<= 8,192` entries) storing `(result, hop_dist)` so cache hits
        # strictly enforce `depth + hop_dist <= _MAX_RESOLVE_DEPTH` regardless of query order!
        self._mod_export_cache: OrderedDict[tuple[str, str], tuple[tuple[str, Any], int]] = OrderedDict()
        # Persistent bounded LRU storing min failed depth for pure non-cyclic depth-truncated misses (O(1) repeat pruning!)
        self._mod_depth_failed: OrderedDict[tuple[str, str], int] = OrderedDict()
        self._local_self_sub_cache: OrderedDict[tuple[str, str, int], tuple[tuple[str, Any], int]] = OrderedDict()
        self._star_interval_cache: OrderedDict[tuple[str, str, int, int], tuple[tuple[str, Any], int]] = OrderedDict()
        self._direct_export_files: dict[str, set[str]] | None = None
        # Linear O(E + Σ|__all__|) reverse star-import maps (ZERO pos_map × exp_all cross-product!):
        self._rev_stars_wildcard: dict[str, set[str]] | None = None
        self._rev_stars_expl_importers: dict[str, set[str]] | None = None
        self._expl_sym_importers: dict[str, set[str]] | None = None
        self._star_reexporters_cache: dict[str, tuple[list[int], list[str], frozenset[str]]] = {}
        # Bounded local forward-star subgraph cache (reuses global `expl_sym_importers`, ZERO duplicated __all__ dicts!):
        self._fwd_star_subgraphs: OrderedDict[
            str, tuple[set[str], dict[str, list[str]], dict[str, set[str]], set[str]] | None
        ] = OrderedDict()
        self._local_star_reach_cache: OrderedDict[tuple[str, frozenset[str]], frozenset[str]] = OrderedDict()
        # Intern identical cached hit frozensets (canonical_fs, refcount) under a strict aggregate element budget!
        self._local_star_reach_intern: dict[frozenset[str], list[Any]] = {}
        self._local_star_reach_elems: int = 0

        for rel, src in sources.items():
            self._index_file(rel, src)

        self.import_fan_in: dict[str, int] = {rel: 0 for rel in sources}
        for other, imps in self.file_imports_files.items():
            for tgt in imps:
                if tgt != other and tgt in self.import_fan_in:
                    self.import_fan_in[tgt] += 1

    def _index_file(self, rel: str, src: str) -> None:
        self.parsed_files.add(rel)
        summary = _parse_file_ast_summary(src)
        self._file_raw_summaries[rel] = summary
        if summary is None:
            self.file_defs[rel] = set()
            self.file_export_all[rel] = None
            self.file_imports_files[rel] = set()
            self.file_mod_import_files[rel] = set()
            self.file_name_history[rel] = {}
            self.file_star_history[rel] = ([], [])
            self.file_star_pos_by_rel[rel] = {}
            self.file_ext_star_indices[rel] = []
            self.file_first_import_pos[rel] = {}
            self.file_first_star_pos[rel] = {}
            self.file_symbol_imports[rel] = {}
            self.file_mod_imports[rel] = {}
            self.file_star_imports[rel] = []
            return

        classes, _funcs, defs, mod_imp_specs, all_imp_specs, export_all, mod_assigns = summary
        self.file_defs[rel] = set(defs)
        self.file_export_all[rel] = export_all
        self.file_imports_files[rel] = _collect_all_import_files(rel, all_imp_specs, self.mod_to_rel)

        name_hist: dict[str, tuple[list[int], list[tuple[str, Any]]]] = {}
        star_idxs: list[int] = []
        star_rels: list[str] = []
        star_pos_map: dict[str, list[int]] = {}
        block_stars: dict[str, int] = {}
        last_star_stmt_idx = -1
        ext_star_idxs: list[int] = []
        first_imp_pos: dict[str, int] = {}
        first_star_pos: dict[str, int] = {}
        mod_imp_files: set[str] = set()
        final_sym: dict[str, tuple[str, str]] = {}
        final_mod: dict[str, str] = {}
        final_star_ord: dict[str, None] = {}
        seen_cls_names: set[str] = set()

        def _rec_ev(stmt_idx: int, target_rel: str, is_star: bool) -> None:
            if target_rel not in first_imp_pos:
                first_imp_pos[target_rel] = stmt_idx
            if is_star and target_rel not in first_star_pos:
                first_star_pos[target_rel] = stmt_idx

        def _flush_block_stars() -> None:
            if not block_stars:
                return
            for s_idx, t_rel in sorted((idx_v, t_v) for t_v, idx_v in block_stars.items()):
                star_idxs.append(s_idx)
                star_rels.append(t_rel)
                star_pos_map.setdefault(t_rel, []).append(s_idx)
            block_stars.clear()

        def _rec(local_name: str, stmt_idx: int, kind: str, payload: Any) -> None:
            bucket = name_hist.get(local_name)
            if bucket is None:
                name_hist[local_name] = ([stmt_idx], [(kind, payload)])
            else:
                idxs, vals = bucket
                if kind == "self_subscript" and vals and vals[-1][0] == "self_subscript":
                    # Collapse redundant consecutive `Base = Base[T]` in O(1) when no star-import intervened!
                    if last_star_stmt_idx < idxs[-1]:
                        return
                if idxs and idxs[-1] == stmt_idx:
                    vals[-1] = (kind, payload)
                else:
                    idxs.append(stmt_idx)
                    vals.append((kind, payload))
            if kind == "sym":
                final_sym[local_name] = payload
                final_mod.pop(local_name, None)
            elif kind == "mod":
                final_mod[local_name] = payload
                final_sym.pop(local_name, None)
            elif kind != "self_subscript":
                final_sym.pop(local_name, None)
                final_mod.pop(local_name, None)

        def _apply_imp(stmt_idx: int, spec: Any) -> None:
            nonlocal last_star_stmt_idx
            if spec[0] == "import":
                for full_name, asname in spec[1]:
                    local_name = asname or full_name
                    top_name = full_name.split(".", 1)[0]
                    target_rel = self.mod_to_rel.get(full_name)
                    if target_rel is not None and target_rel != rel:
                        mod_imp_files.add(target_rel)
                        _rec_ev(stmt_idx, target_rel, False)
                        _rec(local_name, stmt_idx, "mod", target_rel)
                        if asname is None and "." in full_name:
                            _rec(full_name, stmt_idx, "mod", target_rel)
                            top_rel = self.mod_to_rel.get(top_name)
                            if top_rel is not None and top_rel != rel:
                                _rec(top_name, stmt_idx, "mod", top_rel)
                            else:
                                _rec(top_name, stmt_idx, "shadow", None)
                    else:
                        matched_prefix = False
                        parts = full_name.split(".")
                        for cut in range(len(parts) - 1, 0, -1):
                            pref = ".".join(parts[:cut])
                            t_rel = self.mod_to_rel.get(pref)
                            if t_rel is not None and t_rel != rel:
                                mod_imp_files.add(t_rel)
                                _rec_ev(stmt_idx, t_rel, False)
                                if asname is None:
                                    _rec(pref, stmt_idx, "mod", t_rel)
                                matched_prefix = True
                                break
                        if not matched_prefix:
                            bound = asname or top_name
                            _rec(bound, stmt_idx, "shadow", None)
                            if asname is None and "." in full_name:
                                _rec(full_name, stmt_idx, "shadow", None)
            else:
                _, module, level, names = spec
                base_mod, base_rel = _resolve_import_target(rel, module, level, self.mod_to_rel)
                for aname, asname in names:
                    local_name = asname or aname
                    if aname == "*":
                        if base_rel is not None and base_rel != rel:
                            mod_imp_files.add(base_rel)
                            _rec_ev(stmt_idx, base_rel, True)
                            # Keep only latest stmt_idx per target_rel inside each inter-class block (O(1), dedups repeats!)
                            block_stars[base_rel] = stmt_idx
                            if stmt_idx > last_star_stmt_idx:
                                last_star_stmt_idx = stmt_idx
                            final_star_ord.pop(base_rel, None)
                            final_star_ord[base_rel] = None
                        elif base_rel is None:
                            ext_star_idxs.append(stmt_idx)
                        continue
                    sub_mod = f"{base_mod}.{aname}" if base_mod else aname
                    sub_rel = self.mod_to_rel.get(sub_mod)
                    if sub_rel is not None and sub_rel != rel:
                        mod_imp_files.add(sub_rel)
                        _rec_ev(stmt_idx, sub_rel, False)
                        _rec(local_name, stmt_idx, "mod", sub_rel)
                    elif base_rel is not None and base_rel != rel:
                        mod_imp_files.add(base_rel)
                        _rec_ev(stmt_idx, base_rel, False)
                        _rec(local_name, stmt_idx, "sym", (base_rel, aname))
                    else:
                        _rec(local_name, stmt_idx, "shadow", None)

        # Merge imports, top-level ClassDefs, and bare-Name assignments in strict ascending `stmt_idx` order!
        imp_ptr = 0
        n_imps = len(mod_imp_specs)
        asgn_ptr = 0
        n_asgns = len(mod_assigns)

        def _advance_before(limit_idx: int) -> None:
            nonlocal imp_ptr, asgn_ptr
            while (imp_ptr < n_imps and mod_imp_specs[imp_ptr][0] < limit_idx) or (
                asgn_ptr < n_asgns and mod_assigns[asgn_ptr][0] < limit_idx
            ):
                next_imp = mod_imp_specs[imp_ptr][0] if imp_ptr < n_imps else 10**9
                next_asgn = mod_assigns[asgn_ptr][0] if asgn_ptr < n_asgns else 10**9
                if next_imp <= next_asgn:
                    _apply_imp(next_imp, mod_imp_specs[imp_ptr][1])
                    imp_ptr += 1
                else:
                    _a_idx, a_name, is_self_sub = mod_assigns[asgn_ptr]
                    _rec(a_name, next_asgn, "self_subscript" if is_self_sub else "shadow", None)
                    asgn_ptr += 1

        for cname, cls_stmt_idx, _sline, _eline, base_refs, methods, abstract_methods, has_custom_cgi in classes:
            _advance_before(cls_stmt_idx)
            _flush_block_stars()
            key = (rel, cname)
            self.class_info[key] = {
                "path": rel,
                "name": cname,
                "stmt_idx": cls_stmt_idx,
                "base_refs": list(base_refs),
                "methods": {mname: (msl, mel) for mname, msl, mel in methods},
                "abstract_methods": list(abstract_methods),
                "has_custom_class_getitem": has_custom_cgi,
            }
            if cname not in seen_cls_names:
                seen_cls_names.add(cname)
                self.classes_by_name_files.setdefault(cname, []).append(rel)
            _rec(cname, cls_stmt_idx, "local_class", key)

        _advance_before(10**9)
        _flush_block_stars()

        self.file_mod_import_files[rel] = mod_imp_files
        self.file_name_history[rel] = name_hist
        self.file_star_history[rel] = (star_idxs, star_rels)
        self.file_star_pos_by_rel[rel] = star_pos_map
        self.file_ext_star_indices[rel] = ext_star_idxs
        self.file_first_import_pos[rel] = first_imp_pos
        self.file_first_star_pos[rel] = first_star_pos
        self.file_symbol_imports[rel] = final_sym
        self.file_mod_imports[rel] = final_mod
        self.file_star_imports[rel] = list(final_star_ord.keys())

    def symbols_for(self, rel: str) -> list[dict[str, Any]]:
        """Lazily format `rel::sym` records ONLY for focused/candidate files (zero eager string bloat)."""
        cached = self._symbols_cache.get(rel)
        if cached is not None:
            return cached
        summary = self._file_raw_summaries.get(rel)
        if summary is None:
            self._symbols_cache[rel] = []
            return []
        classes, funcs, _defs, _mimp, _aimp, _all, _asgns = summary
        syms: list[dict[str, Any]] = []
        for cname, _stmt_idx, csline, celine, _brefs, methods, _absm, _hcgi in classes:
            for mname, msl, mel in methods:
                syms.append({
                    "event_id": f"{rel}::{cname}.{mname}",
                    "path": rel,
                    "kind": "method",
                    "start_line": msl,
                    "end_line": mel,
                })
            syms.append({
                "event_id": f"{rel}::{cname}",
                "path": rel,
                "kind": "class",
                "start_line": csline,
                "end_line": celine,
            })
        for fname, is_async, fsl, fel in funcs:
            syms.append({
                "event_id": f"{rel}::{fname}",
                "path": rel,
                "kind": "async_func" if is_async else "func",
                "start_line": fsl,
                "end_line": fel,
            })
        self._symbols_cache[rel] = syms
        return syms

    def ensure_parsed(self, rel: str) -> None:
        if rel not in self.parsed_files and rel in self.sources:
            self._index_file(rel, self.sources[rel])

    def is_star_exported(self, t_rel: str, sym_name: str) -> bool:
        """Honor static `__all__` export lists when present; otherwise exclude `_`-prefixed private names."""
        exp_all = self.file_export_all.get(t_rel)
        if exp_all is not None:
            return sym_name in exp_all
        return not sym_name.startswith("_")

    def _lookup_name_before(self, rel: str, name: str, at_stmt_idx: int) -> tuple[int, tuple[str, Any] | None]:
        """O(log k) bisect lookup of the latest module-level binding of *name* strictly before *at_stmt_idx*."""
        bucket = self.file_name_history.get(rel, {}).get(name)
        if bucket is None:
            return -1, None
        idxs, vals = bucket
        pos = bisect_left(idxs, at_stmt_idx) - 1
        if pos < 0:
            return -1, None
        return idxs[pos], vals[pos]

    def _ensure_export_graph(
        self,
    ) -> tuple[dict[str, set[str]], dict[str, set[str]], dict[str, set[str]], dict[str, set[str]]]:
        """Build linear `O(symbols + E + Σ|__all__|)` direct-binding & pruned reverse star-import maps once.

        Avoids any `pos_map × exp_all` cross-product by keeping `rev_expl_importers[target_rel]` and
        `expl_sym_importers[sym]` separate and intersecting via the smaller set during BFS (0 work on
        `__all__ = []`, unmatched `__all__`, or un-imported sink modules!).
        """
        if (
            self._direct_export_files is not None
            and self._rev_stars_wildcard is not None
            and self._rev_stars_expl_importers is not None
            and self._expl_sym_importers is not None
        ):
            return (
                self._direct_export_files,
                self._rev_stars_wildcard,
                self._rev_stars_expl_importers,
                self._expl_sym_importers,
            )

        direct: dict[str, set[str]] = {}
        for rel, nh in self.file_name_history.items():
            for lname in nh:
                direct.setdefault(lname, set()).add(rel)

        # Only files that are themselves star-imported by >= 1 file can serve as intermediate star re-exporters!
        star_imported_targets: set[str] = set()
        for pos_map in self.file_star_pos_by_rel.values():
            star_imported_targets.update(pos_map.keys())

        rev_wild: dict[str, set[str]] = {}
        rev_expl_imp: dict[str, set[str]] = {}
        expl_sym_imp: dict[str, set[str]] = {}
        for importer, pos_map in self.file_star_pos_by_rel.items():
            if not pos_map or importer not in star_imported_targets:
                continue
            exp_all = self.file_export_all.get(importer)
            if exp_all is None:
                for target_rel in pos_map:
                    rev_wild.setdefault(target_rel, set()).add(importer)
            elif exp_all:
                for target_rel in pos_map:
                    rev_expl_imp.setdefault(target_rel, set()).add(importer)
                for sym in exp_all:
                    expl_sym_imp.setdefault(sym, set()).add(importer)

        self._direct_export_files = direct
        self._rev_stars_wildcard = rev_wild
        self._rev_stars_expl_importers = rev_expl_imp
        self._expl_sym_importers = expl_sym_imp
        return direct, rev_wild, rev_expl_imp, expl_sym_imp

    def _cache_mod_export(self, state: tuple[str, str], val: tuple[str, Any], hop_dist: int) -> None:
        self._mod_export_cache[state] = (val, hop_dist)
        self._mod_export_cache.move_to_end(state)
        if len(self._mod_export_cache) > _MOD_EXPORT_CACHE_MAX:
            self._mod_export_cache.popitem(last=False)

    def _cache_mod_depth_failed(self, state: tuple[str, str], depth: int) -> None:
        prev = self._mod_depth_failed.get(state)
        if prev is None or depth < prev:
            self._mod_depth_failed[state] = depth
        self._mod_depth_failed.move_to_end(state)
        if len(self._mod_depth_failed) > _MOD_EXPORT_CACHE_MAX:
            self._mod_depth_failed.popitem(last=False)

    def _cache_self_sub(self, key: tuple[str, str, int], val: tuple[str, Any], hop_dist: int) -> None:
        self._local_self_sub_cache[key] = (val, hop_dist)
        self._local_self_sub_cache.move_to_end(key)
        if len(self._local_self_sub_cache) > _MOD_EXPORT_CACHE_MAX // 2:
            self._local_self_sub_cache.popitem(last=False)

    def _cache_star_interval(self, key: tuple[str, str, int, int], val: tuple[str, Any], hop_dist: int) -> None:
        self._star_interval_cache[key] = (val, hop_dist)
        self._star_interval_cache.move_to_end(key)
        if len(self._star_interval_cache) > _MOD_EXPORT_CACHE_MAX // 2:
            self._star_interval_cache.popitem(last=False)

    def _get_fwd_star_subgraph(
        self, cur_rel: str
    ) -> tuple[set[str], dict[str, list[str]], dict[str, set[str]], set[str]] | None:
        """Lazily build `cur_rel`'s forward star-reachable subgraph (bounded LRU, <= 16,384 edges).

        Splits `rev_local_wild` from `rev_local_expl` + `local_expl_nodes` and reuses the single global
        `expl_sym_importers` map in `_local_star_exporters_for` (zero duplicated `__all__` tables!).
        """
        if cur_rel in self._fwd_star_subgraphs:
            val = self._fwd_star_subgraphs[cur_rel]
            self._fwd_star_subgraphs.move_to_end(cur_rel)
            return val
        star_pos_map = self.file_star_pos_by_rel.get(cur_rel, {})
        f_nodes: set[str] = set()
        rev_local_wild: dict[str, list[str]] = {}
        rev_local_expl: dict[str, set[str]] = {}
        local_expl_nodes: set[str] = set()
        q: deque[str] = deque()
        for t_rel in star_pos_map:
            if t_rel == cur_rel or t_rel in f_nodes:
                continue
            f_nodes.add(t_rel)
            q.append(t_rel)
        edge_count = 0
        while q:
            u = q.popleft()
            exp_all = self.file_export_all.get(u)
            if exp_all is not None and not exp_all:
                continue
            u_stars = self.file_star_pos_by_rel.get(u)
            if not u_stars:
                continue
            for v in u_stars:
                if v == cur_rel:
                    continue
                edge_count += 1
                if edge_count > 16384:
                    self._fwd_star_subgraphs[cur_rel] = None
                    self._fwd_star_subgraphs.move_to_end(cur_rel)
                    if len(self._fwd_star_subgraphs) > 32:
                        self._fwd_star_subgraphs.popitem(last=False)
                    return None
                if exp_all is None:
                    rev_local_wild.setdefault(v, []).append(u)
                else:
                    rev_local_expl.setdefault(v, set()).add(u)
                    local_expl_nodes.add(u)
                if v not in f_nodes:
                    f_nodes.add(v)
                    q.append(v)
        res = (f_nodes, rev_local_wild, rev_local_expl, local_expl_nodes)
        self._fwd_star_subgraphs[cur_rel] = res
        self._fwd_star_subgraphs.move_to_end(cur_rel)
        if len(self._fwd_star_subgraphs) > 32:
            self._fwd_star_subgraphs.popitem(last=False)
        return res

    def _cache_local_star_reach(self, cache_key: tuple[str, frozenset[str]], hits: frozenset[str]) -> frozenset[str]:
        """Store `hits` in `_local_star_reach_cache` with `frozenset` interning & aggregate `<= 8,192`-element cap."""
        existing_intern = self._local_star_reach_intern.get(hits)
        added_elems = 0 if existing_intern is not None else len(hits)
        if added_elems > _LOCAL_STAR_REACH_MAX_ELEMS:
            return hits
        if cache_key in self._local_star_reach_cache:
            old_fs = self._local_star_reach_cache.pop(cache_key)
            old_rec = self._local_star_reach_intern.get(old_fs)
            if old_rec is not None:
                old_rec[1] -= 1
                if old_rec[1] <= 0:
                    del self._local_star_reach_intern[old_fs]
                    self._local_star_reach_elems -= len(old_fs)
            existing_intern = self._local_star_reach_intern.get(hits)
            added_elems = 0 if existing_intern is not None else len(hits)
        while self._local_star_reach_cache and (
            len(self._local_star_reach_cache) >= _LOCAL_STAR_REACH_MAX_ENTRIES
            or self._local_star_reach_elems + added_elems > _LOCAL_STAR_REACH_MAX_ELEMS
        ):
            _, ev_fs = self._local_star_reach_cache.popitem(last=False)
            ev_rec = self._local_star_reach_intern.get(ev_fs)
            if ev_rec is not None:
                ev_rec[1] -= 1
                if ev_rec[1] <= 0:
                    del self._local_star_reach_intern[ev_fs]
                    self._local_star_reach_elems -= len(ev_fs)
        rec = self._local_star_reach_intern.get(hits)
        if rec is None:
            canonical = hits
            self._local_star_reach_intern[canonical] = [canonical, 1]
            self._local_star_reach_elems += len(canonical)
        else:
            canonical = rec[0]
            rec[1] += 1
        self._local_star_reach_cache[cache_key] = canonical
        self._local_star_reach_cache.move_to_end(cache_key)
        return canonical

    def _local_star_exporters_for(self, cur_rel: str, sym_name: str) -> set[str] | frozenset[str] | None:
        """Reverse-BFS restricted to `cur_rel`'s forward star-subgraph, reusing global `expl_sym_importers`."""
        sub = self._get_fwd_star_subgraph(cur_rel)
        if sub is None:
            return None
        f_nodes, rev_local_wild, rev_local_expl, local_expl_nodes = sub
        direct, _, _, expl_sym_imp = self._ensure_export_graph()
        direct_syms = direct.get(sym_name)
        if not direct_syms:
            return set()
        if len(direct_syms) <= len(f_nodes):
            seeds = [f for f in direct_syms if f in f_nodes and self.is_star_exported(f, sym_name)]
        else:
            seeds = [f for f in f_nodes if f in direct_syms and self.is_star_exported(f, sym_name)]
        if not seeds:
            return set()
        star_pos_map = self.file_star_pos_by_rel.get(cur_rel, {})
        sym_expl_global = expl_sym_imp.get(sym_name) if local_expl_nodes else None
        has_local_expl = bool(sym_expl_global) and not sym_expl_global.isdisjoint(local_expl_nodes)
        cache_key: tuple[str, frozenset[str]] | None = None
        if not has_local_expl and len(seeds) <= 32:
            cache_key = (cur_rel, frozenset(seeds))
            cached = self._local_star_reach_cache.get(cache_key)
            if cached is not None:
                self._local_star_reach_cache.move_to_end(cache_key)
                return cached
        reach: set[str] = set(seeds)
        rem_expl: set[str] | None = None
        if has_local_expl and sym_expl_global is not None:
            if len(sym_expl_global) <= len(local_expl_nodes) and len(sym_expl_global) <= _STAR_EXPORTER_WORK_CAP:
                rem_expl = {m for m in sym_expl_global if m in local_expl_nodes and m not in reach}
            elif len(local_expl_nodes) <= _STAR_EXPORTER_WORK_CAP:
                rem_expl = {m for m in local_expl_nodes if m in sym_expl_global and m not in reach}
        q: deque[str] = deque(seeds)
        while q:
            u = q.popleft()
            for imp in rev_local_wild.get(u, ()):
                if imp not in reach:
                    reach.add(imp)
                    if rem_expl is not None:
                        rem_expl.discard(imp)
                    q.append(imp)
            if has_local_expl:
                active_expl = rem_expl if rem_expl is not None else sym_expl_global
                if active_expl:
                    u_expl = rev_local_expl.get(u)
                    if u_expl:
                        small_e, big_e = (
                            (u_expl, active_expl) if len(u_expl) <= len(active_expl) else (active_expl, u_expl)
                        )
                        to_add = [imp for imp in small_e if imp in big_e and imp not in reach]
                        for imp in to_add:
                            reach.add(imp)
                            if rem_expl is not None:
                                rem_expl.discard(imp)
                            q.append(imp)
        if cache_key is not None:
            return self._cache_local_star_reach(cache_key, frozenset(f for f in reach if f in star_pos_map))
        return {f for f in reach if f in star_pos_map}

    def _star_reexporters_of(self, cur_rel: str) -> tuple[list[int], list[str], frozenset[str]]:
        """Lazily filter `file_star_history[cur_rel]` to ONLY targets that themselves have star-imports."""
        cached = self._star_reexporters_cache.get(cur_rel)
        if cached is not None:
            return cached
        star_idxs, star_rels = self.file_star_history.get(cur_rel, ([], []))
        r_idxs: list[int] = []
        r_rels: list[str] = []
        for s_idx, s_rel in zip(star_idxs, star_rels):
            if self.file_star_history.get(s_rel, ([], []))[0]:
                r_idxs.append(s_idx)
                r_rels.append(s_rel)
        res = (r_idxs, r_rels, frozenset(r_rels))
        self._star_reexporters_cache[cur_rel] = res
        return res

    def _small_star_exporters_for(self, sym_name: str, *, stop_at: str | None = None) -> set[str] | None:
        """Bounded O(1)-memory reverse-BFS over linear non-sink star-reexporters (`0` work on `__all__=[]` or sinks)."""
        direct, rev_wild, rev_expl_imp, expl_sym_imp = self._ensure_export_graph()
        seeds = direct.get(sym_name)
        if not seeds:
            return set()
        if len(seeds) > _STAR_EXPORTER_BFS_CAP:
            return None
        sym_expl = expl_sym_imp.get(sym_name)
        # Track unreached `sym_expl` when bounded so already-reached modules are never re-charged across fan-out!
        rem_sym_expl: set[str] | None = (
            set(sym_expl) if (sym_expl and len(sym_expl) <= _STAR_EXPORTER_WORK_CAP) else None
        )
        if rem_sym_expl is not None and stop_at is not None:
            rem_sym_expl.discard(stop_at)
        inspected = 0
        reach: set[str] = set()
        q: deque[str] = deque()
        for f in seeds:
            inspected += 1
            if inspected > _STAR_EXPORTER_WORK_CAP:
                return None
            if self.is_star_exported(f, sym_name) and f not in reach:
                reach.add(f)
                if rem_sym_expl is not None:
                    rem_sym_expl.discard(f)
                if f != stop_at:
                    q.append(f)
        while q:
            u = q.popleft()
            wild_imps = rev_wild.get(u)
            active_expl = rem_sym_expl if rem_sym_expl is not None else sym_expl
            u_expl = rev_expl_imp.get(u) if active_expl else None
            n_wild = len(wild_imps) if wild_imps else 0
            if u_expl and active_expl:
                small_e, big_e = (u_expl, active_expl) if len(u_expl) <= len(active_expl) else (active_expl, u_expl)
                n_expl = len(small_e)
            else:
                small_e, big_e, n_expl = None, None, 0
            if n_wild == 0 and n_expl == 0:
                continue
            if inspected + n_wild + n_expl > _STAR_EXPORTER_WORK_CAP:
                return None
            if wild_imps:
                for importer in wild_imps:
                    inspected += 1
                    if inspected > _STAR_EXPORTER_WORK_CAP:
                        return None
                    if importer == stop_at:
                        continue
                    if importer not in reach and self.is_star_exported(importer, sym_name):
                        reach.add(importer)
                        if rem_sym_expl is not None:
                            rem_sym_expl.discard(importer)
                        if len(reach) > _STAR_EXPORTER_BFS_CAP:
                            return None
                        q.append(importer)
            if small_e and big_e is not None:
                # Snapshot if iterating `rem_sym_expl` so discarding reached importers never mutates during iteration!
                iter_e = tuple(small_e) if small_e is rem_sym_expl else small_e
                for importer in iter_e:
                    inspected += 1
                    if inspected > _STAR_EXPORTER_WORK_CAP:
                        return None
                    if importer not in big_e or importer == stop_at:
                        continue
                    if importer not in reach:
                        reach.add(importer)
                        if rem_sym_expl is not None:
                            rem_sym_expl.discard(importer)
                        if len(reach) > _STAR_EXPORTER_BFS_CAP:
                            return None
                        q.append(importer)
        return reach

    def _iter_star_candidates_desc(
        self,
        cur_rel: str,
        sym_name: str,
        exp_idx: int,
        at_idx: int,
    ) -> Iterator[str]:
        """Lazily yield star-imported files in `(exp_idx, at_idx)` capable of exporting *sym_name*, latest-first.

        - Uses bounded global reverse-BFS first, falling back to `cur_rel`'s forward star-subgraph when needed.
        - On common-name wildcard fallback (`len(direct_syms) > 16 and len(direct_syms) * 4 >= len(star_idxs)`),
          uses a lazy reverse bisect walk over `star_idxs` (O(1) on first hit, zero eager list sort!).
        - Otherwise merges ONLY `(direct[sym_name] & star_pos_map)` with `star_reexporters[cur_rel]`.
        """
        star_idxs, star_rels = self.file_star_history.get(cur_rel, ([], []))
        if not star_idxs:
            return
        small_exporters = self._small_star_exporters_for(sym_name, stop_at=cur_rel)
        star_pos_map = self.file_star_pos_by_rel.get(cur_rel, {})
        if small_exporters is None:
            reexp_idxs_chk, _, _ = self._star_reexporters_of(cur_rel)
            if len(reexp_idxs_chk) > 16:
                small_exporters = self._local_star_exporters_for(cur_rel, sym_name)
        if small_exporters is not None:
            if not small_exporters:
                return
            if len(small_exporters) <= 16 or len(small_exporters) * 4 < len(star_idxs):
                hits: list[tuple[int, str]] = []
                for s_rel in small_exporters:
                    pos_list = star_pos_map.get(s_rel)
                    if pos_list is None:
                        continue
                    p = bisect_left(pos_list, at_idx) - 1
                    if p >= 0 and pos_list[p] > exp_idx:
                        hits.append((pos_list[p], s_rel))
                if len(hits) > 1:
                    hits.sort(reverse=True)
                for _, s_rel in hits:
                    yield s_rel
                return
            # Common symbol with small_exporters: lazy reverse bisect walk
            pos = bisect_left(star_idxs, at_idx) - 1
            seen_s: set[str] = set()
            while pos >= 0 and star_idxs[pos] > exp_idx:
                s_rel = star_rels[pos]
                pos -= 1
                if s_rel in seen_s or s_rel not in small_exporters:
                    continue
                seen_s.add(s_rel)
                yield s_rel
            return

        # Work-cap fallback: restrict strictly to direct binders of `sym_name` + star-reexporters in `cur_rel`!
        direct, _, _, _ = self._ensure_export_graph()
        direct_syms = direct.get(sym_name) or ()
        reexp_idxs, reexp_rels, reexp_set = self._star_reexporters_of(cur_rel)

        # Common-name wildcard fallback: lazy reverse bisect walk avoids O(N^2) eager `direct_hits` sort!
        if len(direct_syms) > 16 and len(direct_syms) * 4 >= len(star_idxs):
            pos = bisect_left(star_idxs, at_idx) - 1
            seen_cmn: set[str] = set()
            while pos >= 0 and star_idxs[pos] > exp_idx:
                s_rel = star_rels[pos]
                pos -= 1
                if s_rel in seen_cmn:
                    continue
                if s_rel in direct_syms or s_rel in reexp_set:
                    seen_cmn.add(s_rel)
                    yield s_rel
            return

        # Sparse direct hits: merge direct matches and `star_reexporters_of(cur_rel)` in exact descending order!
        direct_hits: list[tuple[int, str]] = []
        if direct_syms:
            if len(direct_syms) <= len(star_pos_map):
                for d_rel in direct_syms:
                    pos_list = star_pos_map.get(d_rel)
                    if pos_list is not None:
                        p = bisect_left(pos_list, at_idx) - 1
                        if p >= 0 and pos_list[p] > exp_idx:
                            direct_hits.append((pos_list[p], d_rel))
            else:
                for d_rel, pos_list in star_pos_map.items():
                    if d_rel in direct_syms:
                        p = bisect_left(pos_list, at_idx) - 1
                        if p >= 0 and pos_list[p] > exp_idx:
                            direct_hits.append((pos_list[p], d_rel))
            if len(direct_hits) > 1:
                direct_hits.sort(reverse=True)

        d_ptr = 0
        r_pos = bisect_left(reexp_idxs, at_idx) - 1
        seen_fb: set[str] = set()
        while d_ptr < len(direct_hits) or (r_pos >= 0 and reexp_idxs[r_pos] > exp_idx):
            d_idx = direct_hits[d_ptr][0] if d_ptr < len(direct_hits) else -1
            r_idx = reexp_idxs[r_pos] if (r_pos >= 0 and reexp_idxs[r_pos] > exp_idx) else -1
            if d_idx >= r_idx:
                s_rel = direct_hits[d_ptr][1]
                d_ptr += 1
            else:
                s_rel = reexp_rels[r_pos]
                r_pos -= 1
            if s_rel in seen_fb:
                continue
            seen_fb.add(s_rel)
            yield s_rel

    def _has_custom_class_getitem(self, cls_key: tuple[str, str]) -> bool:
        cinfo = self.class_info.get(cls_key)
        return bool(cinfo and cinfo.get("has_custom_class_getitem", False))

    def _resolve_binding_iter(
        self,
        root_rel: str,
        root_sym: str,
        *,
        at_stmt_idx: int = 10**9,
        cache_root: bool = True,
    ) -> tuple[tuple[str, Any], bool, bool, int]:
        """Purely iterative (zero Python recursion) statement-ordered binding resolver.

        - Enforces exact `_MAX_RESOLVE_DEPTH = 512` hops (`depth > _MAX_RESOLVE_DEPTH` rejected),
          storing `(result, hop_dist)` in `_mod_export_cache`, `_local_self_sub_cache`, and
          `_star_interval_cache` so cache hits enforce `depth + hop_dist <= _MAX_RESOLVE_DEPTH`
          and produce 100% query-order-independent results across exact 512 vs 513 chains!
        - Per-query `local_failed` prunes cyclic misses in O(1); `local_depth_failed[state] = min_depth`
          prunes repeated depth-truncated diamond revisits at `depth >= min_depth` while NEVER poisoning
          strictly shorter valid paths (`depth < min_depth`)!
        """
        active: set[tuple[str, str]] = set()
        local_failed: set[tuple[str, str]] = set()
        # Split pure vs cycle-tainted depth failures so cycle provenance NEVER leaks into persistent `_mod_depth_failed`!
        local_depth_failed_pure: dict[tuple[str, str], int] = {}
        local_depth_failed_cyc: dict[tuple[str, str], int] = {}

        # Frame layout (mutable list for minimal allocation overhead):
        # [0:t_rel, 1:sym_name, 2:at_idx, 3:depth, 4:cache_mod, 5:stage, 6:exp_idx,
        #  7:exp_entry, 8:star_iter, 9:hit_cyc, 10:hit_dep, 11:star_end]
        stack: list[list[Any]] = []

        def _try_push(
            t_rel: str, sym_name: str, at_idx: int, depth: int, cache_mod: bool
        ) -> tuple[tuple[str, Any], bool, bool, int] | None:
            self.ensure_parsed(t_rel)
            if cache_mod:
                if depth > _MAX_RESOLVE_DEPTH:
                    return ("missing", None), False, True, 0
                state = (t_rel, sym_name)
                cached = self._mod_export_cache.get(state)
                if cached is not None:
                    c_val, c_hops = cached
                    if depth + c_hops <= _MAX_RESOLVE_DEPTH:
                        self._mod_export_cache.move_to_end(state)
                        return c_val, False, False, c_hops
                    # Over-budget cache hit: fall through to uncached exploration at `depth` so shorter
                    # alternative star-imports (e.g. `from actual import *`) are still tried!
                if state in local_failed:
                    return ("missing", None), True, False, 0
                p_min_d = self._mod_depth_failed.get(state)
                if p_min_d is not None and depth >= p_min_d:
                    self._mod_depth_failed.move_to_end(state)
                    return ("missing", None), False, True, 0
                min_d_p = local_depth_failed_pure.get(state)
                if min_d_p is not None and depth >= min_d_p:
                    return ("missing", None), False, True, 0
                min_d_c = local_depth_failed_cyc.get(state)
                if min_d_c is not None and depth >= min_d_c:
                    return ("missing", None), True, True, 0
                if state in active:
                    return ("missing", None), True, False, 0
                active.add(state)
            stack.append([t_rel, sym_name, at_idx, depth, cache_mod, 0, -1, None, None, False, False, -1])
            return None

        # Local scope lookups (`cache_root=False`) start at depth=-1 so the first imported module enters at depth=0,
        # making a 512-hop chain `d0 -> d1 -> ... -> d511 -> actual` reach `actual` at exact depth=512 (<= 512)
        # and a 513-hop chain reach `actual` at depth=513 (> 512, rejected)!
        init_depth = 0 if cache_root else -1
        immediate = _try_push(root_rel, root_sym, at_stmt_idx, init_depth, cache_root)
        if immediate is not None:
            return immediate

        delivered: tuple[tuple[str, Any], bool, bool, int] | None = None

        while stack:
            fr = stack[-1]
            t_rel, sym_name, at_idx, depth, cache_mod, stage = fr[0], fr[1], fr[2], fr[3], fr[4], fr[5]

            # Receive result from a completed child frame, if any
            if delivered is not None:
                c_res, c_cyc, c_dep, c_hops = delivered
                delivered = None
                fr[9] = fr[9] or c_cyc
                fr[10] = fr[10] or c_dep
                if stage == 1:
                    if c_res[0] != "missing":
                        tot_hops = c_hops + 1
                        if fr[11] >= 0 and (not fr[9]) and (not fr[10]):
                            self._cache_star_interval((t_rel, sym_name, fr[6], fr[11]), c_res, tot_hops)
                        finished = (c_res, fr[9], fr[10], tot_hops)
                    else:
                        finished = None
                elif stage == 3:
                    # Resumed after `self_subscript` prior lookup (same module -> preserve exact `c_hops`!)
                    if c_res[0] == "class" and not self._has_custom_class_getitem(c_res[1]):
                        ss_val = c_res
                    else:
                        ss_val = ("shadow", None)
                    ss_hops = c_hops
                    if (not c_cyc) and (not c_dep):
                        self._cache_self_sub((t_rel, sym_name, fr[6]), ss_val, ss_hops)
                    finished = (ss_val, fr[9], fr[10], ss_hops)
                else:
                    # stage == 4: resumed after explicit `sym` lookup (+1 import hop)
                    tot_hops = (c_hops + 1) if c_res[0] != "missing" else 0
                    finished = (c_res, fr[9], fr[10], tot_hops)

                if finished is not None:
                    stack.pop()
                    f_res, f_cyc, f_dep, f_hops = finished
                    if cache_mod:
                        st_key = (t_rel, sym_name)
                        active.discard(st_key)
                        if (not f_cyc) and (not f_dep):
                            self._cache_mod_export(st_key, f_res, f_hops)
                        elif f_res[0] == "missing":
                            if f_dep:
                                if not f_cyc:
                                    prev_d = local_depth_failed_pure.get(st_key)
                                    if prev_d is None or depth < prev_d:
                                        local_depth_failed_pure[st_key] = depth
                                    self._cache_mod_depth_failed(st_key, depth)
                                else:
                                    prev_dc = local_depth_failed_cyc.get(st_key)
                                    if prev_dc is None or depth < prev_dc:
                                        local_depth_failed_cyc[st_key] = depth
                            elif f_cyc:
                                local_failed.add(st_key)
                    if not stack:
                        return finished
                    delivered = finished
                    continue

            if stage == 0:
                exp_idx, exp_entry = self._lookup_name_before(t_rel, sym_name, at_idx)
                fr[6] = exp_idx
                fr[7] = exp_entry
                star_idxs, _ = self.file_star_history.get(t_rel, ([], []))
                star_end = (bisect_left(star_idxs, at_idx) - 1) if star_idxs else -1
                if star_end >= 0 and star_idxs[star_end] > exp_idx:
                    fr[11] = star_end
                    si_key = (t_rel, sym_name, exp_idx, star_end)
                    si_cached = self._star_interval_cache.get(si_key)
                    if si_cached is not None:
                        si_val, si_hops = si_cached
                        if depth + si_hops <= _MAX_RESOLVE_DEPTH:
                            self._star_interval_cache.move_to_end(si_key)
                            if si_val[0] != "missing":
                                stack.pop()
                                finished_si = (si_val, fr[9], fr[10], si_hops)
                                if cache_mod:
                                    st_key = (t_rel, sym_name)
                                    active.discard(st_key)
                                    if (not fr[9]) and (not fr[10]):
                                        self._cache_mod_export(st_key, si_val, si_hops)
                                if not stack:
                                    return finished_si
                                delivered = finished_si
                                continue
                            # Cached star-interval miss: skip straight to explicit binding stage 2!
                            fr[5] = 2
                            stage = 2
                        else:
                            fr[8] = self._iter_star_candidates_desc(t_rel, sym_name, exp_idx, at_idx)
                            fr[5] = 1
                            stage = 1
                    else:
                        fr[8] = self._iter_star_candidates_desc(t_rel, sym_name, exp_idx, at_idx)
                        fr[5] = 1
                        stage = 1
                else:
                    fr[11] = -1
                    fr[5] = 2
                    stage = 2

            if stage == 1:
                star_it = fr[8]
                pushed_child = False
                for s_rel in star_it:
                    if not self.is_star_exported(s_rel, sym_name):
                        continue
                    imm = _try_push(s_rel, sym_name, 10**9, depth + 1, True)
                    if imm is not None:
                        c_res, c_cyc, c_dep, c_hops = imm
                        fr[9] = fr[9] or c_cyc
                        fr[10] = fr[10] or c_dep
                        if c_res[0] != "missing":
                            delivered = imm
                            pushed_child = True
                            break
                        continue
                    pushed_child = True
                    break
                if pushed_child:
                    continue
                if fr[11] >= 0 and (not fr[9]) and (not fr[10]):
                    self._cache_star_interval((t_rel, sym_name, fr[6], fr[11]), ("missing", None), 0)
                fr[5] = 2
                stage = 2

            if stage == 2:
                exp_idx = fr[6]
                exp_entry = fr[7]
                finished_direct: tuple[tuple[str, Any], bool, bool, int] | None = None
                if exp_entry is None:
                    finished_direct = (("missing", None), fr[9], fr[10], 0)
                else:
                    kind, payload = exp_entry
                    if kind == "local_class":
                        finished_direct = (("class", payload), fr[9], fr[10], 0)
                    elif kind == "shadow":
                        finished_direct = (("shadow", None), fr[9], fr[10], 0)
                    elif kind == "mod":
                        finished_direct = (("mod", payload), fr[9], fr[10], 0)
                    elif kind == "self_subscript":
                        ss_key = (t_rel, sym_name, exp_idx)
                        cached_ss = self._local_self_sub_cache.get(ss_key)
                        if cached_ss is not None and depth + cached_ss[1] <= _MAX_RESOLVE_DEPTH:
                            self._local_self_sub_cache.move_to_end(ss_key)
                            finished_direct = (cached_ss[0], fr[9], fr[10], cached_ss[1])
                        else:
                            # Over-budget or cache miss: fall through to uncached exploration at `depth`!
                            fr[5] = 3
                            imm = _try_push(t_rel, sym_name, exp_idx, depth, False)
                            if imm is not None:
                                delivered = imm
                            continue
                    elif kind == "sym":
                        fr[5] = 4
                        imm = _try_push(payload[0], payload[1], 10**9, depth + 1, True)
                        if imm is not None:
                            delivered = imm
                        continue
                    else:
                        finished_direct = (("missing", None), fr[9], fr[10], 0)

                assert finished_direct is not None
                stack.pop()
                f_res, f_cyc, f_dep, f_hops = finished_direct
                if cache_mod:
                    st_key = (t_rel, sym_name)
                    active.discard(st_key)
                    if (not f_cyc) and (not f_dep):
                        self._cache_mod_export(st_key, f_res, f_hops)
                    elif f_res[0] == "missing":
                        if f_dep:
                            if not f_cyc:
                                prev_d = local_depth_failed_pure.get(st_key)
                                if prev_d is None or depth < prev_d:
                                    local_depth_failed_pure[st_key] = depth
                                self._cache_mod_depth_failed(st_key, depth)
                            else:
                                prev_dc = local_depth_failed_cyc.get(st_key)
                                if prev_dc is None or depth < prev_dc:
                                    local_depth_failed_cyc[st_key] = depth
                        elif f_cyc:
                            local_failed.add(st_key)
                if not stack:
                    return finished_direct
                delivered = finished_direct

        return ("missing", None), False, False, 0

    def _resolve_in_module(self, t_rel: str, sym_name: str) -> tuple[str, str] | None:
        res, _, _, _ = self._resolve_binding_iter(t_rel, sym_name, at_stmt_idx=10**9, cache_root=True)
        return res[1] if res[0] == "class" else None

    def _resolve_name_as_module(self, cur_rel: str, name: str, at_stmt_idx: int) -> str | None:
        """Resolve *name* at *at_stmt_idx* inside *cur_rel* as a module (honoring statement order & star-imports)."""
        res, _, _, _ = self._resolve_binding_iter(cur_rel, name, at_stmt_idx=at_stmt_idx, cache_root=False)
        return res[1] if res[0] == "mod" else None

    def _resolve_qualified_module(self, cur_rel: str, qual: str, at_stmt_idx: int) -> str | None:
        """Resolve a dotted qualifier like `x` or `x.sub` at *at_stmt_idx* (following re-exports & star-imports)."""
        direct_mod = self._resolve_name_as_module(cur_rel, qual, at_stmt_idx)
        if direct_mod is not None:
            return direct_mod

        if "." in qual:
            parts = qual.split(".")
            for cut in range(len(parts) - 1, 0, -1):
                head = ".".join(parts[:cut])
                tail_parts = parts[cut:]
                head_rel = self._resolve_name_as_module(cur_rel, head, at_stmt_idx)
                if head_rel is not None:
                    base_mod = _module_name_for(head_rel)
                    if base_mod:
                        cand_mod = ".".join([base_mod, *tail_parts])
                        if cand_mod in self.mod_to_rel:
                            return self.mod_to_rel[cand_mod]
                    c_rel = head_rel
                    ok = True
                    for seg in tail_parts:
                        sub_res, _, _, _ = self._resolve_binding_iter(c_rel, seg, at_stmt_idx=10**9, cache_root=True)
                        if sub_res[0] == "mod":
                            c_rel = sub_res[1]
                            continue
                        ok = False
                        break
                    if ok:
                        return c_rel
        return None

    def resolve_base(
        self,
        cur_rel: str,
        qual: str | None,
        bname: str,
        *,
        class_key: tuple[str, str] | None = None,
    ) -> tuple[str, str] | None:
        self.ensure_parsed(cur_rel)
        at_idx = 10**9
        if class_key is not None:
            cinfo = self.class_info.get(class_key)
            if cinfo is not None:
                at_idx = int(cinfo.get("stmt_idx", 10**9))

        if qual is not None:
            t_rel = self._resolve_qualified_module(cur_rel, qual, at_idx)
            if t_rel is not None:
                return self._resolve_in_module(t_rel, bname)
            return None

        # 1. Exact iterative statement-order lookup (handles explicit imports, star-imports, `Base = Base[int]`, and shadows!)
        _exp_idx, exp_entry = self._lookup_name_before(cur_rel, bname, at_idx)
        res, _, hit_dep, _ = self._resolve_binding_iter(cur_rel, bname, at_stmt_idx=at_idx, cache_root=False)
        if res[0] == "class":
            return res[1]
        if res[0] != "missing" or exp_entry is not None or hit_dep:
            return None

        # 2. Fast skip for well-known builtins (zero wasted scans!)
        if bname in _BUILTIN_BASES:
            return None

        # 5. O(|cand_files|) fallback ONLY when no explicit/local/shadow binding exists for `bname`:
        #    Uses precomputed `file_first_import_pos` / `file_first_star_pos` dicts (ZERO scan over trailing imports!).
        if at_idx == 10**9 and (cur_rel, bname) in self.class_info:
            return (cur_rel, bname)
        cand_files = self.classes_by_name_files.get(bname, ())
        if not cand_files:
            return None
        first_imp_map = self.file_first_import_pos.get(cur_rel, {})
        first_star_map = self.file_first_star_pos.get(cur_rel, {})
        imp_hits: list[tuple[str, str]] = []
        for t_rel in cand_files:
            f_imp = first_imp_map.get(t_rel)
            if f_imp is None or f_imp >= at_idx:
                continue
            f_star = first_star_map.get(t_rel)
            if f_star is not None and f_star < at_idx and not self.is_star_exported(t_rel, bname):
                continue
            if (t_rel, bname) in self.class_info:
                imp_hits.append((t_rel, bname))
        if len(imp_hits) == 1:
            return imp_hits[0]

        ext_stars = self.file_ext_star_indices.get(cur_rel, ())
        has_ext_star_before = bool(ext_stars and ext_stars[0] < at_idx)
        if not has_ext_star_before and len(cand_files) == 1:
            only_rel = cand_files[0]
            f_imp = first_imp_map.get(only_rel)
            f_star = first_star_map.get(only_rel)
            is_later_only = f_imp is not None and f_imp >= at_idx
            is_star_blocked = f_star is not None and f_star < at_idx and not self.is_star_exported(only_rel, bname)
            if not is_later_only and not is_star_blocked and (only_rel, bname) in self.class_info:
                return (only_rel, bname)
        return None

    def bases_of(self, key: tuple[str, str]) -> list[tuple[str, str]]:
        cached = self._bases_cache.get(key)
        if cached is not None:
            return cached
        crel = key[0]
        self.ensure_parsed(crel)
        info = self.class_info.get(key)
        if not info:
            self._bases_cache[key] = []
            return []
        rbases: list[tuple[str, str]] = []
        for qual, bname in info["base_refs"]:
            target = self.resolve_base(crel, qual, bname, class_key=key)
            if target is not None and target != key and target not in rbases:
                rbases.append(target)
        self._bases_cache[key] = rbases
        return rbases

    def is_subclassed(self, key: tuple[str, str]) -> bool:
        """O(1) amortized reverse-subclass lookup (built lazily once across resolved bases, handling aliases!)."""
        if self._subclasses_by_base is None:
            rev: dict[tuple[str, str], set[tuple[str, str]]] = {}
            for ckey, info in self.class_info.items():
                if info["base_refs"]:
                    for bkey in self.bases_of(ckey):
                        rev.setdefault(bkey, set()).add(ckey)
            self._subclasses_by_base = rev
        return bool(self._subclasses_by_base.get(key))


def _extract_membrane_indexed(
    sources: Mapping[str, str],
    all_events: Sequence[Any],
    focus_ids: Sequence[str],
    idx: _DemandASTIndex,
    *,
    max_chars: int = 4200,
) -> dict[str, Any]:
    ev_by_id = {ev.event_id: ev for ev in all_events}
    sym_spans: dict[str, tuple[str, int, int]] = {}
    for ev in all_events:
        sym_spans[ev.event_id] = (ev.path, ev.start_line, ev.end_line)

    # Extract leaf classes `(path, cls_name)`, method names, focus paths, and body tokens
    leaf_classes: set[tuple[str, str]] = set()
    leaf_method_names: set[str] = set()
    leaf_body_tokens: set[str] = set()
    focus_paths: set[str] = set()
    for cid in focus_ids:
        span = sym_spans.get(cid)
        if span is None and "::" in cid:
            cand_path = cid.split("::", 1)[0]
            if cand_path in sources:
                idx.ensure_parsed(cand_path)
                for s in idx.symbols_for(cand_path):
                    if s["event_id"] == cid:
                        span = (s["path"], s["start_line"], s["end_line"])
                        break
        if span is not None:
            ev_path, s_ln, e_ln = span
            focus_paths.add(ev_path)
            idx.ensure_parsed(ev_path)
            src_lines = sources.get(ev_path, "").splitlines()
            body = "\n".join(src_lines[s_ln - 1 : e_ln])
            leaf_body_tokens.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", body))
        elif "::" in cid:
            ev_path = cid.split("::", 1)[0]
            if ev_path in sources:
                focus_paths.add(ev_path)
                idx.ensure_parsed(ev_path)
            else:
                continue
        else:
            continue

        sym = cid.split("::")[-1]
        if "." in sym:
            cls_name, meth_name = sym.split(".", 1)
            leaf_method_names.add(meth_name)
            if (ev_path, cls_name) in idx.class_info:
                leaf_classes.add((ev_path, cls_name))
            elif len(idx.classes_by_name_files.get(cls_name, ())) == 1:
                only_rel = idx.classes_by_name_files[cls_name][0]
                if (only_rel, cls_name) in idx.class_info:
                    leaf_classes.add((only_rel, cls_name))
        else:
            if (ev_path, sym) in idx.class_info:
                leaf_classes.add((ev_path, sym))
            elif len(idx.classes_by_name_files.get(sym, ())) == 1:
                only_rel = idx.classes_by_name_files[sym][0]
                if (only_rel, sym) in idx.class_info:
                    leaf_classes.add((only_rel, sym))

    # 1. Climb inheritance graph upward over `(path, cls_name)` keys (preserving `sub_path` for sibling detection!)
    ancestors: list[dict[str, str]] = []
    seen_anc: set[tuple[str, str]] = set()
    visited_climb: set[tuple[str, str]] = set(leaf_classes)
    queue = list(sorted(leaf_classes))
    while queue:
        cur = queue.pop(0)
        for bkey in idx.bases_of(cur):
            ancestors.append({
                "sub": cur[1],
                "sub_path": cur[0],
                "base": bkey[1],
                "base_path": bkey[0],
            })
            if bkey not in seen_anc:
                seen_anc.add(bkey)
            if bkey not in visited_climb:
                visited_climb.add(bkey)
                queue.append(bkey)

    abi_contracts: list[str] = []
    seen_abi: set[str] = set()
    for anc_key in sorted(seen_anc):
        anc_name = anc_key[1]
        for am in idx.class_info.get(anc_key, {}).get("abstract_methods") or ():
            contract = f"{anc_name}.{am}"
            if contract not in seen_abi:
                seen_abi.add(contract)
                abi_contracts.append(contract)

    trunk_summary: list[str] = []
    if ancestors:
        trunk_summary.append(
            "Inheritance hierarchy above leaves (E_M): "
            + ", ".join(f"{a['sub']} -> {a['base']} ({a['base_path']})" for a in ancestors[:8])
        )
    if abi_contracts:
        trunk_summary.append(
            "Boundary ABI contracts (∂M — DO NOT rename or break signatures): " + ", ".join(abi_contracts[:10])
        )

    # 2. Pure call-graph climb on ancestor / subclassed base classes
    subclassed_leaves = [c for c in sorted(leaf_classes) if c not in seen_anc and idx.is_subclassed(c)]
    strict_bases = list(dict.fromkeys([*sorted(seen_anc), *subclassed_leaves]))
    ranked_methods: list[tuple[int, str, dict[str, Any], str]] = []
    for ckey in strict_bases:
        cinfo = idx.class_info.get(ckey)
        if not cinfo:
            continue
        crel, cname = ckey
        clines = sources.get(crel, "").splitlines()
        is_strict_anc = ckey in seen_anc
        for mname, (sline, eline) in cinfo["methods"].items():
            ev_id = f"{crel}::{cname}.{mname}"
            if ev_id not in ev_by_id or (eline - sline) > 110:
                continue
            mbody = "\n".join(clines[sline - 1 : eline])
            if "NotImplementedError" in mbody or ((eline - sline) <= 2 and "pass" in mbody):
                continue
            calls_leaf = any(
                (f"self.{lm}(" in mbody or f".{lm}(" in mbody)
                for lm in leaf_method_names
                if lm != mname
            )
            referenced_by_leaf = mname in leaf_body_tokens and not mname.startswith("__")
            is_public_helper = (not mname.startswith("_")) and (eline - sline) <= 35
            if is_strict_anc and calls_leaf:
                prio, why = 0, "ancestor calling overridden leaf"
            elif calls_leaf:
                prio, why = 1, "base method calling leaf"
            elif is_strict_anc and referenced_by_leaf:
                prio, why = 2, "ancestor method referenced by leaf"
            elif is_strict_anc and is_public_helper:
                prio, why = 3, "compact ancestor public API"
            else:
                continue
            meta = {"event_id": ev_id, "why": why, "start_line": sline, "end_line": eline}
            ranked_methods.append((prio, ev_id, meta, f"  - Owning seam `{ev_id}` ({why}, lines {sline}-{eline})"))

    ranked_methods.sort(key=lambda x: (x[0], x[1]))
    seen_m: set[str] = set()
    exterior_methods: list[dict[str, Any]] = []
    trunk_event_ids: list[str] = []
    for _, ev_id, meta, sline_txt in ranked_methods:
        if ev_id in seen_m:
            continue
        seen_m.add(ev_id)
        if len(trunk_event_ids) < 6:
            trunk_event_ids.append(ev_id)
            exterior_methods.append(meta)
        if len(exterior_methods) <= 8:
            trunk_summary.append(sline_txt)

    # 3. Compact shared modules ranked strictly by true AST import fan-in (+ direct focus/ancestor imports)
    relevant_importers = focus_paths | {k[0] for k in seen_anc}
    imported_by_relevant: set[str] = set()
    imported_syms_by_target: dict[str, set[str]] = {}
    for irel in relevant_importers:
        for tgt in idx.file_imports_files.get(irel, ()):
            imported_by_relevant.add(tgt)
        for local_sym, (tgt, orig_sym) in idx.file_symbol_imports.get(irel, {}).items():
            imported_syms_by_target.setdefault(tgt, set()).add(orig_sym)
            imported_syms_by_target.setdefault(tgt, set()).add(local_sym)

    cand_shared: list[tuple[int, int, str, int]] = []
    for rel, src in sources.items():
        if Path(rel).name == "__init__.py":
            continue
        n_lines = src.count("\n") + (1 if src and not src.endswith("\n") else 0)
        if n_lines > 320 or n_lines < 3:
            continue
        fan_in = idx.import_fan_in.get(rel, 0)
        is_rel_imp = rel in imported_by_relevant
        if is_rel_imp or fan_in >= 2:
            cand_shared.append((0 if is_rel_imp else 1, -fan_in, rel, n_lines))
    cand_shared.sort()

    ranked_files: list[tuple[int, int, str, dict[str, Any], str]] = []
    for _, neg_fan, rel, n_lines in cand_shared[:24]:
        defs = idx.file_defs.get(rel, set())
        if not defs:
            continue
        fan_in = -neg_fan
        ref_hits: list[str] = []
        if rel in imported_by_relevant:
            explicit_syms = imported_syms_by_target.get(rel, set())
            ref_hits = sorted(
                d for d in defs
                if len(d) >= 4 and (d in explicit_syms or d in leaf_body_tokens)
            )
        if ref_hits or fan_in >= 2:
            hit_desc = ", ".join(ref_hits[:5]) if ref_hits else f"fan_in={fan_in}"
            prio = 0 if (ref_hits and fan_in >= 2) else (1 if ref_hits else 2)
            fmeta = {"path": rel, "lines": n_lines, "fan_in": fan_in, "symbols": ref_hits[:6]}
            ranked_files.append((
                prio,
                -fan_in,
                rel,
                fmeta,
                f"  - Shared module `{rel}` ({n_lines} lines, fan_in={fan_in}; symbols: {hit_desc})",
            ))

    ranked_files.sort(key=lambda x: (x[0], x[1], x[2]))
    shared_modules = [fmeta for _, _, _, fmeta, _ in ranked_files[:3]]
    trunk_files = [m["path"] for m in shared_modules]
    for _, _, _, _, sline_txt in ranked_files[:4]:
        trunk_summary.append(sline_txt)

    summary_text = (
        "=== ARCHITECTURAL MEMBRANE MAP (E_M / ∂M SEAMS ABOVE LEAVES) ===\n" + "\n".join(trunk_summary[:14])
        if trunk_summary
        else ""
    )

    # Strictly budget the ENTIRE `rendered_block` (including summary & block separators) to <= `max_chars`!
    total_budget = max(0, int(max_chars))
    blocks: list[str] = []
    hydrated_ids: list[str] = []
    used_total = 0

    if summary_text and total_budget > 0:
        has_hydrates = bool(trunk_event_ids or trunk_files)
        summary_cap = (
            min(total_budget, max(total_budget // 3, 1200))
            if (has_hydrates and total_budget >= 600)
            else total_budget
        )
        sum_blk = _cap_block(summary_text, summary_cap)
        if sum_blk:
            blocks.append(sum_blk)
            used_total = len(sum_blk)

    rem_after_summary = max(0, total_budget - used_total)
    method_budget = (
        rem_after_summary // 2
        if (trunk_event_ids and trunk_files)
        else (rem_after_summary if trunk_event_ids else 0)
    )

    used_m = 0
    if trunk_event_ids and method_budget > 0:
        for h in hydrate_spans(all_events, sources, trunk_event_ids):
            sep = 2 if blocks else 0
            avail = min(method_budget - used_m, total_budget - used_total) - sep
            if avail < 64:
                break
            numbered = "\n".join(f"{h.start_line + i:4d}: {ln}" for i, ln in enumerate(h.source.splitlines()))
            blk = f"### Trunk Seam Span: {h.event_id} (lines {h.start_line}-{h.end_line})\n{numbered}"
            clipped = _cap_block(blk, avail)
            if not clipped:
                break
            blocks.append(clipped)
            used_total += sep + len(clipped)
            used_m += sep + len(clipped)
            hydrated_ids.append(h.event_id)

    for idx_f, rel in enumerate(trunk_files):
        rem_global = total_budget - used_total
        sep = 2 if blocks else 0
        if rem_global - sep < 80:
            break
        remaining_files = len(trunk_files) - idx_f
        per_file = max(80, (rem_global - sep) // max(1, remaining_files))
        avail = min(per_file, rem_global - sep)
        src = sources[rel]
        numbered = "\n".join(f"{i+1:4d}: {ln}" for i, ln in enumerate(src.splitlines()))
        blk = f"### Trunk Seam File: {rel}\n{numbered}"
        clipped = _cap_block(blk, avail)
        if not clipped:
            break
        blocks.append(clipped)
        used_total += sep + len(clipped)
        hydrated_ids.append(rel)

    rendered = "\n\n".join(blocks)
    if len(rendered) > total_budget:
        rendered = _cap_block(rendered, total_budget)

    return {
        "ancestors": ancestors,
        "abi_contracts": abi_contracts,
        "exterior_methods": exterior_methods,
        "shared_modules": shared_modules,
        "hydrated_ids": hydrated_ids,
        "summary_text": summary_text,
        "rendered_block": rendered,
    }


def extract_membrane(
    sources: Mapping[str, str],
    all_events: Sequence[Any],
    focus_ids: Sequence[str],
    *,
    max_chars: int = 4200,
) -> dict[str, Any]:
    """Pure-AST in-memory `<1 ms` Membrane Detector (zero LLM calls, zero repo-specific keywords).

    Climbs UP from `focus_ids` using only domain-agnostic AST graph topology:
      1. Per-path inheritance edges (`Sub -> Base`, including generic subscripts) + `@abstractmethod` ABI contracts (`∂M`).
      2. Ancestor methods that directly invoke an overridden leaf method (`Base.m -> self.<leaf>`)
         or compact ancestor public helpers referenced by leaves (`E_M`).
      3. Compact shared modules (`<= 320` lines) ranked strictly by intra-repo AST import fan-in (`E_M`).
    """
    idx = _DemandASTIndex(sources, eager_all=True)
    return _extract_membrane_indexed(sources, all_events, focus_ids, idx, max_chars=max_chars)


def _is_denied_path(
    rel: str,
    name: str,
    *,
    root_prefixes: Sequence[str],
    is_dir: bool,
    skip_path_fn: Callable[[str], bool] | None,
) -> bool:
    """Evaluate deny-list against relative name, rel path, AND EVERY root-prefixed context path."""
    cands: list[str] = []
    if name:
        cands.append(name)
    if rel:
        cands.append(rel)
    for rp in root_prefixes:
        if not rp:
            continue
        cands.append(f"{rp}/{rel}" if rel else rp)
    for c in cands:
        if _matches_deny_list(c):
            return True
        if is_dir and _matches_deny_list(c + "/_"):
            return True
    if skip_path_fn is not None:
        for c in cands:
            if c == name and name != rel:
                continue
            if skip_path_fn(c) or (is_dir and skip_path_fn(c + "/_")):
                return True
    return False


def _read_bounded_fd(
    fd: int,
    *,
    max_file_bytes: int,
    max_remaining: int,
    seen_inodes: set[tuple[int, int]],
) -> tuple[str | None, int]:
    """Deduplicate hardlinks BEFORE reading and charge EVERY read byte immediately against ceilings."""
    try:
        st = os.fstat(fd)
    except OSError:
        return None, 0
    if not stat.S_ISREG(st.st_mode):
        return None, 0
    inode = (st.st_dev, st.st_ino)
    if inode in seen_inodes:
        return None, 0
    seen_inodes.add(inode)
    if max_remaining <= 0 or st.st_size > max_file_bytes or st.st_size > max_remaining:
        return None, 0

    hard_cap = min(max_file_bytes, max_remaining)
    read_limit = hard_cap + 1
    buf = bytearray()
    bytes_read = 0
    try:
        while bytes_read < read_limit:
            chunk = os.read(fd, min(_READ_CHUNK_BYTES, read_limit - bytes_read))
            if not chunk:
                break
            buf.extend(chunk)
            bytes_read += len(chunk)
    except OSError:
        return None, bytes_read
    if bytes_read > hard_cap:
        return None, bytes_read
    text = buf.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    return text, bytes_read


def _collect_repo_sources_dirfd(
    root_fd: int,
    *,
    root_prefixes: tuple[str, ...],
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
    skip_path_fn: Callable[[str], bool] | None,
) -> dict[str, str]:
    """Walk a pinned directory fd via `O_NOFOLLOW`/`O_DIRECTORY` with deny-list & incremental byte/file ceilings."""
    sources: dict[str, str] = {}
    total_bytes = 0
    seen_file_inodes: set[tuple[int, int]] = set()
    seen_dir_inodes: set[tuple[int, int]] = set()
    try:
        st_root = os.fstat(root_fd)
        if not stat.S_ISDIR(st_root.st_mode):
            return sources
        seen_dir_inodes.add((st_root.st_dev, st_root.st_ino))
    except OSError:
        return sources

    dir_flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    file_flags = (
        os.O_RDONLY
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_BINARY", 0)
    )
    visited_dirs = 0
    visited_entries = 0
    max_dirs = max(256, max_files * 8)
    max_entries = max(8192, max_files * 64)

    def _walk_fd(cur_fd: int, rel_prefix: str) -> None:
        nonlocal total_bytes, visited_dirs, visited_entries
        if (
            len(sources) >= max_files
            or total_bytes >= max_total_bytes
            or visited_dirs >= max_dirs
            or visited_entries >= max_entries
        ):
            return
        visited_dirs += 1
        try:
            entries = sorted(os.listdir(cur_fd))
        except OSError:
            return

        py_names: list[str] = []
        sub_candidates: list[str] = []
        for name in entries:
            if name in (".", ".."):
                continue
            visited_entries += 1
            if visited_entries > max_entries:
                return
            rel = f"{rel_prefix}/{name}" if rel_prefix else name
            if name.endswith(".py"):
                if _is_denied_path(rel, name, root_prefixes=root_prefixes, is_dir=False, skip_path_fn=skip_path_fn):
                    continue
                if not (_is_test_path(rel) or rel == "setup.py" or name == "conftest.py"):
                    py_names.append(name)
                continue
            if name in _SKIP_DIRS or name.startswith(".") or name.lower() in ("test", "tests"):
                continue
            if _is_denied_path(rel, name, root_prefixes=root_prefixes, is_dir=True, skip_path_fn=skip_path_fn):
                continue
            sub_candidates.append(name)

        for name in py_names:
            if len(sources) >= max_files or total_bytes >= max_total_bytes:
                return
            rel = f"{rel_prefix}/{name}" if rel_prefix else name
            try:
                ffd = os.open(name, file_flags, dir_fd=cur_fd)
            except OSError:
                continue
            try:
                text, nbytes = _read_bounded_fd(
                    ffd,
                    max_file_bytes=max_file_bytes,
                    max_remaining=max_total_bytes - total_bytes,
                    seen_inodes=seen_file_inodes,
                )
            finally:
                try:
                    os.close(ffd)
                except OSError:
                    pass
            total_bytes += nbytes
            if text is None:
                continue
            sources[rel] = text

        if not rel_prefix:
            sub_candidates.sort(key=lambda d: (1 if d == "lab" else 0, d))

        for name in sub_candidates:
            if (
                len(sources) >= max_files
                or total_bytes >= max_total_bytes
                or visited_dirs >= max_dirs
                or visited_entries >= max_entries
            ):
                return
            rel = f"{rel_prefix}/{name}" if rel_prefix else name
            try:
                sub_fd = os.open(name, dir_flags, dir_fd=cur_fd)
            except OSError:
                continue
            try:
                st_sub = os.fstat(sub_fd)
                if not stat.S_ISDIR(st_sub.st_mode):
                    continue
                d_key = (st_sub.st_dev, st_sub.st_ino)
                if d_key in seen_dir_inodes:
                    continue
                seen_dir_inodes.add(d_key)
                _walk_fd(sub_fd, rel)
            finally:
                try:
                    os.close(sub_fd)
                except OSError:
                    pass

    _walk_fd(root_fd, "")
    return sources


def _collect_repo_sources_path_fallback(
    root: Path,
    *,
    root_prefixes: tuple[str, ...],
    max_files: int,
    max_file_bytes: int,
    max_total_bytes: int,
    skip_path_fn: Callable[[str], bool] | None,
) -> dict[str, str]:
    """Windows / non-dir_fd fallback enforcing deny-list, no-symlink, hardlink dedup, and incremental ceilings."""
    sources: dict[str, str] = {}
    total_bytes = 0
    seen_inodes: set[tuple[int, int]] = set()
    try:
        st_root = os.lstat(root)
        if stat.S_ISLNK(st_root.st_mode) or getattr(st_root, "st_reparse_tag", 0) != 0 or not stat.S_ISDIR(st_root.st_mode):
            return sources
        root_real = root.resolve()
        if root_real != root:
            return sources
    except OSError:
        return sources

    file_flags = (
        os.O_RDONLY
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_BINARY", 0)
    )
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        if len(sources) >= max_files or total_bytes >= max_total_bytes:
            break
        cur_dir = Path(dirpath)
        try:
            if not cur_dir.resolve().is_relative_to(root_real):
                dirnames.clear()
                continue
        except OSError:
            dirnames.clear()
            continue

        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in _SKIP_DIRS or d.startswith(".") or d.lower() in ("test", "tests"):
                continue
            cand_dir = cur_dir / d
            if cand_dir.is_symlink():
                continue
            try:
                st_d = os.lstat(cand_dir)
                if getattr(st_d, "st_reparse_tag", 0) != 0:
                    continue
                resolved_d = cand_dir.resolve()
                if not resolved_d.is_relative_to(root_real):
                    continue
            except OSError:
                continue
            rel_d = cand_dir.relative_to(root).as_posix()
            if _is_denied_path(rel_d, d, root_prefixes=root_prefixes, is_dir=True, skip_path_fn=skip_path_fn):
                continue
            kept_dirs.append(d)
        if cur_dir == root:
            kept_dirs.sort(key=lambda d: (1 if d == "lab" else 0, d))
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if len(sources) >= max_files or total_bytes >= max_total_bytes:
                break
            if not fname.endswith(".py"):
                continue
            fp = cur_dir / fname
            if fp.is_symlink():
                continue
            rel = fp.relative_to(root).as_posix()
            if _is_test_path(rel) or rel == "setup.py" or fname == "conftest.py":
                continue
            if _is_denied_path(rel, fname, root_prefixes=root_prefixes, is_dir=False, skip_path_fn=skip_path_fn):
                continue
            try:
                st_f = os.lstat(fp)
                if stat.S_ISLNK(st_f.st_mode) or getattr(st_f, "st_reparse_tag", 0) != 0:
                    continue
                if not fp.resolve().is_relative_to(root_real):
                    continue
                ffd = os.open(os.fspath(fp), file_flags)
            except OSError:
                continue
            try:
                text, nbytes = _read_bounded_fd(
                    ffd,
                    max_file_bytes=max_file_bytes,
                    max_remaining=max_total_bytes - total_bytes,
                    seen_inodes=seen_inodes,
                )
            finally:
                try:
                    os.close(ffd)
                except OSError:
                    pass
            total_bytes += nbytes
            if text is None:
                continue
            sources[rel] = text
    return sources


def extract_membrane_from_repo(
    repo_root: str | Path,
    focus_ids: Sequence[str] | None = None,
    *,
    task: str = "",
    max_files: int = 400,
    max_chars: int = 4200,
    max_file_bytes: int = 1_000_000,
    max_total_bytes: int = 16_000_000,
    dir_fd: int | None = None,
    skip_path_fn: Callable[[str], bool] | None = None,
    root_context_path: str | Path | None = None,
) -> dict[str, Any]:
    """Scan local Python files under *repo_root* and build a zero-LLM pure-AST Membrane Map.

    Fails closed (`FileNotFoundError`) if *repo_root* does not exist or is not a directory,
    walks via pinned `dir_fd` + `O_NOFOLLOW` when supported (preventing TOCTOU symlink swaps),
    applies the unconditional sensitive-path deny-list on BOTH `real_root` and `root_context_path`
    (never letting a benign context override a sensitive root), enforces incremental byte/file
    ceilings (deduplicating hardlinks before reading and charging all read bytes), and parses
    each scanned file once via Python's `ast.parse`.
    """
    lim_files = max(1, int(max_files))
    lim_file_bytes = max(1, int(max_file_bytes))
    lim_total_bytes = max(1, int(max_total_bytes))
    can_dirfd = (os.open in os.supports_dir_fd) and hasattr(os, "O_DIRECTORY")

    def _unique_prefixes(*paths: str | Path | None) -> tuple[str, ...]:
        seen: list[str] = []
        for p in paths:
            if p is None:
                continue
            s = Path(p).as_posix().rstrip("/")
            if s and s not in seen:
                seen.append(s)
        return tuple(seen)

    root_label: str
    sources: dict[str, str]
    if dir_fd is not None:
        if not can_dirfd:
            raise OSError(errno.ENOTSUP, "dir_fd traversal is not supported on this platform")
        root_label = str(repo_root)
        root_prefixes = _unique_prefixes(repo_root, root_context_path)
        if _is_denied_path("", "", root_prefixes=root_prefixes, is_dir=True, skip_path_fn=skip_path_fn):
            sources = {}
        else:
            sources = _collect_repo_sources_dirfd(
                dir_fd,
                root_prefixes=root_prefixes,
                max_files=lim_files,
                max_file_bytes=lim_file_bytes,
                max_total_bytes=lim_total_bytes,
                skip_path_fn=skip_path_fn,
            )
    else:
        raw_root = Path(repo_root).expanduser()
        if not raw_root.exists() or not raw_root.is_dir():
            raise FileNotFoundError(f"Repository root does not exist or is not a directory: {repo_root}")
        root = raw_root.resolve()
        root_label = str(root)
        root_prefixes = _unique_prefixes(root, raw_root, root_context_path)
        if _is_denied_path("", "", root_prefixes=root_prefixes, is_dir=True, skip_path_fn=skip_path_fn):
            sources = {}
        elif can_dirfd:
            open_flags = (
                os.O_RDONLY
                | getattr(os, "O_DIRECTORY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_CLOEXEC", 0)
            )
            try:
                opened_fd = os.open(os.fspath(root), open_flags)
            except OSError as exc:
                raise FileNotFoundError(f"Repository root does not exist or is not a directory: {repo_root}") from exc
            try:
                sources = _collect_repo_sources_dirfd(
                    opened_fd,
                    root_prefixes=root_prefixes,
                    max_files=lim_files,
                    max_file_bytes=lim_file_bytes,
                    max_total_bytes=lim_total_bytes,
                    skip_path_fn=skip_path_fn,
                )
            finally:
                try:
                    os.close(opened_fd)
                except OSError:
                    pass
        else:
            sources = _collect_repo_sources_path_fallback(
                root,
                root_prefixes=root_prefixes,
                max_files=lim_files,
                max_file_bytes=lim_file_bytes,
                max_total_bytes=lim_total_bytes,
                skip_path_fn=skip_path_fn,
            )

    idx = _DemandASTIndex(sources, eager_all=True)
    chosen = [str(x).strip() for x in (focus_ids or ()) if str(x).strip()]
    if not chosen and sources:
        q_terms = _query_terms(task)
        if q_terms:
            q_list = sorted(q_terms, key=len, reverse=True)
            q_rx = re.compile("|".join(re.escape(t) for t in q_list), re.IGNORECASE)
            file_hits: list[tuple[int, int, str]] = []
            for rel, src in sources.items():
                rel_low = rel.lower()
                p_hits = sum(1 for t in q_list if t in rel_low)
                src_low = src.lower()
                tot_hits = sum(1 for t in q_list if (t in rel_low or t in src_low))
                if tot_hits > 0:
                    file_hits.append((-tot_hits, -p_hits, rel))
            file_hits.sort()
            cand_rels = [rel for _, _, rel in file_hits[:8]]
        else:
            q_rx = None
            cand_rels = list(sources.keys())[:8]

        scored: list[tuple[int, str]] = []
        lines_cache: dict[str, list[str]] = {}
        for rel in cand_rels:
            syms = idx.symbols_for(rel)
            if not syms:
                continue
            lines = lines_cache.get(rel)
            if lines is None:
                lines = sources[rel].splitlines()
                lines_cache[rel] = lines
            for sym in syms:
                kind = sym["kind"]
                if kind not in ("func", "async_func", "function", "method", "class"):
                    continue
                if kind == "class" and (sym["end_line"] - sym["start_line"]) > 220:
                    continue
                body = "\n".join(lines[sym["start_line"] - 1 : min(sym["end_line"], sym["start_line"] + 80)])
                hay = sym["event_id"] + " " + body
                if q_rx is not None:
                    if not q_rx.search(hay):
                        continue
                    overlap = len(q_terms & _query_terms(hay))
                else:
                    overlap = 1
                if overlap > 0:
                    scored.append((overlap, sym["event_id"]))
        scored.sort(key=lambda x: (-x[0], x[1]))
        chosen = [eid for _, eid in scored[:10]]

    # Skeletonize ONLY ancestor / subclassed base files that actually need owning-seam hydration!
    skel_paths: set[str] = set()
    seed_classes: list[tuple[str, str]] = []
    for cid in chosen:
        if "::" not in cid:
            continue
        rel, sym = cid.split("::", 1)
        cls_name = sym.split(".", 1)[0] if "." in sym else sym
        if (rel, cls_name) in idx.class_info:
            seed_classes.append((rel, cls_name))
        elif len(idx.classes_by_name_files.get(cls_name, ())) == 1:
            only_rel = idx.classes_by_name_files[cls_name][0]
            if (only_rel, cls_name) in idx.class_info:
                seed_classes.append((only_rel, cls_name))

    seen_c: set[tuple[str, str]] = set(seed_classes)
    q_c = list(seed_classes)
    while q_c:
        cur = q_c.pop(0)
        bases = idx.bases_of(cur)
        for bkey in bases:
            skel_paths.add(bkey[0])
            if bkey not in seen_c:
                seen_c.add(bkey)
                q_c.append(bkey)
        if cur in seed_classes and idx.is_subclassed(cur):
            skel_paths.add(cur[0])

    all_events: list[Any] = []
    for rel in sorted(skel_paths):
        if rel in sources:
            all_events.extend(extract_file_skeleton(sources[rel], rel))

    res = _extract_membrane_indexed(sources, all_events, chosen, idx, max_chars=max_chars)
    res["repo_root"] = root_label
    res["scanned_files"] = len(sources)
    res["focus_ids"] = chosen
    return res


def recommend_scope(
    task: str,
    *,
    membrane: Mapping[str, Any] | None = None,
    touched_files: Sequence[str] = (),
    requested_scope: str = "auto",
) -> dict[str, Any]:
    """Deterministic `<1 ms` Valence-0 scope classifier (`surgical` vs `wide`).

    `surgical`: narrow single-seam fix — freeze ∂M, error messages, and shared helpers.
    `wide`: systemic cross-membrane sweep — allowed to reshape E_M seams / registries across files.
    """
    req = str(requested_scope or "auto").strip().lower()
    if req not in SCOPE_CHOICES:
        raise ValueError(f"Unsupported scope {requested_scope!r}; choose one of {SCOPE_CHOICES}")
    if req in ("surgical", "wide"):
        return {
            "requested": req,
            "scope": req,
            "overridden": True,
            "signals": [f"explicit:{req}"],
            "reason": f"Explicitly requested --scope {req}.",
        }

    text = str(task or "")
    wide_signals: list[str] = []
    surgical_signals: list[str] = []

    for name, pat in _WIDE_TASK_PATTERNS:
        if pat.search(text):
            wide_signals.append(f"wide:{name}")
    for name, pat in _SURGICAL_TASK_PATTERNS:
        if pat.search(text):
            surgical_signals.append(f"surgical:{name}")

    clean_touched = sorted({str(f).strip() for f in touched_files if str(f).strip()})
    if len(clean_touched) >= 3:
        wide_signals.append(f"wide:touched_files={len(clean_touched)}")
    elif len(clean_touched) == 1:
        surgical_signals.append("surgical:single_file")

    if isinstance(membrane, Mapping):
        ancs = membrane.get("ancestors") or ()
        subs_by_base: dict[tuple[str, str], set[tuple[str, str]]] = {}
        for a in ancs:
            if not isinstance(a, Mapping):
                continue
            sub = str(a.get("sub") or "").strip()
            sub_path = str(a.get("sub_path") or "").strip()
            base = str(a.get("base") or "").strip()
            bpath = str(a.get("base_path") or "").strip()
            if sub and base:
                subs_by_base.setdefault((bpath, base), set()).add((sub_path, sub))
        max_siblings = max((len(subs) for subs in subs_by_base.values()), default=0)
        if max_siblings >= 2 and not any("error_or_grammar_contract" in s for s in surgical_signals):
            wide_signals.append(f"wide:sibling_subclasses={max_siblings}")

    # Fail-closed toward `surgical` unless wide signals strictly outnumber surgical signals!
    if wide_signals and len(wide_signals) > len(surgical_signals):
        chosen = "wide"
        reason = f"Auto-selected wide scope ({', '.join(wide_signals)})."
    else:
        chosen = "surgical"
        sigs = surgical_signals or ["default:fail_closed_surgical"]
        reason = f"Auto-selected surgical scope ({', '.join(sigs)})."

    return {
        "requested": "auto",
        "scope": chosen,
        "overridden": False,
        "signals": [*wide_signals, *surgical_signals],
        "reason": reason,
    }
