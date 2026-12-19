"""Stateless regex ReDoS, comment noqa, loop-mutation, and ruamel.yaml helpers for ``prism.defects``."""
from __future__ import annotations

import ast
import io
import re
import tokenize

from prism.skeleton import infer_se_band

__all__ = [
    "MAX_REDOS_PATTERN_CHARS",
    "_RE_FUNCS",
    "_RE_FLAG_NAMES",
    "_PATH_PREFIX_HINTS",
    "_UNANCHORED_RE_FUNCS",
    "_NOQA_S506_RE",
    "_is_re_flag_expr",
    "_is_test_band",
    "_has_exiting_tail",
    "_block_mutates_iter_without_exit",
    "_split_top_level_branches",
    "_tokenize_regex_branch",
    "_has_nested_quantifier_redos",
    "_is_tailfree_single_atomic_group",
    "_comment_noqa_s506_lines",
    "_ruamel_yaml_ctor_safety",
    "_file_has_safe_ruamel_yaml",
]

_RE_FUNCS = frozenset({"compile", "search", "match", "fullmatch", "sub", "subn", "split", "findall", "finditer"})
_RE_FLAG_NAMES = frozenset({
    "IGNORECASE", "I", "MULTILINE", "M", "DOTALL", "S",
    "VERBOSE", "X", "ASCII", "A", "LOCALE", "L", "UNICODE", "U",
})
_PATH_PREFIX_HINTS = ("/", "\\", ".", "models", "http", "https", "file:", "v1", "api", "data", "src", "tmp")


def _is_re_flag_expr(node: ast.AST) -> bool:
    if isinstance(node, ast.Attribute) and node.attr in _RE_FLAG_NAMES:
        if isinstance(node.value, ast.Name) and node.value.id in ("re", "regex"):
            return True
    if isinstance(node, ast.Name) and node.id in _RE_FLAG_NAMES:
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _is_re_flag_expr(node.left) or _is_re_flag_expr(node.right)
    return False


def _is_test_band(path: str) -> bool:
    return infer_se_band(path) in ("UNIT", "INTEGRATION", "TEST")


def _has_exiting_tail(stmts: list[ast.stmt]) -> bool:
    return bool(stmts) and isinstance(stmts[-1], (ast.Break, ast.Return, ast.Raise))


def _block_mutates_iter_without_exit(stmts: list[ast.stmt], iter_name: str) -> int | None:
    if _has_exiting_tail(stmts):
        # e.g. `if match: del d[k]; ...; break` — exits loop immediately after mutation
        return None
    for idx, st in enumerate(stmts):
        if isinstance(st, (ast.Break, ast.Return, ast.Raise)):
            return None
        next_exits = idx + 1 < len(stmts) and isinstance(stmts[idx + 1], (ast.Break, ast.Return, ast.Raise))
        if isinstance(st, ast.Delete):
            for tgt in st.targets:
                if (
                    isinstance(tgt, ast.Subscript)
                    and isinstance(tgt.value, ast.Name)
                    and tgt.value.id == iter_name
                    and not next_exits
                ):
                    return st.lineno
        if (
            isinstance(st, ast.Expr)
            and isinstance(st.value, ast.Call)
            and isinstance(st.value.func, ast.Attribute)
            and st.value.func.attr == "pop"
            and isinstance(st.value.func.value, ast.Name)
            and st.value.func.value.id == iter_name
            and not next_exits
        ):
            return st.lineno
        if isinstance(st, ast.If):
            hit = _block_mutates_iter_without_exit(st.body, iter_name)
            if hit is not None:
                return hit
            hit = _block_mutates_iter_without_exit(st.orelse, iter_name)
            if hit is not None:
                return hit
    return None


def _split_top_level_branches(body: str) -> list[str]:
    """Split a regex group body on top-level `|` (respecting escapes, charclasses, nested parens)."""
    branches: list[str] = []
    cur: list[str] = []
    depth = 0
    in_cc = False
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if ch == "\\" and i + 1 < n:
            cur.append(body[i : i + 2])
            i += 2
            continue
        if in_cc:
            cur.append(ch)
            if ch == "]":
                in_cc = False
            i += 1
            continue
        if ch == "[":
            in_cc = True
            cur.append(ch)
            if i + 1 < n and body[i + 1] == "^":
                cur.append("^")
                i += 1
            if i + 1 < n and body[i + 1] == "]":
                cur.append("]")
                i += 1
            i += 1
            continue
        if ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            cur.append(ch)
        elif ch == "|" and depth == 0:
            branches.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    branches.append("".join(cur))
    return branches


