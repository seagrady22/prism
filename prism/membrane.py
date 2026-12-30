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
using demand-driven AST indexing (skeletonizing only focused and ancestor seam files).
Also provides deterministic `<1 ms` scope routing (`recommend_scope`: `surgical` vs `wide`)
so Lost-Wax Reasoning (`prism reason --membrane --scope auto|surgical|wide`) matches its
blast radius to the task before casting.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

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

_CLASS_DECL_RX = re.compile(r"^class[ \t]+([A-Za-z_][A-Za-z0-9_]*)\b", re.MULTILINE)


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
    s = str(text or "")
    if len(s) <= max_chars:
        return s
    cut = s.rfind("\n", 0, max_chars)
    if cut < max_chars // 2:
        cut = max_chars
    return s[:cut] + "\n... [truncated]"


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


def _iter_import_nodes_from_tree(tree: ast.Module) -> list[ast.Import | ast.ImportFrom]:
    """Walk only statement blocks (never expression subtrees) to collect every `Import`/`ImportFrom`."""
    out: list[ast.Import | ast.ImportFrom] = []
    stack: list[ast.stmt] = list(tree.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out.append(node)
            continue
        body = getattr(node, "body", None)
        if isinstance(body, list):
            stack.extend(body)
        orelse = getattr(node, "orelse", None)
        if isinstance(orelse, list):
            stack.extend(orelse)
        finalbody = getattr(node, "finalbody", None)
        if isinstance(finalbody, list):
            stack.extend(finalbody)
        handlers = getattr(node, "handlers", None)
        if isinstance(handlers, list):
            for h in handlers:
                hbody = getattr(h, "body", None)
                if isinstance(hbody, list):
                    stack.extend(hbody)
        cases = getattr(node, "cases", None)
        if isinstance(cases, list):
            for c in cases:
                cbody = getattr(c, "body", None)
                if isinstance(cbody, list):
                    stack.extend(cbody)
    return out


def _extract_import_nodes_fast(src: str) -> list[ast.Import | ast.ImportFrom]:
    """Parse ONLY import statements (including multi-line & indented lazy imports) via `ast.parse`, skipping docstrings."""
    if "import " not in src and "import\t" not in src and "import(" not in src:
        return []
    lines = src.splitlines()
    snippets: list[str] = []
    in_quote: str | None = None
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        if in_quote is not None:
            if in_quote in ln and ln.count(in_quote) % 2 == 1:
                in_quote = None
            i += 1
            continue
        st = ln.lstrip()
        if not st or st.startswith("#"):
            i += 1
            continue
        if st.startswith(('"""', "'''", 'r"""', "r'''", 'f"""', "f'''", 'b"""', "b'''", 'u"""', "u'''")):
            q = '"""' if '"""' in st[:4] else "'''"
            if st.count(q) % 2 == 1:
                in_quote = q
            i += 1
            continue
        if (st.startswith("import ") or st.startswith("from ")) and "import" in st:
            buf = [st]
            opens = st.count("(") - st.count(")")
            while (opens > 0 or st.rstrip().endswith("\\")) and i + 1 < n:
                i += 1
                st = lines[i].strip()
                buf.append(st)
                opens += st.count("(") - st.count(")")
            snippets.append("\n".join(buf))
            i += 1
            continue
        for q in ('"""', "'''"):
            if q in st and st.count(q) % 2 == 1:
                in_quote = q
                break
        i += 1
    if not snippets:
        return []
    joined = "\n".join(snippets)
    try:
        tree = ast.parse(joined)
        return [nd for nd in tree.body if isinstance(nd, (ast.Import, ast.ImportFrom))]
    except SyntaxError:
        nodes: list[ast.Import | ast.ImportFrom] = []
        for sn in snippets:
            try:
                sub = ast.parse(sn)
                nodes.extend(nd for nd in sub.body if isinstance(nd, (ast.Import, ast.ImportFrom)))
            except SyntaxError:
                continue
        return nodes


def _record_imports_for_file(
    rel: str,
    imp_nodes: Sequence[ast.Import | ast.ImportFrom],
    mod_to_rel: Mapping[str, str],
) -> tuple[set[str], dict[str, tuple[str, str]], dict[str, str], list[str]]:
    imp_files: set[str] = set()
    sym_imps: dict[str, tuple[str, str]] = {}
    mod_imps: dict[str, str] = {}
    star_imps: list[str] = []
    for sub in imp_nodes:
        if isinstance(sub, ast.Import):
            for alias in sub.names:
                full_name = alias.name
                local_name = alias.asname or full_name
                target_rel = mod_to_rel.get(full_name)
                if target_rel is not None and target_rel != rel:
                    imp_files.add(target_rel)
                    mod_imps[local_name] = target_rel
                    if alias.asname is None and "." in full_name:
                        mod_imps[full_name] = target_rel
                else:
                    parts = full_name.split(".")
                    for cut in range(len(parts) - 1, 0, -1):
                        pref = ".".join(parts[:cut])
                        t_rel = mod_to_rel.get(pref)
                        if t_rel is not None and t_rel != rel:
                            imp_files.add(t_rel)
                            if alias.asname is None:
                                mod_imps[pref] = t_rel
                            break
        else:
            base_mod, base_rel = _resolve_import_target(rel, sub.module, sub.level, mod_to_rel)
            for alias in sub.names:
                aname = alias.name
                local_name = alias.asname or aname
                if aname == "*":
                    if base_rel is not None and base_rel != rel:
                        imp_files.add(base_rel)
                        star_imps.append(base_rel)
                    continue
                sub_mod = f"{base_mod}.{aname}" if base_mod else aname
                sub_rel = mod_to_rel.get(sub_mod)
                if sub_rel is not None and sub_rel != rel:
                    imp_files.add(sub_rel)
                    mod_imps[local_name] = sub_rel
                elif base_rel is not None and base_rel != rel:
                    imp_files.add(base_rel)
                    sym_imps[local_name] = (base_rel, aname)
    return imp_files, sym_imps, mod_imps, star_imps


class _DemandASTIndex:
    """Pure-AST per-path class, def, and import-graph index with lazy full-file AST parsing."""

    def __init__(self, sources: Mapping[str, str], *, eager_all: bool = False) -> None:
        self.sources = sources
        self.mod_to_rel = _build_module_index(list(sources.keys()))
        self.parsed_files: set[str] = set()
        self.class_info: dict[tuple[str, str], dict[str, Any]] = {}
        self.classes_by_name_files: dict[str, list[str]] = {}
        self.file_defs: dict[str, set[str]] = {}
        self.file_imports_files: dict[str, set[str]] = {}
        self.file_symbol_imports: dict[str, dict[str, tuple[str, str]]] = {}
        self.file_mod_imports: dict[str, dict[str, str]] = {}
        self.file_star_imports: dict[str, list[str]] = {}
        self.file_symbols: dict[str, list[dict[str, Any]]] = {}

        if eager_all:
            for rel in sources:
                self.ensure_parsed(rel)
        else:
            # Fast single-pass import-AST + class-name scan across all files (~70 ms on 400 files / 9.5 MB)
            for rel, src in sources.items():
                imp_nodes = _extract_import_nodes_fast(src)
                imp_f, sym_i, mod_i, star_i = _record_imports_for_file(rel, imp_nodes, self.mod_to_rel)
                self.file_imports_files[rel] = imp_f
                self.file_symbol_imports[rel] = sym_i
                self.file_mod_imports[rel] = mod_i
                self.file_star_imports[rel] = star_i
                if "class " in src or "class\t" in src:
                    seen_cls: set[str] = set()
                    for m in _CLASS_DECL_RX.finditer(src):
                        cname = m.group(1)
                        if cname not in seen_cls:
                            seen_cls.add(cname)
                            self.classes_by_name_files.setdefault(cname, []).append(rel)

        self.import_fan_in: dict[str, int] = {rel: 0 for rel in sources}
        for other, imps in self.file_imports_files.items():
            for tgt in imps:
                if tgt != other and tgt in self.import_fan_in:
                    self.import_fan_in[tgt] += 1

    def ensure_parsed(self, rel: str) -> None:
        if rel in self.parsed_files or rel not in self.sources:
            return
        self.parsed_files.add(rel)
        src = self.sources[rel]
        try:
            tree = ast.parse(src)
        except SyntaxError:
            self.file_defs.setdefault(rel, set())
            self.file_imports_files.setdefault(rel, set())
            self.file_symbol_imports.setdefault(rel, {})
            self.file_mod_imports.setdefault(rel, {})
            self.file_star_imports.setdefault(rel, [])
            self.file_symbols[rel] = []
            return

        names: set[str] = set()
        syms: list[dict[str, Any]] = []
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                base_refs: list[tuple[str | None, str]] = []
                for b in node.bases:
                    qual, bname = _extract_base_ref(b)
                    if bname:
                        base_refs.append((qual, bname))
                methods: dict[str, tuple[int, int]] = {}
                abstract_methods: list[str] = []
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        sline = item.lineno
                        eline = getattr(item, "end_lineno", sline)
                        methods[item.name] = (sline, eline)
                        syms.append({
                            "event_id": f"{rel}::{node.name}.{item.name}",
                            "path": rel,
                            "kind": "method",
                            "start_line": sline,
                            "end_line": eline,
                        })
                        for dec in item.decorator_list:
                            dname = (
                                dec.id
                                if isinstance(dec, ast.Name)
                                else (dec.attr if isinstance(dec, ast.Attribute) else "")
                            )
                            if "abstract" in dname.lower():
                                abstract_methods.append(item.name)
                key = (rel, node.name)
                self.class_info[key] = {
                    "path": rel,
                    "name": node.name,
                    "base_refs": base_refs,
                    "methods": methods,
                    "abstract_methods": abstract_methods,
                }
                lst = self.classes_by_name_files.setdefault(node.name, [])
                if rel not in lst:
                    lst.append(rel)
                names.add(node.name)
                syms.append({
                    "event_id": f"{rel}::{node.name}",
                    "path": rel,
                    "kind": "class",
                    "start_line": node.lineno,
                    "end_line": getattr(node, "end_lineno", node.lineno),
                })
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "async_func" if isinstance(node, ast.AsyncFunctionDef) else "func"
                if not node.name.startswith("_"):
                    names.add(node.name)
                syms.append({
                    "event_id": f"{rel}::{node.name}",
                    "path": rel,
                    "kind": kind,
                    "start_line": node.lineno,
                    "end_line": getattr(node, "end_lineno", node.lineno),
                })
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and len(tgt.id) >= 4:
                        names.add(tgt.id)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and len(node.target.id) >= 4:
                names.add(node.target.id)

        imp_nodes = _iter_import_nodes_from_tree(tree)
        imp_f, sym_i, mod_i, star_i = _record_imports_for_file(rel, imp_nodes, self.mod_to_rel)
        self.file_defs[rel] = names
        self.file_imports_files[rel] = imp_f
        self.file_symbol_imports[rel] = sym_i
        self.file_mod_imports[rel] = mod_i
        self.file_star_imports[rel] = star_i
        self.file_symbols[rel] = syms

    def resolve_base(self, cur_rel: str, qual: str | None, bname: str) -> tuple[str, str] | None:
        self.ensure_parsed(cur_rel)
        if qual is not None:
            t_rel = self.file_mod_imports.get(cur_rel, {}).get(qual)
            if t_rel is not None:
                self.ensure_parsed(t_rel)
                if (t_rel, bname) in self.class_info:
                    return (t_rel, bname)
            sym_hit = self.file_symbol_imports.get(cur_rel, {}).get(qual)
            if sym_hit is not None:
                s_rel, _ = sym_hit
                self.ensure_parsed(s_rel)
                if (s_rel, bname) in self.class_info:
                    return (s_rel, bname)
            return None

        # (a) Local file class definition first
        if (cur_rel, bname) in self.class_info:
            return (cur_rel, bname)
        # (b) Explicit `from ... import Base [as Alias]` in cur_rel (with 1-hop __init__.py re-export follow)
        sym_hit = self.file_symbol_imports.get(cur_rel, {}).get(bname)
        if sym_hit is not None:
            t_rel, orig = sym_hit
            self.ensure_parsed(t_rel)
            if (t_rel, orig) in self.class_info:
                return (t_rel, orig)
            if Path(t_rel).name == "__init__.py":
                reexp = self.file_symbol_imports.get(t_rel, {}).get(orig)
                if reexp is not None:
                    self.ensure_parsed(reexp[0])
                    if reexp in self.class_info:
                        return reexp
        # (c) Explicit star import in cur_rel
        for s_rel in self.file_star_imports.get(cur_rel, ()):
            self.ensure_parsed(s_rel)
            if (s_rel, bname) in self.class_info:
                return (s_rel, bname)
        # (d) Unique imported-file definition
        imp_hits: list[tuple[str, str]] = []
        for t_rel in self.file_imports_files.get(cur_rel, ()):
            if t_rel in self.classes_by_name_files.get(bname, ()):
                self.ensure_parsed(t_rel)
                if (t_rel, bname) in self.class_info:
                    imp_hits.append((t_rel, bname))
        if len(imp_hits) == 1:
            return imp_hits[0]
        # (e) Unambiguous global fallback (ONLY when exactly one file defines `bname`)
        cand_files = self.classes_by_name_files.get(bname, ())
        if len(cand_files) == 1:
            only_rel = cand_files[0]
            self.ensure_parsed(only_rel)
            if (only_rel, bname) in self.class_info:
                return (only_rel, bname)
        return None

    def bases_of(self, key: tuple[str, str]) -> list[tuple[str, str]]:
        crel = key[0]
        self.ensure_parsed(crel)
        info = self.class_info.get(key)
        if not info:
            return []
        rbases: list[tuple[str, str]] = []
        for qual, bname in info["base_refs"]:
            target = self.resolve_base(crel, qual, bname)
            if target is not None and target != key and target not in rbases:
                rbases.append(target)
        return rbases

    def is_subclassed(self, key: tuple[str, str]) -> bool:
        target_name = key[1]
        for rel, src in self.sources.items():
            if target_name not in src or ("class " not in src and "class\t" not in src):
                continue
            self.ensure_parsed(rel)
            for (crel, cname) in list(self.class_info):
                if crel == rel and key in self.bases_of((crel, cname)):
                    return True
        return False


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
                for s in idx.file_symbols.get(cand_path, ()):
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
                idx.ensure_parsed(only_rel)
                if (only_rel, cls_name) in idx.class_info:
                    leaf_classes.add((only_rel, cls_name))
        else:
            if (ev_path, sym) in idx.class_info:
                leaf_classes.add((ev_path, sym))
            elif len(idx.classes_by_name_files.get(sym, ())) == 1:
                only_rel = idx.classes_by_name_files[sym][0]
                idx.ensure_parsed(only_rel)
                if (only_rel, sym) in idx.class_info:
                    leaf_classes.add((only_rel, sym))

    # 1. Climb inheritance graph upward over `(path, cls_name)` keys
    ancestors: list[dict[str, str]] = []
    seen_anc: set[tuple[str, str]] = set()
    visited_climb: set[tuple[str, str]] = set(leaf_classes)
    queue = list(sorted(leaf_classes))
    while queue:
        cur = queue.pop(0)
        for bkey in idx.bases_of(cur):
            idx.ensure_parsed(bkey[0])
            ancestors.append({"sub": cur[1], "base": bkey[1], "base_path": bkey[0]})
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
        idx.ensure_parsed(irel)
        for tgt in idx.file_imports_files.get(irel, ()):
            imported_by_relevant.add(tgt)
        for local_sym, (tgt, orig_sym) in idx.file_symbol_imports.get(irel, {}).items():
            imported_syms_by_target.setdefault(tgt, set()).add(orig_sym)
            imported_syms_by_target.setdefault(tgt, set()).add(local_sym)

    # Pre-filter candidate shared modules (`<= 320` lines AND either imported by focus/ancestors or `fan_in >= 2`)
    # and parse ONLY top candidates lazily so large repos stay well under <500 ms!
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
        idx.ensure_parsed(rel)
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

    blocks: list[str] = [summary_text] if summary_text else []
    hydrated_ids: list[str] = []
    method_budget = max_chars // 2 if trunk_files else max_chars
    file_budget = max_chars - method_budget if trunk_event_ids else max_chars

    used_m = 0
    if trunk_event_ids:
        for h in hydrate_spans(all_events, sources, trunk_event_ids):
            numbered = "\n".join(f"{h.start_line + i:4d}: {ln}" for i, ln in enumerate(h.source.splitlines()))
            blk = f"### Trunk Seam Span: {h.event_id} (lines {h.start_line}-{h.end_line})\n{numbered}"
            if used_m + len(blk) <= method_budget or used_m == 0:
                clipped = _cap_block(blk, max(1000, method_budget - used_m))
                blocks.append(clipped)
                used_m += len(clipped)
                hydrated_ids.append(h.event_id)

    used_f = 0
    per_file = max(1100, file_budget // max(1, len(trunk_files)))
    for rel in trunk_files:
        src = sources[rel]
        numbered = "\n".join(f"{i+1:4d}: {ln}" for i, ln in enumerate(src.splitlines()))
        blk = f"### Trunk Seam File: {rel}\n{numbered}"
        remaining = file_budget - used_f
        if remaining >= 600:
            clipped = _cap_block(blk, min(per_file, remaining))
            blocks.append(clipped)
            used_f += len(clipped)
            hydrated_ids.append(rel)

    return {
        "ancestors": ancestors,
        "abi_contracts": abi_contracts,
        "exterior_methods": exterior_methods,
        "shared_modules": shared_modules,
        "hydrated_ids": hydrated_ids,
        "summary_text": summary_text,
        "rendered_block": "\n\n".join(blocks),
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
    eager = len(sources) <= 40 and sum(len(s) for s in sources.values()) <= 250_000
    idx = _DemandASTIndex(sources, eager_all=eager)
    return _extract_membrane_indexed(sources, all_events, focus_ids, idx, max_chars=max_chars)


def extract_membrane_from_repo(
    repo_root: str | Path,
    focus_ids: Sequence[str] | None = None,
    *,
    task: str = "",
    max_files: int = 400,
    max_chars: int = 4200,
) -> dict[str, Any]:
    """Scan local Python files under *repo_root* and build a zero-LLM pure-AST Membrane Map.

    Fails closed (`FileNotFoundError`) if *repo_root* does not exist or is not a directory,
    skips symlinks and outside-root escapes, and parses/skeletonizes only focused and ancestor
    seam files so large repos stay fast (`<500 ms` typical).
    """
    raw_root = Path(repo_root).expanduser()
    if not raw_root.exists() or not raw_root.is_dir():
        raise FileNotFoundError(f"Repository root does not exist or is not a directory: {repo_root}")
    root = raw_root.resolve()

    py_rels: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        cur_dir = Path(dirpath)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in _SKIP_DIRS or d.startswith(".") or d.lower() in ("test", "tests"):
                continue
            cand_dir = cur_dir / d
            if cand_dir.is_symlink():
                continue
            try:
                if not cand_dir.resolve().is_relative_to(root):
                    continue
            except OSError:
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            fp = cur_dir / fname
            if fp.is_symlink():
                continue
            try:
                resolved = fp.resolve()
                if not resolved.is_relative_to(root) or not resolved.is_file():
                    continue
            except OSError:
                continue
            rel = fp.relative_to(root).as_posix()
            if _is_test_path(rel) or rel == "setup.py" or fname == "conftest.py":
                continue
            py_rels.append(rel)

    py_rels.sort(key=lambda r: (1 if r.startswith("lab/") else 0, r))
    py_rels = py_rels[:max_files]

    sources: dict[str, str] = {}
    for rel in py_rels:
        fp = root / rel
        try:
            if not fp.is_symlink() and fp.is_file():
                sources[rel] = fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

    idx = _DemandASTIndex(sources, eager_all=False)
    chosen = [str(x).strip() for x in (focus_ids or ()) if str(x).strip()]
    if not chosen and sources:
        q_terms = _query_terms(task)
        if q_terms:
            q_list = sorted(q_terms, key=len, reverse=True)
            q_rx = re.compile("|".join(re.escape(t) for t in q_list), re.IGNORECASE)
            # Fast C substring pre-filter before AST-parsing top candidate files (<50 ms across 400 files!)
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
            idx.ensure_parsed(rel)
            syms = idx.file_symbols.get(rel, ())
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
        if rel in sources:
            idx.ensure_parsed(rel)
        cls_name = sym.split(".", 1)[0] if "." in sym else sym
        if (rel, cls_name) in idx.class_info:
            seed_classes.append((rel, cls_name))
        elif len(idx.classes_by_name_files.get(cls_name, ())) == 1:
            only_rel = idx.classes_by_name_files[cls_name][0]
            idx.ensure_parsed(only_rel)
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
    res["repo_root"] = str(root)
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
        distinct_subs = {a.get("sub") for a in ancs if isinstance(a, Mapping) and a.get("sub")}
        if len(distinct_subs) >= 2 and not any("error_or_grammar_contract" in s for s in surgical_signals):
            wide_signals.append(f"wide:sibling_subclasses={len(distinct_subs)}")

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