def _tokenize_regex_branch(branch: str) -> list[tuple[str, str]]:
    """Return list of `(atom_text, quantifier)` for top-level atoms in one regex branch."""
    atoms: list[tuple[str, str]] = []
    i = 0
    n = len(branch)
    while i < n:
        ch = branch[i]
        if ch == "\\" and i + 1 < n:
            atom = branch[i : i + 2]
            i += 2
        elif ch == "[":
            j = i + 1
            if j < n and branch[j] == "^":
                j += 1
            if j < n and branch[j] == "]":
                j += 1
            while j < n and branch[j] != "]":
                if branch[j] == "\\" and j + 1 < n:
                    j += 2
                else:
                    j += 1
            atom = branch[i : min(n, j + 1)]
            i = min(n, j + 1)
        elif ch == "(":
            depth = 1
            j = i + 1
            in_cc = False
            while j < n and depth > 0:
                if branch[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if in_cc:
                    if branch[j] == "]":
                        in_cc = False
                    j += 1
                    continue
                if branch[j] == "[":
                    in_cc = True
                elif branch[j] == "(":
                    depth += 1
                elif branch[j] == ")":
                    depth -= 1
                j += 1
            atom = branch[i:j]
            i = j
        else:
            atom = ch
            i += 1

        quant = ""
        if i < n and branch[i] in ("+", "*", "?"):
            quant = branch[i]
            i += 1
            if i < n and branch[i] in ("?", "+"):
                quant += branch[i]
                i += 1
        elif i < n and branch[i] == "{":
            m_rep = re.match(r"\{\d*(?:,\d*)?\}[?+]?", branch[i:])
            if m_rep:
                quant = m_rep.group(0)
                i += len(quant)
        atoms.append((atom, quant))
    return atoms


def _is_unbounded_backtracking_quant(q: str) -> bool:
    if not q or q.endswith("+") and len(q) >= 2 and q[0] in ("+", "*", "?"):
        # Possessive (`++`, `*+`, `?+`) does not backtrack
        return False
    if q[0] in ("+", "*"):
        return True
    if q.startswith("{") and "," in q:
        m = re.match(r"\{(\d*),(\d*)\}", q)
        if m:
            lo = int(m.group(1) or 0)
            hi = int(m.group(2)) if m.group(2) else 999
            return not m.group(2) or hi >= 10 or (hi - lo) >= 10
    return False


def _atom_contains_unbounded_quant(atom: str, quant: str) -> bool:
    if _is_unbounded_backtracking_quant(quant):
        return True
    if atom.startswith("(") and not atom.startswith("(?>") and atom.endswith(")"):
        inner = atom[1:-1]
        if inner.startswith("?:"):
            inner = inner[2:]
        for sub_br in _split_top_level_branches(inner):
            if _branch_has_redos_inside_quantified_group(sub_br):
                return True
    return False


def _atom_is_optional(quant: str) -> bool:
    return bool(quant) and quant[0] in ("?", "*")


def _char_class_contains_literal(cc: str, lit_atom: str) -> bool:
    if not (cc.startswith("[") and cc.endswith("]") and not cc.startswith("[^")):
        return False
    body = cc[1:-1]
    if len(lit_atom) == 2 and lit_atom[0] == "\\":
        ch = lit_atom[1]
        if ch in "dDwWsS":
            return lit_atom in body
        return ch in body or lit_atom in body
    if len(lit_atom) == 1 and lit_atom not in ".^$":
        if lit_atom == "-":
            # Inside [...], '-' is a range operator unless leading, trailing, or escaped (`\-`).
            return body.startswith("-") or body.endswith("-") or "\\-" in body
        return lit_atom in body
    return False


def _branch_has_redos_inside_quantified_group(branch: str) -> bool:
    atoms = _tokenize_regex_branch(branch)
    if not atoms:
        return False
    # Strip zero-width lookarounds/anchors when checking mandatory barriers
    eff = [(a, q) for a, q in atoms if not (a in ("^", "$") or a.startswith(("(?=", "(?!", "(?<=", "(?<!")))]
    if not eff:
        return False
    # Rule R1: branch has an unbounded-quantified atom and ZERO mandatory (non-optional) barrier atoms besides it
    # e.g. `a+`, `\s+`, `\w+\s*`, `.+`, `(?:logic|[A-Za-z0-9_:$]+)\s*(?:\[[^\]]*\]\s*)?`
    mandatory = [(a, q) for a, q in eff if not _atom_is_optional(q)]
    if len(mandatory) == 1 and _atom_contains_unbounded_quant(mandatory[0][0], mandatory[0][1]):
        return True
    if not mandatory and any(_atom_contains_unbounded_quant(a, q) for a, q in eff):
        return True
    # Rule R2: two-atom `[...]+ \. ` where trailing literal delimiter is ALSO inside the charclass (e.g. `[\w.]+\.`)
    if len(mandatory) == 2:
        (a0, q0), (a1, q1) = mandatory
        if _is_unbounded_backtracking_quant(q0) and not q1 and _char_class_contains_literal(a0, a1):
            return True
    return False


MAX_REDOS_PATTERN_CHARS: int = 4096


def _has_nested_quantifier_redos(pattern: str) -> bool:
    """Detect genuine exponential backtracking (ReDoS CWE-1333) nested quantifiers while ignoring
    safe disjoint delimited loops (`(?:\\.\\d+)*`, `(?:public\\s+)*`) and possessive/atomic groups."""
    if len(pattern) > MAX_REDOS_PATTERN_CHARS or not any(q in pattern for q in ("+", "*", "{")):
        return False
    # Walk top-level and nested groups; whenever a group has an outer unbounded quantifier, inspect its branches.
    n = len(pattern)
    i = 0
    in_cc = False
    open_positions: list[tuple[int, bool]] = []
    while i < n:
        ch = pattern[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if in_cc:
            if ch == "]":
                in_cc = False
            i += 1
            continue
        if ch == "[":
            in_cc = True
            i += 1
            if i < n and pattern[i] == "^":
                i += 1
            if i < n and pattern[i] == "]":
                i += 1
            continue
        if ch == "(":
            is_atomic = pattern[i : i + 3] == "(?>"
            open_positions.append((i, is_atomic))
            i += 3 if is_atomic else 1
            continue
        if ch == ")" and open_positions:
            start, is_atomic = open_positions.pop()
            # Read outer quantifier right after ')'
            j = i + 1
            outer_q = ""
            if j < n and pattern[j] in ("+", "*", "?"):
                outer_q = pattern[j]
                if j + 1 < n and pattern[j + 1] in ("?", "+"):
                    outer_q += pattern[j + 1]
            elif j < n and pattern[j] == "{":
                m_rep = re.match(r"\{\d*(?:,\d*)?\}[?+]?", pattern[j:])
                if m_rep:
                    outer_q = m_rep.group(0)
            if not is_atomic and _is_unbounded_backtracking_quant(outer_q):
                body = pattern[start + 1 : i]
                if body.startswith("?:"):
                    body = body[2:]
                elif body.startswith("?P<") and ">" in body:
                    body = body[body.index(">") + 1 :]
                for br in _split_top_level_branches(body):
                    if _branch_has_redos_inside_quantified_group(br):
                        return True
            i += 1
            continue
        i += 1
    return False


def _is_tailfree_single_atomic_group(pattern: str) -> bool:
    """Return True iff `pattern` (with optional leading `^` / `\\A`) is purely a single
    top-level quantified group `(...)+` / `(...)*` / `(...){0..1,...}` with NOTHING after
    the outer quantifier AND every branch inside consists of a single simple non-group,
    non-anchor, non-backreference quantified atom (e.g. `r"([._-]{2,})+"`).
    For direct unanchored calls (`re.sub`, `re.search`, `re.match`, `re.findall`,
    `re.finditer`, `re.split` — NOT `re.fullmatch` or `re.compile`), once the inner atom
    matches greedily the outer repeat minimum (<= 1) is immediately satisfied and the
    regex accepts at end-of-pattern in O(N) with zero backtracking."""
    p = pattern
    if p.startswith("\\A"):
        p = p[2:]
    elif p.startswith("^"):
        p = p[1:]
    if not p.startswith("("):
        return False
    if p.startswith("(?") and not (p.startswith("(?:") or p.startswith("(?P<")):
        return False
    n = len(p)
    depth = 0
    in_cc = False
    close_idx = -1
    i = 0
    while i < n:
        ch = p[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if in_cc:
            if ch == "]":
                in_cc = False
            i += 1
            continue
        if ch == "[":
            in_cc = True
            i += 1
            if i < n and p[i] == "^":
                i += 1
            if i < n and p[i] == "]":
                i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                close_idx = i
                break
        i += 1
    if close_idx <= 0:
        return False
    rest = p[close_idx + 1 :]
    if not rest:
        return False
    # Outer quantifier must have minimum repeat <= 1 (`+`, `*`, `{0,...}`, `{1,...}`, `{,...}`)
    # because `{2,}` / `{20,}` can backtrack exponentially on `lo - 1` chars even with no tail.
    m_outer = re.fullmatch(r"(?:[+*]|\{([01]?),(?:\d*)\})[?+]?", rest)
    if not m_outer:
        return False
    body = p[1:close_idx]
    if body.startswith("?:"):
        body = body[2:]
    elif body.startswith("?P<") and ">" in body:
        body = body[body.index(">") + 1 :]
    branches = _split_top_level_branches(body)
    if not branches:
        return False
    for br in branches:
        atoms = _tokenize_regex_branch(br)
        if len(atoms) != 1:
            return False
        atom, quant = atoms[0]
        if not quant:
            return False
        if atom.startswith("(") or atom in ("^", "$"):
            return False
        if atom.startswith("\\") and len(atom) >= 2 and (atom[1].isdigit() or atom[1] in "bBgZzA"):
            return False
    return True


_UNANCHORED_RE_FUNCS = frozenset({"sub", "subn", "search", "match", "findall", "finditer", "split"})


_NOQA_S506_RE = re.compile(r"#\s*noqa\s*:\s*[^#\n]*\bS506\b", re.IGNORECASE)


def _comment_noqa_s506_lines(src: str) -> set[int]:
    """Return 1-based line numbers carrying `# noqa: S506` (exact rule token) inside a Python COMMENT token."""
    out: set[int] = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT and _NOQA_S506_RE.search(tok.string):
                out.add(tok.start[0])
    except (tokenize.TokenError, IndentationError):
        pass
    return out


def _ruamel_yaml_ctor_safety(expr: ast.AST | None, *, has_ruamel_import: bool) -> str | None:
    """Classify `YAML(...)` / `ruamel.yaml.YAML(...)` constructor calls as 'safe', 'unsafe', or None."""
    if not isinstance(expr, ast.Call):
        return None
    fn = expr.func
    is_yaml_ctor = (
        (isinstance(fn, ast.Name) and fn.id == "YAML")
        or (isinstance(fn, ast.Attribute) and fn.attr == "YAML")
    )
    if not is_yaml_ctor:
        return None
    typ_val: str | None = None
    for kw in expr.keywords:
        if kw.arg == "typ" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
            typ_val = kw.value.value
    if typ_val is None and expr.args and isinstance(expr.args[0], ast.Constant) and isinstance(expr.args[0].value, str):
        typ_val = expr.args[0].value
    if typ_val == "unsafe":
        return "unsafe"
    if typ_val in ("safe", "rt"):
        return "safe"
    if typ_val is None and has_ruamel_import:
        return "safe"
    return None


def _file_has_safe_ruamel_yaml(code_no_comments: str) -> bool:
    if re.search(r"YAML\s*\([^)]*typ\s*=\s*['\"]unsafe['\"]", code_no_comments):
        return False
    return bool(
        re.search(r"YAML\s*\([^)]*typ\s*=\s*['\"](?:safe|rt)['\"]", code_no_comments)
        or ("ruamel.yaml" in code_no_comments and re.search(r"\bYAML\s*\(\s*\)", code_no_comments))
    )

