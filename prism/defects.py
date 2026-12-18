"""Stage-1 Python AST Defect Scanner, Security Spectrum Posture, and Defensive Recipes.

Pure Python standard library (zero external dependencies).
Distilled from empirical Prism dual-spectrum analysis across 155 open-source repositories
(105,952 production Python files) and 12 flagship open-source security packages.
"""
from __future__ import annotations

import ast
from collections import Counter
import io
from pathlib import Path
import re
import tokenize
from typing import Any, Mapping, Sequence

from prism.bands import SE_BIN_KEYS, SE_MAJOR_MINOR_PAIRS, SE_TWELVE_BINS
from prism.skeleton import infer_se_band
from prism.skeleton_types import split_source_lines, strip_py_comments as _strip_py_comments

__all__ = [
    "DEFENSIVE_RECIPES",
    "scan_python_defects",
    "assess_security_posture",
]

# ------------------------------------------------------------------ 7 Shareable Defensive Primitives

DEFENSIVE_RECIPES: dict[str, dict[str, str]] = {
    "safe_eval_and_parsers": {
        "title": "Forbid-by-Default Safe Parsing (No Raw eval/exec/yaml.load)",
        "reference_repos": "tiran/defusedxml, mitmproxy/mitmproxy, PyCQA/bandit",
        "rule": "Use ast.literal_eval (with input length cap), yaml.safe_load / ruamel.yaml.YAML(typ='safe', pure=True), or defusedxml instead of raw eval/exec/yaml.load.",
    },
    "safe_archive_and_paths": {
        "title": "Two-Tier Safe Archive Extraction & Path Confinement",
        "reference_repos": "PyCQA/bandit (B202), davidjurgens/potato",
        "rule": "Use tar.extractall(dest, filter='data') on Python >=3.10.12 with an explicit member/symlink/hardlink/device fallback on older Pythons; verify containment with target.resolve().is_relative_to(dest.resolve()) rather than str.startswith().",
    },
    "safe_subprocess_and_isolation": {
        "title": "Argv-Only Subprocess Execution & OS-Level Isolation",
        "reference_repos": "freedomofpress/dangerzone, GitGuardian/ggshield",
        "rule": "Pass list[str] with shell=False and bind untrusted values behind flags or '--'; isolate untrusted code/documents with OS/container boundaries (--cap-drop=ALL, no-new-privileges, --network=none, seccomp), never Python exec() deny-lists.",
    },
    "allowlist_and_constant_time": {
        "title": "Allow-List-First Policy & Constant-Time Crypto Primitives",
        "reference_repos": "jpadilla/pyjwt, pyca/cryptography, authlib/authlib",
        "rule": "Require explicit allow-lists (algorithms=[...], ALLOWED_MODES) rather than deny-lists; compare secrets/MACs with hmac.compare_digest and generate tokens with secrets.",
    },
    "composable_secret_pii_pipeline": {
        "title": "Composable Secret & PII Scanning Protocol",
        "reference_repos": "Yelp/detect-secrets, protectai/llm-guard",
        "rule": "Adopt a uniform scan(text) -> (sanitized, is_valid, risk_score) interface backed by high-recall detectors, low-FP heuristic filters, and hash-committed baselines.",
    },
    "atomic_persistence_and_fds": {
        "title": "Single-Owner FD & Atomic Persistence Boundary",
        "reference_repos": "pyca/cryptography, GitGuardian/ggshield",
        "rule": "Write via tempfile.mkstemp(dir=dst.parent) -> with os.fdopen(fd, 'wb'): flush + os.fsync -> os.replace(tmp, dst) with cleanup on failure; never double-close raw file descriptors.",
    },
    "isolated_hook_and_boundary_tests": {
        "title": "Self-Verifying Isolated Probes & >=30% Unit Boundary Shell",
        "reference_repos": "GitGuardian/ggshield (probe.py), NVIDIA/garak",
        "rule": "Verify hooks/CLI contracts in an ephemeral TemporaryDirectory with process-group timeout kills and maintain >=30% unit test mass asserting fail-closed behavior on adversarial inputs.",
    },
}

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


def _has_nested_quantifier_redos(pattern: str) -> bool:
    """Detect genuine exponential backtracking (ReDoS CWE-1333) nested quantifiers while ignoring
    safe disjoint delimited loops (`(?:\\.\\d+)*`, `(?:public\\s+)*`) and possessive/atomic groups."""
    if len(pattern) > 500 or not any(q in pattern for q in ("+", "*", "{")):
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


def _scan_one_python_file(
    path: str,
    src: str,
    *,
    guard_ledger: Any = None,
) -> list[dict[str, Any]]:
    try:
        tree = ast.parse(src, filename=path)
    except SyntaxError:
        return []

    def _guard_trusted(rule_id: str) -> bool:
        return True if guard_ledger is None else bool(guard_ledger.is_trusted(rule_id))

    lines = split_source_lines(src)
    code_no_comments = _strip_py_comments(src)
    code_lines = split_source_lines(code_no_comments)
    findings: list[dict[str, Any]] = []
    noqa_s506_lines = _comment_noqa_s506_lines(src)

    def line_text(lineno: int) -> str:
        return lines[lineno - 1].strip() if 1 <= lineno <= len(lines) else ""

    def add(scar_type: str, severity: str, lineno: int, detail: str, recipe_id: str) -> None:
        findings.append(
            {
                "scar_type": scar_type,
                "severity": severity,
                "file": path,
                "line": lineno,
                "detail": detail,
                "recipe_id": recipe_id,
                "snippet": line_text(lineno)[:140],
            }
        )

    # Track except handler spans, except-only error helpers, same-file yaml.SafeLoader subclasses,
    # safe YAML loader helper functions, and tarfile.open() bindings
    except_lines: set[int] = set()
    except_helper_lines: set[int] = set()
    base_safe_yaml_loaders: frozenset[str] = frozenset({"SafeLoader", "CSafeLoader", "BaseLoader", "CBaseLoader"})
    safe_yaml_loaders: set[str] = set(base_safe_yaml_loaders)
    safe_yaml_loader_funcs: set[str] = set()
    monkeypatched_yaml_attrs: set[tuple[str | None, str]] = set()
    yaml_module_aliases: set[str] = {"yaml"}
    yaml_direct_load_funcs: dict[str, str] = {}
    safe_ruamel_vars: set[str] = set()
    unsafe_ruamel_vars: set[str] = set()
    has_ruamel_import = False
    local_class_names: set[str] = set()
    tarfile_vars: set[str] = set()
    class_bases: list[tuple[str, list[tuple[str, str | None, str]]]] = []
    func_defs: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    module_assign_nodes: list[ast.Assign | ast.AnnAssign] = []
    module_unsafe_names: set[str] = set()
    module_func_def_names: set[str] = set()

    def _attr_root_name(expr: ast.AST) -> str | None:
        cur = expr
        while isinstance(cur, ast.Attribute):
            cur = cur.value
        return cur.id if isinstance(cur, ast.Name) else None

    def _is_attr_monkeypatched(recv: str | None, attr: str) -> bool:
        return (recv, attr) in monkeypatched_yaml_attrs or (None, attr) in monkeypatched_yaml_attrs

    def _is_yaml_receiver(expr: ast.AST, yaml_aliases: set[str] | None = None) -> bool:
        aliases = yaml_module_aliases if yaml_aliases is None else yaml_aliases
        root = _attr_root_name(expr)
        if root is None or root in local_class_names:
            return False
        if root in aliases:
            return True
        if isinstance(expr, ast.Attribute) and expr.attr in ("yaml", "cyaml"):
            return True
        return False

    def _is_safe_loader_value(
        v: ast.AST,
        safe_names: set[str],
        *,
        allow_ext_suffix: bool = False,
        yaml_aliases: set[str] | None = None,
    ) -> bool:
        if isinstance(v, ast.Attribute):
            recv = v.value.id if isinstance(v.value, ast.Name) else None
            root = _attr_root_name(v.value)
            if _is_attr_monkeypatched(recv, v.attr) or (root is not None and _is_attr_monkeypatched(root, v.attr)):
                return False
            if root is not None and root in local_class_names:
                return False
            # Attribute access (e.g. `yaml.SafeLoader`, `y.SafeLoader`, `yaml.cyaml.CSafeLoader`) must match
            # real PyYAML safe loader names from a yaml-module receiver (never `Box.SafeLoader` or `yaml.Loader`).
            if v.attr in base_safe_yaml_loaders:
                return _is_yaml_receiver(v.value, yaml_aliases)
            return allow_ext_suffix and v.attr.endswith(("SafeLoader", "BaseLoader"))
        if isinstance(v, ast.Name):
            if v.id in safe_names:
                return True
            return (
                allow_ext_suffix
                and v.id not in module_unsafe_names
                and v.id.endswith(("SafeLoader", "BaseLoader"))
            )
        if isinstance(v, ast.IfExp):
            return _is_safe_loader_value(
                v.body, safe_names, allow_ext_suffix=allow_ext_suffix, yaml_aliases=yaml_aliases
            ) and _is_safe_loader_value(
                v.orelse, safe_names, allow_ext_suffix=allow_ext_suffix, yaml_aliases=yaml_aliases
            )
        if (
            isinstance(v, ast.Call)
            and isinstance(v.func, ast.Name)
            and v.func.id == "getattr"
            and not v.keywords
            and len(v.args) in (2, 3)
            and isinstance(v.args[1], ast.Constant)
            and isinstance(v.args[1].value, str)
            and _is_yaml_receiver(v.args[0], yaml_aliases)
            and not _is_attr_monkeypatched(_attr_root_name(v.args[0]), v.args[1].value)
            and v.args[1].value in base_safe_yaml_loaders
        ):
            if len(v.args) == 2:
                return True
            default = v.args[2]
            # None default is safe on PyYAML >=6 (raises TypeError) and matches existing getattr(..., None) idiom
            return (isinstance(default, ast.Constant) and default.value is None) or _is_safe_loader_value(
                default, safe_names, allow_ext_suffix=allow_ext_suffix, yaml_aliases=yaml_aliases
            )
        return False

    def _always_returns_or_raises(stmts: list[ast.stmt]) -> bool:
        for st in stmts:
            if isinstance(st, (ast.Return, ast.Raise)):
                return True
            if isinstance(st, ast.If):
                if st.body and st.orelse and _always_returns_or_raises(st.body) and _always_returns_or_raises(st.orelse):
                    return True
            if isinstance(st, (ast.With, ast.AsyncWith)):
                if _always_returns_or_raises(st.body):
                    return True
            if isinstance(st, ast.Try):
                if st.finalbody and _always_returns_or_raises(st.finalbody):
                    return True
                if (
                    st.body
                    and _always_returns_or_raises(st.body)
                    and st.handlers
                    and all(_always_returns_or_raises(h.body) for h in st.handlers)
                    and (not st.orelse or _always_returns_or_raises(st.orelse))
                ):
                    return True
        return False

    def _has_control_escape(stmts: list[ast.stmt]) -> bool:
        for sub in _iter_func_body_nodes(stmts):
            if isinstance(sub, (ast.Return, ast.Break, ast.Continue)):
                return True
        return False

    def _has_return_escape(stmts: list[ast.stmt]) -> bool:
        for sub in _iter_func_body_nodes(stmts):
            if isinstance(sub, ast.Return):
                return True
        return False

    def _contains_yield_in_frame(fdef: ast.FunctionDef) -> bool:
        """Detect `yield`/`yield from` evaluated in `fdef`'s own frame, including nested def/class/lambda
        defaults, annotations, decorators, and class bases (which Python evaluates in the enclosing frame)."""
        stack: list[ast.AST] = list(fdef.body)
        while stack:
            cur = stack.pop()
            if isinstance(cur, (ast.Yield, ast.YieldFrom)):
                return True
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
                stack.extend(cur.decorator_list)
                stack.extend(cur.args.defaults)
                stack.extend(d for d in cur.args.kw_defaults if d is not None)
                if cur.returns is not None:
                    stack.append(cur.returns)
                for a in cur.args.posonlyargs + cur.args.args + cur.args.kwonlyargs:
                    if a.annotation is not None:
                        stack.append(a.annotation)
                if cur.args.vararg and cur.args.vararg.annotation is not None:
                    stack.append(cur.args.vararg.annotation)
                if cur.args.kwarg and cur.args.kwarg.annotation is not None:
                    stack.append(cur.args.kwarg.annotation)
                continue
            if isinstance(cur, ast.ClassDef):
                stack.extend(cur.decorator_list)
                stack.extend(cur.bases)
                stack.extend(kw.value for kw in cur.keywords)
                continue
            if isinstance(cur, ast.Lambda):
                stack.extend(cur.args.defaults)
                stack.extend(d for d in cur.args.kw_defaults if d is not None)
                continue
            stack.extend(ast.iter_child_nodes(cur))
        return False

    def _always_raises(stmts: list[ast.stmt]) -> bool:
        # Fail closed if any `return` appears anywhere in the statement block (inside `if`, `try`, `for`, `while`, `with`).
        if _has_return_escape(stmts):
            return False
        for st in stmts:
            if isinstance(st, (ast.Return, ast.Break, ast.Continue)):
                return False
            if isinstance(st, ast.Raise) and st.exc is not None:
                return True
            if isinstance(st, ast.If):
                if st.body and st.orelse and _always_raises(st.body) and _always_raises(st.orelse):
                    return True
            if isinstance(st, ast.Try):
                if st.finalbody and _always_raises(st.finalbody):
                    return True
                if (
                    st.body
                    and _always_raises(st.body)
                    and all(_always_raises(h.body) for h in st.handlers)
                    and (not st.orelse or _always_raises(st.orelse))
                    and not _has_control_escape(st.finalbody)
                ):
                    return True
        return False

    def _is_non_pyyaml_import_from(node: ast.ImportFrom) -> bool:
        if node.level > 0:
            return True
        mod = node.module or ""
        return bool(mod) and mod not in ("yaml", "ruamel") and not mod.startswith(("yaml.", "ruamel."))

    def _iter_func_body_nodes(stmts: list[ast.stmt], *, yield_nested_defs: bool = False):
        stack: list[ast.AST] = list(stmts)
        while stack:
            cur = stack.pop()
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                if yield_nested_defs and isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    yield cur
                continue
            yield cur
            stack.extend(ast.iter_child_nodes(cur))

    def _analyze_func_local_loaders(
        fdef: ast.FunctionDef | ast.AsyncFunctionDef,
        enclosing_safe: set[str],
        enclosing_unsafe: set[str],
        yaml_aliases: set[str] | None = None,
    ) -> tuple[set[str], set[str], list[ast.Return]]:
        """Partition local bindings in `fdef` into (provably_safe_locals, unsafe_or_tainted_locals, returns)."""
        unsafe_locals: set[str] = set(enclosing_unsafe) | {
            a.arg for a in fdef.args.posonlyargs + fdef.args.args + fdef.args.kwonlyargs
        }
        if fdef.args.vararg is not None:
            unsafe_locals.add(fdef.args.vararg.arg)
        if fdef.args.kwarg is not None:
            unsafe_locals.add(fdef.args.kwarg.arg)
        local_imported_safe: set[str] = set()
        simple_assigns: list[tuple[list[str], ast.AST]] = []
        returns: list[ast.Return] = []
        for sub in _iter_func_body_nodes(fdef.body, yield_nested_defs=True):
            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                unsafe_locals.add(sub.name)
            elif isinstance(sub, ast.ClassDef):
                if (
                    sub.bases
                    and not sub.decorator_list
                    and all(_is_safe_loader_value(b, enclosing_safe - unsafe_locals, yaml_aliases=yaml_aliases) for b in sub.bases)
                ):
                    local_imported_safe.add(sub.name)
                else:
                    unsafe_locals.add(sub.name)
            elif isinstance(sub, ast.Return):
                returns.append(sub)
            elif isinstance(sub, ast.Assign):
                if all(isinstance(t, ast.Name) for t in sub.targets):
                    simple_assigns.append(([t.id for t in sub.targets if isinstance(t, ast.Name)], sub.value))
                else:
                    for t in sub.targets:
                        for inner in ast.walk(t):
                            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                                unsafe_locals.add(inner.id)
            elif isinstance(sub, ast.AnnAssign):
                if isinstance(sub.target, ast.Name) and sub.value is not None:
                    simple_assigns.append(([sub.target.id], sub.value))
                else:
                    for inner in ast.walk(sub.target):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                            unsafe_locals.add(inner.id)
            elif isinstance(sub, (ast.AugAssign, ast.NamedExpr)):
                for inner in ast.walk(sub.target):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                        unsafe_locals.add(inner.id)
            elif isinstance(sub, (ast.For, ast.AsyncFor)):
                for inner in ast.walk(sub.target):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                        unsafe_locals.add(inner.id)
            elif isinstance(sub, (ast.With, ast.AsyncWith)):
                for item in sub.items:
                    if item.optional_vars is not None:
                        for inner in ast.walk(item.optional_vars):
                            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                                unsafe_locals.add(inner.id)
            elif isinstance(sub, ast.ExceptHandler) and sub.name:
                unsafe_locals.add(sub.name)
            elif isinstance(sub, (ast.Global, ast.Nonlocal)):
                unsafe_locals.update(sub.names)
            elif isinstance(sub, ast.ImportFrom):
                for alias in sub.names:
                    bound = alias.asname or alias.name
                    if (
                        (sub.module == "yaml" and alias.name in base_safe_yaml_loaders)
                        or (sub.module != "yaml" and alias.name.endswith(("SafeLoader", "BaseLoader")))
                    ):
                        local_imported_safe.add(bound)
                    else:
                        unsafe_locals.add(bound)
            elif isinstance(sub, ast.Import):
                for alias in sub.names:
                    unsafe_locals.add(alias.asname or alias.name.split(".", 1)[0])
            elif isinstance(sub, ast.comprehension):
                for inner in ast.walk(sub.target):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                        unsafe_locals.add(inner.id)
            elif hasattr(ast, "MatchAs") and isinstance(sub, ast.MatchAs) and sub.name:
                unsafe_locals.add(sub.name)
            elif hasattr(ast, "MatchStar") and isinstance(sub, ast.MatchStar) and sub.name:
                unsafe_locals.add(sub.name)
            elif hasattr(ast, "MatchMapping") and isinstance(sub, ast.MatchMapping) and sub.rest:
                unsafe_locals.add(sub.rest)
        local_safe: set[str] = local_imported_safe - unsafe_locals
        tainted: set[str] = set(unsafe_locals)
        for _ in range(max(8, len(simple_assigns) + 2)):
            known = (enclosing_safe - tainted) | local_safe
            next_safe: set[str] = set(local_imported_safe)
            next_tainted: set[str] = set(unsafe_locals)
            for names, val in simple_assigns:
                if _is_safe_loader_value(val, known, yaml_aliases=yaml_aliases):
                    next_safe.update(names)
                else:
                    next_tainted.update(names)
            next_safe -= next_tainted
            if next_safe == local_safe and next_tainted == tainted:
                break
            local_safe = next_safe
            tainted = next_tainted
        return local_safe, tainted, returns

    def _func_returns_only_safe_yaml_loader(fdef: ast.FunctionDef) -> bool:
        if fdef.decorator_list or not _always_returns_or_raises(fdef.body):
            return False
        local_safe, tainted, returns = _analyze_func_local_loaders(fdef, safe_yaml_loaders, set())
        if not returns:
            return False
        effective_safe = (safe_yaml_loaders - tainted) | local_safe
        return all(r.value is not None and _is_safe_loader_value(r.value, effective_safe) for r in returns)

    def _is_tarfile_open_call(expr: ast.AST | None) -> bool:
        if not isinstance(expr, ast.Call):
            return False
        f = expr.func
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            return f.value.id == "tarfile" and f.attr in ("open", "TarFile")
        if isinstance(f, ast.Name):
            return f.id == "TarFile"
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "ruamel.yaml" or alias.name.startswith("ruamel.yaml."):
                    has_ruamel_import = True
        elif isinstance(node, ast.ImportFrom):
            if node.module and (node.module == "ruamel.yaml" or node.module.startswith("ruamel.yaml.")):
                has_ruamel_import = True

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            for sub in ast.walk(node):
                ln = getattr(sub, "lineno", None)
                if ln is not None:
                    except_lines.add(ln)
            if node.name:
                module_unsafe_names.add(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            func_defs.append(node)
        elif isinstance(node, ast.ClassDef):
            local_class_names.add(node.name)
            base_specs: list[tuple[str, str | None, str]] = []
            for b in node.bases:
                if isinstance(b, ast.Name):
                    base_specs.append(("name", None, b.id))
                elif isinstance(b, ast.Attribute):
                    base_specs.append(("attr", _attr_root_name(b.value), b.attr))
            if base_specs:
                class_bases.append((node.name, base_specs))
            else:
                module_unsafe_names.add(node.name)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if isinstance(item.optional_vars, ast.Name) and _is_tarfile_open_call(item.context_expr):
                    tarfile_vars.add(item.optional_vars.id)
                elif item.optional_vars is not None:
                    for inner in ast.walk(item.optional_vars):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                            module_unsafe_names.add(inner.id)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            for inner in ast.walk(node.target):
                if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                    module_unsafe_names.add(inner.id)
        elif isinstance(node, (ast.AugAssign, ast.NamedExpr)):
            for inner in ast.walk(node.target):
                if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                    module_unsafe_names.add(inner.id)
        elif hasattr(ast, "MatchAs") and isinstance(node, ast.MatchAs) and node.name:
            module_unsafe_names.add(node.name)
        elif hasattr(ast, "MatchStar") and isinstance(node, ast.MatchStar) and node.name:
            module_unsafe_names.add(node.name)
        elif hasattr(ast, "MatchMapping") and isinstance(node, ast.MatchMapping) and node.rest:
            module_unsafe_names.add(node.rest)
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Attribute):
                    recv = tgt.value.id if isinstance(tgt.value, ast.Name) else None
                    monkeypatched_yaml_attrs.add((recv, tgt.attr))
            ruamel_state = _ruamel_yaml_ctor_safety(node.value, has_ruamel_import=has_ruamel_import)
            if ruamel_state is not None:
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        if ruamel_state == "safe":
                            safe_ruamel_vars.add(tgt.id)
                        else:
                            unsafe_ruamel_vars.add(tgt.id)
            if _is_tarfile_open_call(node.value):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        tarfile_vars.add(tgt.id)
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Attribute):
                recv = node.target.value.id if isinstance(node.target.value, ast.Name) else None
                monkeypatched_yaml_attrs.add((recv, node.target.attr))
            ruamel_state = _ruamel_yaml_ctor_safety(node.value, has_ruamel_import=has_ruamel_import)
            if ruamel_state is not None and isinstance(node.target, ast.Name):
                if ruamel_state == "safe":
                    safe_ruamel_vars.add(node.target.id)
                else:
                    unsafe_ruamel_vars.add(node.target.id)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "setattr"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and isinstance(node.args[1].value, str)
        ):
            recv = node.args[0].id if isinstance(node.args[0], ast.Name) else None
            monkeypatched_yaml_attrs.add((recv, node.args[1].value))
    safe_ruamel_vars -= unsafe_ruamel_vars

    # Collect module-scope (including module-level if/try/try*/with/for/while/match, excluding function/class bodies)
    _try_types: tuple[type, ...] = (ast.Try, ast.TryStar) if hasattr(ast, "TryStar") else (ast.Try,)

    def _collect_module_scope_stmts(stmts: list[ast.stmt]):
        for st in stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            yield st
            if isinstance(st, ast.If):
                yield from _collect_module_scope_stmts(st.body)
                yield from _collect_module_scope_stmts(st.orelse)
            elif isinstance(st, _try_types):
                yield from _collect_module_scope_stmts(st.body)
                for h in st.handlers:
                    yield from _collect_module_scope_stmts(h.body)
                yield from _collect_module_scope_stmts(st.orelse)
                yield from _collect_module_scope_stmts(st.finalbody)
            elif isinstance(st, (ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)):
                yield from _collect_module_scope_stmts(st.body)
                orelse = getattr(st, "orelse", None)
                if orelse:
                    yield from _collect_module_scope_stmts(orelse)
            elif hasattr(st, "cases"):
                for mc in getattr(st, "cases", []):
                    yield from _collect_module_scope_stmts(mc.body)

    explicit_pyyaml_aliases: set[str] = set()
    for mst in _collect_module_scope_stmts(tree.body):
        if isinstance(mst, (ast.Assign, ast.AnnAssign)):
            module_assign_nodes.append(mst)
        elif isinstance(mst, ast.ImportFrom):
            if mst.level == 0 and mst.module == "yaml":
                for alias in mst.names:
                    if alias.name == "*":
                        yaml_direct_load_funcs["load"] = "load"
                        yaml_direct_load_funcs["unsafe_load"] = "unsafe_load"
                        continue
                    bound = alias.asname or alias.name
                    if alias.name in base_safe_yaml_loaders:
                        safe_yaml_loaders.add(bound)
                    else:
                        module_unsafe_names.add(bound)
                    if alias.name in ("load", "unsafe_load"):
                        yaml_direct_load_funcs[bound] = alias.name
            elif mst.level == 0 and mst.module == "ruamel.yaml":
                for alias in mst.names:
                    if alias.name == "*":
                        yaml_direct_load_funcs["load"] = "load"
                        yaml_direct_load_funcs["unsafe_load"] = "unsafe_load"
                        continue
                    bound = alias.asname or alias.name
                    module_unsafe_names.add(bound)
                    if alias.name in ("load", "unsafe_load"):
                        yaml_direct_load_funcs[bound] = alias.name
            elif mst.level == 0 and mst.module == "ruamel":
                for alias in mst.names:
                    bound = alias.asname or alias.name
                    module_unsafe_names.add(bound)
                    if alias.name == "yaml":
                        explicit_pyyaml_aliases.add(bound)
            else:
                for alias in mst.names:
                    bound = alias.asname or alias.name
                    if alias.name.endswith(("SafeLoader", "BaseLoader")):
                        safe_yaml_loaders.add(bound)
                    else:
                        module_unsafe_names.add(bound)
        elif isinstance(mst, ast.Import):
            for alias in mst.names:
                bound = alias.asname or alias.name.split(".", 1)[0]
                module_unsafe_names.add(bound)
                if alias.name == "yaml" or (alias.name == "ruamel.yaml" and alias.asname):
                    explicit_pyyaml_aliases.add(bound)

    # Also treat `global X` + PyYAML/ruamel import inside functions as explicit module-level aliases/direct loads
    for fd in func_defs:
        fd_globals: set[str] = set()
        fd_pyyaml: set[str] = set()
        fd_direct: dict[str, str] = {}
        for sub in _iter_func_body_nodes(fd.body):
            if isinstance(sub, ast.Global):
                fd_globals.update(sub.names)
            elif isinstance(sub, ast.Import):
                for alias in sub.names:
                    if alias.name == "yaml" or (alias.name == "ruamel.yaml" and alias.asname):
                        fd_pyyaml.add(alias.asname or alias.name.split(".", 1)[0])
            elif isinstance(sub, ast.ImportFrom):
                if sub.level == 0 and sub.module == "ruamel":
                    for alias in sub.names:
                        if alias.name == "yaml":
                            fd_pyyaml.add(alias.asname or alias.name)
                elif sub.level == 0 and sub.module in ("yaml", "ruamel.yaml"):
                    for alias in sub.names:
                        if alias.name in ("load", "unsafe_load"):
                            fd_direct[alias.asname or alias.name] = alias.name
        explicit_pyyaml_aliases.update(fd_globals & fd_pyyaml)
        for bound, kind in fd_direct.items():
            if bound in fd_globals:
                yaml_direct_load_funcs[bound] = kind

    # Unconditional top-level non-PyYAML import shadowing `"yaml"` (e.g. `from meltano.core.yaml import yaml`)
    # suppresses default `"yaml"` alias ONLY when no PyYAML/ruamel `yaml` import exists at module scope
    # AND the shadowed name is never rebound/assigned/mutated at module scope or via `global`.
    module_rebound_yaml_names: set[str] = set()
    for mst in _collect_module_scope_stmts(tree.body):
        if isinstance(mst, ast.Assign):
            for t in mst.targets:
                for inner in ast.walk(t):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                        module_rebound_yaml_names.add(inner.id)
        elif isinstance(mst, (ast.AnnAssign, ast.AugAssign)):
            for inner in ast.walk(mst.target):
                if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                    module_rebound_yaml_names.add(inner.id)
        elif isinstance(mst, (ast.For, ast.AsyncFor)):
            for inner in ast.walk(mst.target):
                if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                    module_rebound_yaml_names.add(inner.id)
        elif isinstance(mst, (ast.With, ast.AsyncWith)):
            for item in mst.items:
                if item.optional_vars is not None:
                    for inner in ast.walk(item.optional_vars):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                            module_rebound_yaml_names.add(inner.id)
        elif isinstance(mst, _try_types):
            for h in mst.handlers:
                if h.name:
                    module_rebound_yaml_names.add(h.name)
    for st in tree.body:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            module_rebound_yaml_names.add(st.name)
    for fd in func_defs:
        for sub in _iter_func_body_nodes(fd.body):
            if isinstance(sub, ast.Global):
                module_rebound_yaml_names.update(sub.names)
            elif isinstance(sub, ast.NamedExpr) and isinstance(sub.target, ast.Name):
                # Walrus at module scope is caught below; keep module-scope NamedExpr separate
                pass
    for mst in _collect_module_scope_stmts(tree.body):
        for inner in ast.walk(mst):
            if isinstance(inner, ast.NamedExpr) and isinstance(inner.target, ast.Name):
                module_rebound_yaml_names.add(inner.target.id)
            elif hasattr(ast, "MatchAs") and isinstance(inner, ast.MatchAs) and inner.name:
                module_rebound_yaml_names.add(inner.name)
            elif hasattr(ast, "MatchStar") and isinstance(inner, ast.MatchStar) and inner.name:
                module_rebound_yaml_names.add(inner.name)
            elif hasattr(ast, "MatchMapping") and isinstance(inner, ast.MatchMapping) and inner.rest:
                module_rebound_yaml_names.add(inner.rest)

    has_any_pyyaml_or_ruamel_import = has_ruamel_import or bool(explicit_pyyaml_aliases)
    has_any_module_wildcard_import = False
    for node_imp in ast.walk(tree):
        if isinstance(node_imp, ast.Import):
            for alias in node_imp.names:
                if alias.name == "yaml" or alias.name.startswith(("yaml.", "ruamel.")):
                    has_any_pyyaml_or_ruamel_import = True
        elif isinstance(node_imp, ast.ImportFrom):
            if any(alias.name == "*" for alias in node_imp.names):
                has_any_module_wildcard_import = True
            if node_imp.level == 0 and (
                node_imp.module in ("yaml", "ruamel", "ruamel.yaml")
                or (node_imp.module or "").startswith(("yaml.", "ruamel."))
            ):
                has_any_pyyaml_or_ruamel_import = True

    module_uncond_non_pyyaml: set[str] = set()
    if not has_any_module_wildcard_import:
        for st in tree.body:
            if isinstance(st, ast.ImportFrom) and _is_non_pyyaml_import_from(st):
                for alias in st.names:
                    bound = alias.asname or alias.name
                    if bound not in module_rebound_yaml_names:
                        module_uncond_non_pyyaml.add(bound)
            elif isinstance(st, ast.Import):
                for alias in st.names:
                    if alias.name != "yaml" and not alias.name.startswith(("yaml.", "ruamel.")):
                        bound = alias.asname or alias.name.split(".", 1)[0]
                        if bound not in module_rebound_yaml_names:
                            module_uncond_non_pyyaml.add(bound)

    # Unconditional sole top-level non-PyYAML constructor binding (e.g. `from ... import YAMLHandler; yaml = YAMLHandler()`)
    # suppresses default `"yaml"` alias ONLY when no PyYAML/ruamel import or wildcard import exists anywhere in the module,
    # `"yaml"` is never otherwise assigned/rebound/deleted/global/monkeypatched, and the constructor came unconditionally
    # from a non-PyYAML import.
    yaml_top_ctor_safe = False
    if (
        not has_any_pyyaml_or_ruamel_import
        and not has_any_module_wildcard_import
        and ("yaml", "load") not in monkeypatched_yaml_attrs
        and (None, "load") not in monkeypatched_yaml_attrs
    ):
        top_yaml_ctor_nodes: list[ast.stmt] = []
        for st in tree.body:
            if (
                isinstance(st, ast.Assign)
                and len(st.targets) == 1
                and isinstance(st.targets[0], ast.Name)
                and st.targets[0].id == "yaml"
                and isinstance(st.value, ast.Call)
                and isinstance(st.value.func, ast.Name)
                and st.value.func.id in module_uncond_non_pyyaml
            ):
                top_yaml_ctor_nodes.append(st)
            elif (
                isinstance(st, ast.AnnAssign)
                and isinstance(st.target, ast.Name)
                and st.target.id == "yaml"
                and isinstance(st.value, ast.Call)
                and isinstance(st.value.func, ast.Name)
                and st.value.func.id in module_uncond_non_pyyaml
            ):
                top_yaml_ctor_nodes.append(st)
        if len(top_yaml_ctor_nodes) == 1:
            sole_ctor_node = top_yaml_ctor_nodes[0]
            other_yaml_bindings = False
            for mst in _collect_module_scope_stmts(tree.body):
                if mst is sole_ctor_node:
                    continue
                for inner in ast.walk(mst):
                    if isinstance(inner, ast.Name) and inner.id == "yaml" and isinstance(inner.ctx, (ast.Store, ast.Del)):
                        other_yaml_bindings = True
                        break
                    if isinstance(inner, ast.Import):
                        if any((a.asname or a.name.split(".", 1)[0]) == "yaml" for a in inner.names):
                            other_yaml_bindings = True
                            break
                    elif isinstance(inner, ast.ImportFrom):
                        if any((a.asname or a.name) == "yaml" for a in inner.names):
                            other_yaml_bindings = True
                            break
                    elif isinstance(inner, ast.ExceptHandler) and inner.name == "yaml":
                        other_yaml_bindings = True
                        break
                    elif hasattr(ast, "MatchAs") and isinstance(inner, ast.MatchAs) and inner.name == "yaml":
                        other_yaml_bindings = True
                        break
                    elif hasattr(ast, "MatchStar") and isinstance(inner, ast.MatchStar) and inner.name == "yaml":
                        other_yaml_bindings = True
                        break
                    elif hasattr(ast, "MatchMapping") and isinstance(inner, ast.MatchMapping) and inner.rest == "yaml":
                        other_yaml_bindings = True
                        break
                if other_yaml_bindings:
                    break
            if not other_yaml_bindings:
                for st in tree.body:
                    if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and st.name == "yaml":
                        other_yaml_bindings = True
                        break
            if not other_yaml_bindings:
                for fd in func_defs:
                    fd_params = {
                        a.arg
                        for a in (
                            fd.args.posonlyargs
                            + fd.args.args
                            + fd.args.kwonlyargs
                            + ([fd.args.vararg] if fd.args.vararg else [])
                            + ([fd.args.kwarg] if fd.args.kwarg else [])
                        )
                    }
                    if "yaml" in fd_params:
                        other_yaml_bindings = True
                        break
                    for sub in _iter_func_body_nodes(fd.body):
                        if isinstance(sub, ast.Global) and "yaml" in sub.names:
                            other_yaml_bindings = True
                            break
                        if isinstance(sub, ast.Name) and sub.id == "yaml" and isinstance(sub.ctx, (ast.Store, ast.Del)):
                            other_yaml_bindings = True
                            break
                    if other_yaml_bindings:
                        break
            if not other_yaml_bindings:
                yaml_top_ctor_safe = True

    yaml_module_aliases = set(explicit_pyyaml_aliases)
    if "yaml" not in module_uncond_non_pyyaml and not yaml_top_ctor_safe:
        yaml_module_aliases.add("yaml")
    # Collect same-file call sites relative to `except` spans with fixed-point transitive propagation
    # so 1-hop and multi-hop helpers exclusively invoked from `except` (e.g. `_handle_execution_error`
    # -> `_check_execution_error`), `shutil.rmtree` `onerror`/`onexc` callbacks, stdlib
    # `logging.Handler.handleError(self, record)` overrides (invoked from `Handler.emit`'s `except`),
    # and stdlib `socketserver.BaseServer.handle_error(self, request, client_address)` overrides
    # (including `http.server.HTTPServer` / `wsgiref.simple_server.WSGIServer`, invoked from
    # `BaseServer._handle_request_noblock` / `process_request`'s `except`) are not flagged for bare
    # `raise`, while helpers also called or referenced outside `except` remain flagged.
    _STDLIB_LOGGING_HANDLERS = frozenset(
        {
            "Handler",
            "StreamHandler",
            "FileHandler",
            "NullHandler",
            "WatchedFileHandler",
            "BaseRotatingHandler",
            "RotatingFileHandler",
            "TimedRotatingFileHandler",
            "SocketHandler",
            "DatagramHandler",
            "SysLogHandler",
            "NTEventLogHandler",
            "SMTPHandler",
            "MemoryHandler",
            "HTTPHandler",
            "BufferingHandler",
            "QueueHandler",
        }
    )
    _STDLIB_SOCKETSERVER_CLASSES = frozenset(
        {
            "BaseServer",
            "TCPServer",
            "UDPServer",
            "UnixStreamServer",
            "UnixDatagramServer",
            "ThreadingTCPServer",
            "ThreadingUDPServer",
            "ThreadingUnixStreamServer",
            "ThreadingUnixDatagramServer",
            "ForkingTCPServer",
            "ForkingUDPServer",
            "ForkingUnixStreamServer",
            "ForkingUnixDatagramServer",
        }
    )
    _STDLIB_HTTP_SERVER_CLASSES = frozenset({"HTTPServer", "ThreadingHTTPServer"})
    _STDLIB_WSGI_SERVER_CLASSES = frozenset({"WSGIServer"})

    logging_mod_aliases: set[str] = set()
    logging_handlers_aliases: set[str] = set()
    # Map bound local class name -> original stdlib logging handler attr name (e.g. {"SH": "StreamHandler"})
    logging_handler_classes: dict[str, str] = {}
    socketserver_mod_aliases: set[str] = set()
    http_pkg_aliases: set[str] = set()
    http_server_aliases: set[str] = set()
    wsgiref_pkg_aliases: set[str] = set()
    wsgiref_simple_aliases: set[str] = set()
    sys_mod_aliases: set[str] = set()
    sys_exc_info_aliases: set[str] = set()
    sys_exception_aliases: set[str] = set()
    # Map bound local class name -> (stdlib_module, original_class_name)
    stdlib_server_classes: dict[str, tuple[str, str]] = {}
    stdlib_cb_rebound_names: set[str] = set(module_rebound_yaml_names)
    stdlib_cb_bound_roles: dict[str, tuple[str, ...]] = {}
    has_module_wildcard_import = False

    def _record_stdlib_binding(bound: str, role: tuple[str, ...]) -> None:
        prev = stdlib_cb_bound_roles.get(bound)
        if prev is not None and prev != role:
            stdlib_cb_rebound_names.add(bound)
        else:
            stdlib_cb_bound_roles[bound] = role

    def _collect_module_block_def_names(stmts: list[ast.stmt]) -> None:
        for st in stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                stdlib_cb_rebound_names.add(st.name)
            elif isinstance(st, ast.If):
                _collect_module_block_def_names(st.body)
                _collect_module_block_def_names(st.orelse)
            elif isinstance(st, _try_types):
                _collect_module_block_def_names(st.body)
                for h in st.handlers:
                    _collect_module_block_def_names(h.body)
                _collect_module_block_def_names(st.orelse)
                _collect_module_block_def_names(st.finalbody)
            elif isinstance(st, (ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)):
                _collect_module_block_def_names(st.body)
                orelse = getattr(st, "orelse", None)
                if orelse:
                    _collect_module_block_def_names(orelse)
            elif hasattr(st, "cases"):
                for mc in getattr(st, "cases", []):
                    _collect_module_block_def_names(mc.body)

    _collect_module_block_def_names(tree.body)

    stdlib_cb_mutated_attrs: set[str] = {attr for _, attr in monkeypatched_yaml_attrs}
    for mst in _collect_module_scope_stmts(tree.body):
        if isinstance(mst, ast.Import):
            for alias in mst.names:
                bound = alias.asname or alias.name.split(".", 1)[0]
                if alias.name == "logging":
                    _record_stdlib_binding(bound, ("mod", "logging"))
                    logging_mod_aliases.add(bound)
                elif alias.name == "logging.handlers":
                    if alias.asname:
                        _record_stdlib_binding(alias.asname, ("mod", "logging.handlers"))
                        logging_handlers_aliases.add(alias.asname)
                    else:
                        _record_stdlib_binding("logging", ("mod", "logging"))
                        logging_mod_aliases.add("logging")
                elif alias.name.startswith("logging.") and not alias.asname:
                    _record_stdlib_binding("logging", ("mod", "logging"))
                    logging_mod_aliases.add("logging")
                elif alias.name == "socketserver":
                    _record_stdlib_binding(bound, ("mod", "socketserver"))
                    socketserver_mod_aliases.add(bound)
                elif alias.name == "http.server":
                    if alias.asname:
                        _record_stdlib_binding(alias.asname, ("mod", "http.server"))
                        http_server_aliases.add(alias.asname)
                    else:
                        _record_stdlib_binding("http", ("pkg", "http"))
                        http_pkg_aliases.add("http")
                elif (alias.name == "http" or alias.name.startswith("http.")) and not alias.asname:
                    _record_stdlib_binding("http", ("pkg", "http"))
                    http_pkg_aliases.add("http")
                elif alias.name == "wsgiref.simple_server":
                    if alias.asname:
                        _record_stdlib_binding(alias.asname, ("mod", "wsgiref.simple_server"))
                        wsgiref_simple_aliases.add(alias.asname)
                    else:
                        _record_stdlib_binding("wsgiref", ("pkg", "wsgiref"))
                        wsgiref_pkg_aliases.add("wsgiref")
                elif (alias.name == "wsgiref" or alias.name.startswith("wsgiref.")) and not alias.asname:
                    _record_stdlib_binding("wsgiref", ("pkg", "wsgiref"))
                    wsgiref_pkg_aliases.add("wsgiref")
                elif alias.name == "sys":
                    _record_stdlib_binding(bound, ("mod", "sys"))
                    sys_mod_aliases.add(bound)
                else:
                    stdlib_cb_rebound_names.add(bound)
        elif isinstance(mst, ast.ImportFrom):
            if any(alias.name == "*" for alias in mst.names):
                has_module_wildcard_import = True
            elif mst.level == 0 and mst.module == "logging":
                for alias in mst.names:
                    bound = alias.asname or alias.name
                    if alias.name == "handlers":
                        _record_stdlib_binding(bound, ("mod", "logging.handlers"))
                        logging_handlers_aliases.add(bound)
                    elif alias.name in _STDLIB_LOGGING_HANDLERS:
                        _record_stdlib_binding(bound, ("cls", "logging", alias.name))
                        logging_handler_classes[bound] = alias.name
                    else:
                        stdlib_cb_rebound_names.add(bound)
            elif mst.level == 0 and mst.module == "logging.handlers":
                for alias in mst.names:
                    bound = alias.asname or alias.name
                    if alias.name in _STDLIB_LOGGING_HANDLERS:
                        _record_stdlib_binding(bound, ("cls", "logging.handlers", alias.name))
                        logging_handler_classes[bound] = alias.name
                    else:
                        stdlib_cb_rebound_names.add(bound)
            elif mst.level == 0 and mst.module == "socketserver":
                for alias in mst.names:
                    bound = alias.asname or alias.name
                    if alias.name in _STDLIB_SOCKETSERVER_CLASSES:
                        _record_stdlib_binding(bound, ("cls", "socketserver", alias.name))
                        stdlib_server_classes[bound] = ("socketserver", alias.name)
                    else:
                        stdlib_cb_rebound_names.add(bound)
            elif mst.level == 0 and mst.module == "http":
                for alias in mst.names:
                    bound = alias.asname or alias.name
                    if alias.name == "server":
                        _record_stdlib_binding(bound, ("mod", "http.server"))
                        http_server_aliases.add(bound)
                    else:
                        stdlib_cb_rebound_names.add(bound)
            elif mst.level == 0 and mst.module == "http.server":
                for alias in mst.names:
                    bound = alias.asname or alias.name
                    if alias.name in _STDLIB_HTTP_SERVER_CLASSES:
                        _record_stdlib_binding(bound, ("cls", "http.server", alias.name))
                        stdlib_server_classes[bound] = ("http.server", alias.name)
                    else:
                        stdlib_cb_rebound_names.add(bound)
            elif mst.level == 0 and mst.module == "wsgiref":
                for alias in mst.names:
                    bound = alias.asname or alias.name
                    if alias.name == "simple_server":
                        _record_stdlib_binding(bound, ("mod", "wsgiref.simple_server"))
                        wsgiref_simple_aliases.add(bound)
                    else:
                        stdlib_cb_rebound_names.add(bound)
            elif mst.level == 0 and mst.module == "wsgiref.simple_server":
                for alias in mst.names:
                    bound = alias.asname or alias.name
                    if alias.name in _STDLIB_WSGI_SERVER_CLASSES:
                        _record_stdlib_binding(bound, ("cls", "wsgiref.simple_server", alias.name))
                        stdlib_server_classes[bound] = ("wsgiref.simple_server", alias.name)
                    else:
                        stdlib_cb_rebound_names.add(bound)
            elif mst.level == 0 and mst.module == "sys":
                for alias in mst.names:
                    bound = alias.asname or alias.name
                    if alias.name == "exc_info":
                        _record_stdlib_binding(bound, ("fn", "sys", "exc_info"))
                        sys_exc_info_aliases.add(bound)
                    elif alias.name == "exception":
                        _record_stdlib_binding(bound, ("fn", "sys", "exception"))
                        sys_exception_aliases.add(bound)
                    else:
                        stdlib_cb_rebound_names.add(bound)
            else:
                for alias in mst.names:
                    stdlib_cb_rebound_names.add(alias.asname or alias.name)
        elif isinstance(mst, ast.Delete):
            for dt in mst.targets:
                for inner in ast.walk(dt):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Del):
                        stdlib_cb_rebound_names.add(inner.id)
                    elif isinstance(inner, ast.Attribute) and isinstance(inner.ctx, ast.Del):
                        stdlib_cb_mutated_attrs.add(inner.attr)
    # Fail closed if any function or class mutates or deletes a module-level stdlib binding via `global`.
    for scope_node in ast.walk(tree):
        if isinstance(scope_node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            g_names: set[str] = set()
            for sub_g in _iter_func_body_nodes(scope_node.body):
                if isinstance(sub_g, ast.Global):
                    g_names.update(sub_g.names)
            if g_names:
                for sub_g in _iter_func_body_nodes(scope_node.body):
                    if isinstance(sub_g, ast.Name) and isinstance(sub_g.ctx, (ast.Store, ast.Del)) and sub_g.id in g_names:
                        stdlib_cb_rebound_names.add(sub_g.id)
                    elif isinstance(sub_g, (ast.Import, ast.ImportFrom)):
                        for al_g in sub_g.names:
                            b_g = al_g.asname or al_g.name.split(".", 1)[0]
                            if b_g in g_names:
                                stdlib_cb_rebound_names.add(b_g)
                    elif (
                        isinstance(sub_g, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                        and sub_g.name in g_names
                    ):
                        stdlib_cb_rebound_names.add(sub_g.name)
                    elif isinstance(sub_g, ast.ExceptHandler) and sub_g.name in g_names:
                        stdlib_cb_rebound_names.add(sub_g.name)
                    elif isinstance(sub_g, ast.AST):
                        for pat_attr in ("name", "rest"):
                            pv = getattr(sub_g, pat_attr, None)
                            if (
                                isinstance(pv, str)
                                and pv in g_names
                                and type(sub_g).__name__ in ("MatchAs", "MatchStar", "MatchMapping")
                            ):
                                stdlib_cb_rebound_names.add(pv)
    for node_mut in ast.walk(tree):
        if isinstance(node_mut, ast.Attribute) and isinstance(node_mut.ctx, (ast.Store, ast.Del)):
            stdlib_cb_mutated_attrs.add(node_mut.attr)
        elif (
            isinstance(node_mut, ast.Call)
            and isinstance(node_mut.func, ast.Name)
            and node_mut.func.id in ("setattr", "delattr")
            and len(node_mut.args) >= 2
        ):
            if isinstance(node_mut.args[1], ast.Constant) and isinstance(node_mut.args[1].value, str):
                stdlib_cb_mutated_attrs.add(node_mut.args[1].value)
            elif isinstance(node_mut.args[0], ast.Name):
                stdlib_cb_rebound_names.add(node_mut.args[0].id)
            elif isinstance(node_mut.args[0], ast.Attribute):
                stdlib_cb_mutated_attrs.add(node_mut.args[0].attr)

    def _is_stdlib_logging_handler_base(base: ast.expr) -> bool:
        if has_module_wildcard_import:
            return False
        if isinstance(base, ast.Name):
            orig_attr = logging_handler_classes.get(base.id)
            return (
                orig_attr is not None
                and base.id not in stdlib_cb_rebound_names
                and orig_attr not in stdlib_cb_mutated_attrs
            )
        if isinstance(base, ast.Attribute) and base.attr in _STDLIB_LOGGING_HANDLERS:
            if base.attr in stdlib_cb_mutated_attrs:
                return False
            val = base.value
            if isinstance(val, ast.Name):
                return (
                    val.id in (logging_mod_aliases | logging_handlers_aliases)
                    and val.id not in stdlib_cb_rebound_names
                )
            if (
                isinstance(val, ast.Attribute)
                and val.attr == "handlers"
                and "handlers" not in stdlib_cb_mutated_attrs
                and isinstance(val.value, ast.Name)
                and val.value.id in logging_mod_aliases
                and val.value.id not in stdlib_cb_rebound_names
            ):
                return True
        return False

    def _is_stdlib_socketserver_base(base: ast.expr) -> bool:
        if has_module_wildcard_import:
            return False
        if isinstance(base, ast.Name):
            spec = stdlib_server_classes.get(base.id)
            if spec is None or base.id in stdlib_cb_rebound_names:
                return False
            mod_name, orig_attr = spec
            if orig_attr in stdlib_cb_mutated_attrs:
                return False
            if mod_name == "http.server" and "server" in stdlib_cb_mutated_attrs:
                return False
            if mod_name == "wsgiref.simple_server" and "simple_server" in stdlib_cb_mutated_attrs:
                return False
            return True
        if isinstance(base, ast.Attribute):
            if base.attr in stdlib_cb_mutated_attrs:
                return False
            val = base.value
            if isinstance(val, ast.Name) and val.id not in stdlib_cb_rebound_names:
                if base.attr in _STDLIB_SOCKETSERVER_CLASSES and val.id in socketserver_mod_aliases:
                    return True
                if base.attr in _STDLIB_HTTP_SERVER_CLASSES and val.id in http_server_aliases:
                    return "server" not in stdlib_cb_mutated_attrs
                if base.attr in _STDLIB_WSGI_SERVER_CLASSES and val.id in wsgiref_simple_aliases:
                    return "simple_server" not in stdlib_cb_mutated_attrs
            elif isinstance(val, ast.Attribute) and isinstance(val.value, ast.Name):
                if val.value.id in stdlib_cb_rebound_names:
                    return False
                if (
                    base.attr in _STDLIB_HTTP_SERVER_CLASSES
                    and val.attr == "server"
                    and "server" not in stdlib_cb_mutated_attrs
                    and val.value.id in http_pkg_aliases
                ):
                    return True
                if (
                    base.attr in _STDLIB_WSGI_SERVER_CLASSES
                    and val.attr == "simple_server"
                    and "simple_server" not in stdlib_cb_mutated_attrs
                    and val.value.id in wsgiref_pkg_aliases
                ):
                    return True
        return False

    # Restrict to top-level ClassDefs so function-local or enclosing-class shadowing cannot spoof bases.
    logging_handle_error_ids: set[int] = set()
    server_handle_error_ids: set[int] = set()
    for node_cls in tree.body:
        if not isinstance(node_cls, ast.ClassDef):
            continue
        if any(_is_stdlib_logging_handler_base(b) for b in node_cls.bases):
            for cst in node_cls.body:
                if (
                    isinstance(cst, ast.FunctionDef)
                    and cst.name == "handleError"
                    and not cst.decorator_list
                    and len(cst.args.posonlyargs) + len(cst.args.args) == 2
                ):
                    logging_handle_error_ids.add(id(cst))
        if any(_is_stdlib_socketserver_base(b) for b in node_cls.bases):
            for cst in node_cls.body:
                if (
                    isinstance(cst, ast.FunctionDef)
                    and cst.name == "handle_error"
                    and not cst.decorator_list
                    and len(cst.args.posonlyargs) + len(cst.args.args) == 3
                ):
                    server_handle_error_ids.add(id(cst))

    rmtree_error_callbacks: set[str] = set()
    call_site_lines_by_name: dict[str, set[int]] = {}
    handle_error_ref_lines: set[int] = set()
    server_handle_error_ref_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr == "handleError":
                handle_error_ref_lines.add(node.lineno)
            elif node.attr == "handle_error":
                server_handle_error_ref_lines.add(node.lineno)
        elif isinstance(node, ast.Name):
            if node.id == "handleError":
                handle_error_ref_lines.add(node.lineno)
            elif node.id == "handle_error":
                server_handle_error_ref_lines.add(node.lineno)
        elif isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg in ("onerror", "onexc"):
                    if isinstance(kw.value, ast.Name):
                        rmtree_error_callbacks.add(kw.value.id)
                    elif isinstance(kw.value, ast.Attribute):
                        rmtree_error_callbacks.add(kw.value.attr)
            cname = (
                node.func.id
                if isinstance(node.func, ast.Name)
                else (node.func.attr if isinstance(node.func, ast.Attribute) else None)
            )
            if cname:
                call_site_lines_by_name.setdefault(cname, set()).add(node.lineno)
    except_ctx_lines: set[int] = set(except_lines)
    added_helper_ids: set[int] = set()
    all_handle_error_own_lines: set[int] = set()
    handle_error_own_lines_by_id: dict[int, set[int]] = {}
    all_server_handle_error_own_lines: set[int] = set()
    server_handle_error_own_lines_by_id: dict[int, set[int]] = {}
    for fdef in func_defs:
        if id(fdef) in logging_handle_error_ids:
            own_lns = {
                ln
                for sub in _iter_func_body_nodes(fdef.body)
                if (ln := getattr(sub, "lineno", None)) is not None
            }
            handle_error_own_lines_by_id[id(fdef)] = own_lns
            all_handle_error_own_lines.update(own_lns)
        if id(fdef) in server_handle_error_ids:
            own_lns = {
                ln
                for sub in _iter_func_body_nodes(fdef.body)
                if (ln := getattr(sub, "lineno", None)) is not None
            }
            server_handle_error_own_lines_by_id[id(fdef)] = own_lns
            all_server_handle_error_own_lines.update(own_lns)
    handle_error_external_lines = (
        call_site_lines_by_name.get("handleError", set()) | handle_error_ref_lines
    ) - all_handle_error_own_lines
    server_handle_error_external_lines = (
        call_site_lines_by_name.get("handle_error", set()) | server_handle_error_ref_lines
    ) - all_server_handle_error_own_lines
    for fdef in func_defs:
        arg_names = {a.arg for a in fdef.args.args + fdef.args.posonlyargs + fdef.args.kwonlyargs}
        is_logging_handle_error = (
            id(fdef) in logging_handle_error_ids
            and handle_error_external_lines.issubset(except_ctx_lines)
        )
        is_server_handle_error = (
            id(fdef) in server_handle_error_ids
            and server_handle_error_external_lines.issubset(except_ctx_lines)
        )
        if is_logging_handle_error:
            added_helper_ids.add(id(fdef))
            for ln in handle_error_own_lines_by_id[id(fdef)]:
                except_helper_lines.add(ln)
                except_ctx_lines.add(ln)
        elif is_server_handle_error:
            added_helper_ids.add(id(fdef))
            for ln in server_handle_error_own_lines_by_id[id(fdef)]:
                except_helper_lines.add(ln)
                except_ctx_lines.add(ln)
        elif "exc_info" in arg_names or fdef.name in rmtree_error_callbacks:
            added_helper_ids.add(id(fdef))
            for sub in ast.walk(fdef):
                ln = getattr(sub, "lineno", None)
                if ln is not None:
                    except_helper_lines.add(ln)
                    except_ctx_lines.add(ln)
    changed_exc = True
    while changed_exc:
        changed_exc = False
        for fdef in func_defs:
            if id(fdef) in added_helper_ids:
                continue
            sites = call_site_lines_by_name.get(fdef.name)
            if sites and sites.issubset(except_ctx_lines):
                added_helper_ids.add(id(fdef))
                changed_exc = True
                for sub in ast.walk(fdef):
                    ln = getattr(sub, "lineno", None)
                    if ln is not None:
                        except_helper_lines.add(ln)
                        except_ctx_lines.add(ln)
    # Recognize bare `raise` guarded by a provable stdlib `sys.exc_info()` / `sys.exception()`
    # active-exception check (e.g. Flask `if error is sys.exc_info()[1]: raise`), failing closed
    # on None/Optional/alias/reassigned/nonlocal comparands, yield/await suspension, wrong polarity
    # (`is None`), `or` chains, or shadowed/global-mutated `sys`.
    sys_guarded_bare_raise_lines: set[int] = set()

    nullable_type_names: set[str] = {"None", "NoneType", "Optional", "Any", "object"}
    for sub_n in ast.walk(tree):
        if isinstance(sub_n, ast.ImportFrom) and sub_n.level == 0 and sub_n.module in ("typing", "typing_extensions"):
            for al in sub_n.names:
                if al.name in ("Optional", "Any", "Union"):
                    nullable_type_names.add(al.asname or al.name)
        elif isinstance(sub_n, ast.ImportFrom) and sub_n.level == 0 and sub_n.module == "types":
            for al in sub_n.names:
                if al.name == "NoneType":
                    nullable_type_names.add(al.asname or al.name)
        elif isinstance(sub_n, ast.Assign):
            for tgt in sub_n.targets:
                for inner in ast.walk(tgt):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                        nullable_type_names.add(inner.id)
                    elif isinstance(inner, ast.Attribute) and isinstance(inner.ctx, ast.Store):
                        nullable_type_names.add(inner.attr)
        elif isinstance(sub_n, ast.AnnAssign):
            if isinstance(sub_n.target, ast.Name):
                nullable_type_names.add(sub_n.target.id)
            elif isinstance(sub_n.target, ast.Attribute):
                nullable_type_names.add(sub_n.target.attr)
        elif isinstance(sub_n, ast.NamedExpr) and isinstance(sub_n.target, ast.Name):
            nullable_type_names.add(sub_n.target.id)
        elif (
            isinstance(sub_n, ast.Call)
            and isinstance(sub_n.func, ast.Name)
            and sub_n.func.id == "setattr"
            and len(sub_n.args) >= 2
            and isinstance(sub_n.args[1], ast.Constant)
            and isinstance(sub_n.args[1].value, str)
        ):
            nullable_type_names.add(sub_n.args[1].value)
        elif type(sub_n).__name__ == "TypeAlias":
            ta_name = getattr(sub_n, "name", None)
            if isinstance(ta_name, ast.Name):
                nullable_type_names.add(ta_name.id)

    def _annotation_allows_none(
        ann: ast.expr | None,
        extra_nullable: frozenset[str] = frozenset(),
        _depth: int = 0,
    ) -> bool:
        if ann is None:
            return False
        if _depth > 4:
            return True
        for sub in ast.walk(ann):
            if isinstance(sub, ast.Constant):
                if sub.value is None:
                    return True
                if isinstance(sub.value, str):
                    try:
                        parsed = ast.parse(sub.value, mode="eval").body
                    except SyntaxError:
                        return True
                    if _annotation_allows_none(parsed, extra_nullable, _depth + 1):
                        return True
            elif isinstance(sub, ast.Name) and (sub.id in nullable_type_names or sub.id in extra_nullable):
                return True
            elif isinstance(sub, ast.Attribute) and (sub.attr in nullable_type_names or sub.attr in extra_nullable):
                return True
        return False

    def _expr_or_stmt_suspends(node: ast.AST) -> bool:
        # Walk enclosing-scope evaluation only: inspect nested def/class/lambda headers
        # (decorators, defaults, annotations, bases, keywords) evaluated at definition time,
        # without descending into their deferred bodies.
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
            stack.extend(ast.iter_child_nodes(sub))
        return False

    def _is_sys_exc_info_call(expr: ast.expr, shadowed: set[str]) -> bool:
        if has_module_wildcard_import or not isinstance(expr, ast.Call):
            return False
        if expr.args or expr.keywords:
            return False
        fn = expr.func
        if isinstance(fn, ast.Name):
            return (
                fn.id in sys_exc_info_aliases
                and fn.id not in stdlib_cb_rebound_names
                and fn.id not in shadowed
                and "exc_info" not in stdlib_cb_mutated_attrs
            )
        if (
            isinstance(fn, ast.Attribute)
            and fn.attr == "exc_info"
            and "exc_info" not in stdlib_cb_mutated_attrs
            and isinstance(fn.value, ast.Name)
            and fn.value.id in sys_mod_aliases
            and fn.value.id not in stdlib_cb_rebound_names
            and fn.value.id not in shadowed
        ):
            return True
        return False

    def _is_sys_exc_value_expr(expr: ast.expr, shadowed: set[str]) -> bool:
        if has_module_wildcard_import:
            return False
        # `sys.exception()` / `exception()` (Python 3.11+)
        if isinstance(expr, ast.Call) and not expr.args and not expr.keywords:
            fn = expr.func
            if isinstance(fn, ast.Name):
                return (
                    fn.id in sys_exception_aliases
                    and fn.id not in stdlib_cb_rebound_names
                    and fn.id not in shadowed
                    and "exception" not in stdlib_cb_mutated_attrs
                )
            if (
                isinstance(fn, ast.Attribute)
                and fn.attr == "exception"
                and "exception" not in stdlib_cb_mutated_attrs
                and isinstance(fn.value, ast.Name)
                and fn.value.id in sys_mod_aliases
                and fn.value.id not in stdlib_cb_rebound_names
                and fn.value.id not in shadowed
            ):
                return True
        # `sys.exc_info()[0]` / `[1]` / `[2]`
        if (
            isinstance(expr, ast.Subscript)
            and _is_sys_exc_info_call(expr.value, shadowed)
            and isinstance(expr.slice, ast.Constant)
            and type(expr.slice.value) is int
            and expr.slice.value in (0, 1, 2)
        ):
            return True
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

    def _is_active_exc_guard_test(
        test: ast.expr,
        shadowed: set[str],
        non_none_names: set[str],
        reassigned: set[str],
    ) -> bool:
        if _expr_or_stmt_suspends(test):
            return False
        if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
            augmented = non_none_names | (_extract_non_none_guard_names(test) - reassigned)
            return any(_is_active_exc_guard_test(v, shadowed, augmented, reassigned) for v in test.values)
        if _is_sys_exc_value_expr(test, shadowed):
            return True
        if (
            isinstance(test, ast.Call)
            and isinstance(test.func, ast.Name)
            and test.func.id == "any"
            and "any" not in shadowed
            and "any" not in stdlib_cb_rebound_names
            and len(test.args) == 1
            and not test.keywords
            and _is_sys_exc_info_call(test.args[0], shadowed)
        ):
            return True
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and len(test.comparators) == 1:
            op = test.ops[0]
            left, right = test.left, test.comparators[0]
            if isinstance(op, (ast.IsNot, ast.NotEq)):
                if _is_sys_exc_value_expr(left, shadowed) and isinstance(right, ast.Constant) and right.value is None:
                    return True
                if _is_sys_exc_value_expr(right, shadowed) and isinstance(left, ast.Constant) and left.value is None:
                    return True
            elif isinstance(op, ast.Is):
                if _is_sys_exc_value_expr(right, shadowed) and isinstance(left, ast.Name) and left.id in non_none_names:
                    return True
                if _is_sys_exc_value_expr(left, shadowed) and isinstance(right, ast.Name) and right.id in non_none_names:
                    return True
        return False

    def _collect_scope_bindings(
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
                    for inner in ast.walk(tgt):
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
                    for inner in ast.walk(dt):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Del):
                            local_shadowed.add(inner.id)
                            maybe_none.add(inner.id)
            # Also catch walrus `NamedExpr` inside expressions on this statement (not inside nested defs/lambdas)
            for child in ast.iter_child_nodes(st):
                if isinstance(child, (ast.stmt, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                    continue
                for sub_e in _iter_func_body_nodes([child]):
                    if isinstance(sub_e, ast.NamedExpr) and isinstance(sub_e.target, ast.Name):
                        local_shadowed.add(sub_e.target.id)
                        maybe_none.add(sub_e.target.id)
            if isinstance(st, ast.If):
                _collect_scope_bindings(st.body, active_except_as, local_shadowed, maybe_none, except_derived)
                _collect_scope_bindings(st.orelse, active_except_as, local_shadowed, maybe_none, except_derived)
            elif isinstance(st, _try_types):
                _collect_scope_bindings(st.body, active_except_as, local_shadowed, maybe_none, except_derived)
                for h in st.handlers:
                    h_rebound = False
                    if h.name:
                        local_shadowed.add(h.name)
                        for sub_h in _iter_func_body_nodes(h.body):
                            if isinstance(sub_h, ast.Name) and isinstance(sub_h.ctx, (ast.Store, ast.Del)) and sub_h.id == h.name:
                                h_rebound = True
                                break
                    next_exc = active_except_as | ({h.name} if h.name and not h_rebound else set())
                    _collect_scope_bindings(h.body, next_exc, local_shadowed, maybe_none, except_derived)
                _collect_scope_bindings(st.orelse, active_except_as, local_shadowed, maybe_none, except_derived)
                _collect_scope_bindings(st.finalbody, active_except_as, local_shadowed, maybe_none, except_derived)
            elif isinstance(st, (ast.For, ast.AsyncFor)):
                for inner in ast.walk(st.target):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                        local_shadowed.add(inner.id)
                        maybe_none.add(inner.id)
                _collect_scope_bindings(st.body, active_except_as, local_shadowed, maybe_none, except_derived)
                _collect_scope_bindings(st.orelse, active_except_as, local_shadowed, maybe_none, except_derived)
            elif isinstance(st, ast.While):
                _collect_scope_bindings(st.body, active_except_as, local_shadowed, maybe_none, except_derived)
                _collect_scope_bindings(st.orelse, active_except_as, local_shadowed, maybe_none, except_derived)
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                for wi in st.items:
                    if wi.optional_vars is not None:
                        for inner in ast.walk(wi.optional_vars):
                            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                                local_shadowed.add(inner.id)
                                maybe_none.add(inner.id)
                _collect_scope_bindings(st.body, active_except_as, local_shadowed, maybe_none, except_derived)
            elif hasattr(st, "cases"):
                for mc in getattr(st, "cases", []):
                    for pat_node in ast.walk(mc.pattern):
                        nm = getattr(pat_node, "name", None)
                        if isinstance(nm, str):
                            local_shadowed.add(nm)
                            maybe_none.add(nm)
                    _collect_scope_bindings(mc.body, active_except_as, local_shadowed, maybe_none, except_derived)

    def _walk_sys_guarded_raises(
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
                # Compute fresh scope for child function (inheriting enclosing shadowed names & type params)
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
                # Any name mutated via `nonlocal` inside a nested def can be reassigned to None
                for nested in ast.walk(st):
                    if nested is not st and isinstance(nested, ast.Nonlocal):
                        fn_reassigned.update(nested.names)
                fn_maybe_none: set[str] = set(defaulted_pos) | set(defaulted_kw) | set(fn_reassigned)
                for a in all_params:
                    if _annotation_allows_none(a.annotation, fn_extra_nullable):
                        fn_maybe_none.add(a.arg)
                fn_except_derived: set[str] = set()
                fn_body_mutated: set[str] = set()
                _collect_scope_bindings(st.body, frozenset(), fn_shadowed, fn_body_mutated, fn_except_derived)
                fn_reassigned |= fn_body_mutated
                fn_maybe_none |= fn_body_mutated
                fn_non_none = ({a.arg for a in all_params} | fn_except_derived) - fn_maybe_none
                _walk_sys_guarded_raises(st.body, fn_shadowed, fn_non_none, fn_reassigned, False, fn_extra_nullable)
                if _expr_or_stmt_suspends(st):
                    cur_guard = False
                continue
            if isinstance(st, ast.ClassDef):
                cls_extra: set[str] = {
                    tp.name for tp in getattr(st, "type_params", ()) if isinstance(getattr(tp, "name", None), str)
                }
                _walk_sys_guarded_raises(st.body, shadowed, set(), set(), False, extra_nullable | cls_extra)
                if _expr_or_stmt_suspends(st):
                    cur_guard = False
                continue
            if isinstance(st, ast.Raise) and st.exc is None and cur_guard:
                sys_guarded_bare_raise_lines.add(st.lineno)
                continue
            if isinstance(st, ast.If):
                test_suspends = _expr_or_stmt_suspends(st.test)
                guard_here = (not test_suspends) and (
                    cur_guard or _is_active_exc_guard_test(st.test, shadowed, non_none_names, reassigned)
                )
                body_non_none = (
                    non_none_names
                    if test_suspends
                    else (non_none_names | (_extract_non_none_guard_names(st.test) - reassigned))
                )
                _walk_sys_guarded_raises(st.body, shadowed, body_non_none, reassigned, guard_here, extra_nullable)
                _walk_sys_guarded_raises(
                    st.orelse, shadowed, non_none_names, reassigned, cur_guard and not test_suspends, extra_nullable
                )
            elif isinstance(st, _try_types):
                try_body_suspends = any(_expr_or_stmt_suspends(s) for s in st.body)
                any_handler_suspends = any(
                    (h.type is not None and _expr_or_stmt_suspends(h.type))
                    or any(_expr_or_stmt_suspends(s) for s in h.body)
                    for h in st.handlers
                )
                orelse_suspends = any(_expr_or_stmt_suspends(s) for s in st.orelse)
                _walk_sys_guarded_raises(st.body, shadowed, non_none_names, reassigned, cur_guard, extra_nullable)
                prior_handler_type_suspends = False
                for h in st.handlers:
                    if h.type is not None and _expr_or_stmt_suspends(h.type):
                        prior_handler_type_suspends = True
                    _walk_sys_guarded_raises(
                        h.body,
                        shadowed,
                        non_none_names,
                        reassigned,
                        cur_guard and not try_body_suspends and not prior_handler_type_suspends,
                        extra_nullable,
                    )
                _walk_sys_guarded_raises(
                    st.orelse, shadowed, non_none_names, reassigned, cur_guard and not try_body_suspends, extra_nullable
                )
                _walk_sys_guarded_raises(
                    st.finalbody,
                    shadowed,
                    non_none_names,
                    reassigned,
                    cur_guard and not (try_body_suspends or any_handler_suspends or orelse_suspends),
                    extra_nullable,
                )
            elif isinstance(st, (ast.For, ast.AsyncFor, ast.While)):
                loop_guard = cur_guard and not _expr_or_stmt_suspends(st)
                _walk_sys_guarded_raises(st.body, shadowed, non_none_names, reassigned, loop_guard, extra_nullable)
                _walk_sys_guarded_raises(st.orelse, shadowed, non_none_names, reassigned, loop_guard, extra_nullable)
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                with_guard = cur_guard and not isinstance(st, ast.AsyncWith) and not any(
                    _expr_or_stmt_suspends(wi.context_expr) for wi in st.items
                )
                _walk_sys_guarded_raises(st.body, shadowed, non_none_names, reassigned, with_guard, extra_nullable)
            elif hasattr(st, "cases"):
                subj_suspends = _expr_or_stmt_suspends(getattr(st, "subject"))
                prior_case_guard_suspends = False
                for mc in getattr(st, "cases", []):
                    mc_guard = getattr(mc, "guard", None)
                    if mc_guard is not None and _expr_or_stmt_suspends(mc_guard):
                        prior_case_guard_suspends = True
                    _walk_sys_guarded_raises(
                        mc.body,
                        shadowed,
                        non_none_names,
                        reassigned,
                        cur_guard and not subj_suspends and not prior_case_guard_suspends,
                        extra_nullable,
                    )
            if _expr_or_stmt_suspends(st):
                cur_guard = False

    _walk_sys_guarded_raises(tree.body, set(), set(), set(), False)

    # Track exact scope-bound `tarfile.open()` / `TarFile()` handles (including aliases,
    # function-local/try imports, chained/conditional/walrus bindings, handle aliases, inline
    # `tarfile.open(...).extract(...)`, and nested closures) for `.extract()` (CWE-22), while
    # failing closed on any shadowed `tarfile` name or non-tar rebinding/comprehension target.
    exact_tarfile_extract_call_ids: set[int] = set()
    exact_tarfile_extractall_call_ids: set[int] = set()
    pep706_filtered_extract_call_ids: set[int] = set()
    # Strict allowlist for tarfile module alias loads: any alias escape (`m = tarfile`),
    # `getattr(tarfile, "__dict__")`, `vars(tarfile)`, `monkeypatch.setattr("tarfile.tar_filter", ...)`,
    # or direct attribute store/del sets `tarfile_filter_attrs_mutated = True` (fail closed).
    _all_tarfile_mod_names: set[str] = {"tarfile"}
    for _imn in ast.walk(tree):
        if isinstance(_imn, ast.Import):
            for _al in _imn.names:
                if _al.name == "tarfile":
                    _all_tarfile_mod_names.add(_al.asname or "tarfile")
    _allowed_tarfile_mod_load_ids: set[int] = set()
    tarfile_filter_attrs_mutated = False
    _callable_patch_dunders = frozenset(
        {"__code__", "__defaults__", "__kwdefaults__", "__closure__", "__globals__", "__dict__", "__class__", "__call__"}
    )
    for _tfn in ast.walk(tree):
        if isinstance(_tfn, ast.ImportFrom) and _tfn.level == 0 and _tfn.module == "tarfile":
            if any(_al.name.startswith("__") for _al in _tfn.names):
                tarfile_filter_attrs_mutated = True
        elif isinstance(_tfn, ast.Attribute):
            if _tfn.attr == "__globals__" or (
                _tfn.attr in _callable_patch_dunders and isinstance(_tfn.ctx, (ast.Store, ast.Del))
            ):
                tarfile_filter_attrs_mutated = True
            elif _tfn.attr in ("data_filter", "tar_filter") and isinstance(_tfn.ctx, (ast.Store, ast.Del)):
                tarfile_filter_attrs_mutated = True
            elif isinstance(_tfn.value, ast.Name) and _tfn.value.id in _all_tarfile_mod_names:
                if isinstance(_tfn.ctx, ast.Load) and _tfn.attr not in ("__dict__", "__setattr__", "__delattr__"):
                    _allowed_tarfile_mod_load_ids.add(id(_tfn.value))
                else:
                    tarfile_filter_attrs_mutated = True
        elif isinstance(_tfn, ast.Subscript):
            _sl = _tfn.slice
            if isinstance(_sl, ast.Constant) and isinstance(_sl.value, str):
                if _sl.value == "tarfile" or (
                    isinstance(_tfn.ctx, (ast.Store, ast.Del)) and _sl.value in ("data_filter", "tar_filter")
                ):
                    tarfile_filter_attrs_mutated = True
        elif isinstance(_tfn, ast.Call):
            _cf_name = (
                _tfn.func.id
                if isinstance(_tfn.func, ast.Name)
                else (_tfn.func.attr if isinstance(_tfn.func, ast.Attribute) else None)
            )
            if (
                isinstance(_tfn.func, ast.Name)
                and _tfn.func.id in ("getattr", "hasattr")
                and not _tfn.keywords
                and len(_tfn.args) >= 2
                and isinstance(_tfn.args[0], ast.Name)
                and _tfn.args[0].id in _all_tarfile_mod_names
                and isinstance(_tfn.args[1], ast.Constant)
                and isinstance(_tfn.args[1].value, str)
                and not _tfn.args[1].value.startswith("__")
            ):
                _allowed_tarfile_mod_load_ids.add(id(_tfn.args[0]))
            # String-targeted patching / dynamic module lookup (scoped to lookup/patch/reflection
            # callees so benign messages like `ValueError("Corrupt tarfile. Aborting")` or
            # `print("tarfile")` never trigger a false positive).
            _is_reflect_or_patch = _cf_name in (
                "import_module",
                "__import__",
                "get",
                "pop",
                "setdefault",
                "patch",
                "object",
                "setattr",
                "delattr",
                "getattr",
            )
            if _is_reflect_or_patch:
                for _a in list(_tfn.args) + [kw.value for kw in _tfn.keywords]:
                    if isinstance(_a, ast.Constant) and isinstance(_a.value, str):
                        if (
                            "tarfile." in _a.value
                            or _a.value in ("tarfile", "__globals__", "__dict__", "__code__", "__defaults__", "__kwdefaults__")
                            or (_cf_name in ("setattr", "delattr") and _a.value in ("data_filter", "tar_filter"))
                        ):
                            tarfile_filter_attrs_mutated = True
    if not tarfile_filter_attrs_mutated:
        for _tfn in ast.walk(tree):
            if (
                isinstance(_tfn, ast.Name)
                and isinstance(_tfn.ctx, ast.Load)
                and _tfn.id in _all_tarfile_mod_names
                and id(_tfn) not in _allowed_tarfile_mod_load_ids
            ):
                tarfile_filter_attrs_mutated = True
                break

    def _collect_scope_stmts(stmts: list[ast.stmt]) -> list[ast.stmt]:
        out: list[ast.stmt] = []
        for st in stmts:
            out.append(st)
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(st, ast.If):
                out.extend(_collect_scope_stmts(st.body))
                out.extend(_collect_scope_stmts(st.orelse))
            elif isinstance(st, _try_types):
                out.extend(_collect_scope_stmts(st.body))
                for h in st.handlers:
                    out.extend(_collect_scope_stmts(h.body))
                out.extend(_collect_scope_stmts(st.orelse))
                out.extend(_collect_scope_stmts(st.finalbody))
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                out.extend(_collect_scope_stmts(st.body))
            elif isinstance(st, (ast.For, ast.AsyncFor, ast.While)):
                out.extend(_collect_scope_stmts(st.body))
                out.extend(_collect_scope_stmts(st.orelse))
            elif hasattr(st, "cases"):
                for mc in getattr(st, "cases", []):
                    out.extend(_collect_scope_stmts(mc.body))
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
            stack.extend(ast.iter_child_nodes(cur))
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
            for inner in ast.walk(node)
            if isinstance(inner, ast.Name) and isinstance(inner.ctx, (ast.Store, ast.Del))
        ]

    # Collect module-level names declared `global` anywhere (so a nested function rebinding a
    # module-level tar handle or `tarfile` via `global` fails closed conservatively).
    tar_global_mutated: set[str] = set()
    for _gn in ast.walk(tree):
        if isinstance(_gn, ast.Global):
            tar_global_mutated.update(_gn.names)

    def _analyze_tarfile_extract_scope(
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
        scope_stmts = _collect_scope_stmts(stmts)
        # 1. Discover local tarfile imports vs any non-tarfile bindings in this scope
        local_mod_imports: set[str] = set()
        local_fn_imports: set[str] = set()
        local_filter_imports: set[str] = set()
        local_non_tar_import_names: set[str] = set(extra_non_tar_names or set())
        local_all_bound: set[str] = set(param_names)
        local_non_tar_vars: set[str] = set(param_names) | set(extra_non_tar_names or set())
        if is_module_scope:
            local_non_tar_vars.update(tar_global_mutated)
            local_non_tar_import_names.update(tar_global_mutated)
        has_local_wildcard = False
        # Candidate bindings: list of (target_name, rhs_expr)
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
            elif isinstance(st, _try_types):
                for h in st.handlers:
                    if h.name:
                        local_all_bound.add(h.name)
                        local_non_tar_vars.add(h.name)
                        local_non_tar_import_names.add(h.name)
            elif hasattr(st, "cases"):
                for mc in getattr(st, "cases", []):
                    for pat_node in ast.walk(mc.pattern):
                        for pat_attr in ("name", "rest"):
                            pv = getattr(pat_node, pat_attr, None)
                            if isinstance(pv, str) and type(pat_node).__name__ in ("MatchAs", "MatchStar", "MatchMapping"):
                                local_all_bound.add(pv)
                                local_non_tar_vars.add(pv)
                                local_non_tar_import_names.add(pv)

        # Also collect walrus `NamedExpr` bindings anywhere in expressions of this scope
        for expr_n in _collect_expr_nodes_in_scope(stmts):
            if isinstance(expr_n, ast.NamedExpr) and isinstance(expr_n.target, ast.Name):
                nm = expr_n.target.id
                local_all_bound.add(nm)
                local_non_tar_import_names.add(nm)
                tar_candidates.append((nm, expr_n.value))

        # Effective tarfile module/function/filter aliases in this scope (shadowed, wildcard, or role-conflicted dropped)
        _enc_filters = set(enc_filter_aliases or set())
        _enc_sh_builtins = set(enc_shadowed_builtins or set())
        _pep706_builtins = {"getattr", "hasattr", "setattr", "delattr"}
        role_conflict = (
            (local_mod_imports & local_fn_imports)
            | (local_mod_imports & local_filter_imports)
            | (local_fn_imports & local_filter_imports)
        )
        if has_local_wildcard:
            eff_mod: set[str] = set()
            eff_fn: set[str] = set()
            eff_filters: set[str] = set()
            eff_sh_builtins: set[str] = set(_pep706_builtins)
            inherited_tar: set[str] = set()
        else:
            eff_mod = ((enc_mod_aliases - local_all_bound) | local_mod_imports) - local_non_tar_import_names - role_conflict
            eff_fn = ((enc_fn_aliases - local_all_bound) | local_fn_imports) - local_non_tar_import_names - role_conflict
            eff_filters = ((_enc_filters - local_all_bound) | local_filter_imports) - local_non_tar_import_names - role_conflict
            eff_mod -= param_names
            eff_fn -= param_names
            eff_filters -= param_names
            eff_sh_builtins = (
                _enc_sh_builtins
                | (local_all_bound & _pep706_builtins)
                | (tar_global_mutated & _pep706_builtins)
            )
            inherited_tar = enc_tar_vars - local_all_bound

        # 2. Classify candidate bindings: a local variable is a pure tar handle iff EVERY binding
        # to it in this scope is a tar-open expression or an alias of another pure tar handle.
        cand_by_name: dict[str, list[ast.expr]] = {}
        for nm, rhs in tar_candidates:
            cand_by_name.setdefault(nm, []).append(rhs)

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

        # 3. Walk expressions in this scope tracking comprehension target shadowing
        def _scan_exprs_for_extract(node: ast.AST, comp_shadowed: frozenset[str]) -> None:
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
                    _scan_exprs_for_extract(d, comp_shadowed)
                for d in node.args.kw_defaults:
                    if d is not None:
                        _scan_exprs_for_extract(d, comp_shadowed)
                _scan_exprs_for_extract(node.body, comp_shadowed | l_params)
                return
            if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                cur_sh = set(comp_shadowed)
                for gen in node.generators:
                    _scan_exprs_for_extract(gen.iter, frozenset(cur_sh))
                    cur_sh.update(_target_store_names(gen.target))
                    for if_e in gen.ifs:
                        _scan_exprs_for_extract(if_e, frozenset(cur_sh))
                if isinstance(node, ast.DictComp):
                    _scan_exprs_for_extract(node.key, frozenset(cur_sh))
                    _scan_exprs_for_extract(node.value, frozenset(cur_sh))
                else:
                    _scan_exprs_for_extract(node.elt, frozenset(cur_sh))
                return
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("extract", "extractall"):
                recv = node.func.value
                _target_ids = exact_tarfile_extract_call_ids if node.func.attr == "extract" else exact_tarfile_extractall_call_ids
                if isinstance(recv, ast.Name) and recv.id in pure_tar and recv.id not in comp_shadowed:
                    _target_ids.add(id(node))
                elif _is_tar_open_expr(recv, eff_mod - comp_shadowed, eff_fn - comp_shadowed):
                    _target_ids.add(id(node))
            for child in ast.iter_child_nodes(node):
                _scan_exprs_for_extract(child, comp_shadowed)

        # 3b. Flow-sensitive per-scope PEP 706 `tar_.extraction_filter = ...` tracker
        # Recognizes receiver-bound safe callable filter assignments (`tarfile.data_filter`,
        # `tarfile.tar_filter`, `getattr(tarfile, "data_filter"|"tar_filter", ...)`, and
        # `if hasattr(tarfile, "data_filter"|"tar_filter"): tar_.extraction_filter = ...`)
        # dominating `.extractall()` / `.extract()` within the same scope, while failing closed on
        # non-callable/unsafe filters, aliases/escapes, closure/lambda captures, dunder attribute
        # mutation, tuple-unpacking resets, suppressing `with` blocks, conditional/loop/try/match
        # resets, rebinding, `del`/`setattr`, global/nonlocal mutation, monkeypatched `tarfile`,
        # shadowed `tarfile`/`getattr`/`hasattr`, or wildcard imports.
        _untrackable_flags: set[str] = set(extra_non_tar_names or set())
        if is_module_scope:
            _untrackable_flags.update(tar_global_mutated)
        for _st_g in scope_stmts:
            if isinstance(_st_g, (ast.Global, ast.Nonlocal)):
                _untrackable_flags.update(_st_g.names)

        # Any variable referenced anywhere inside a nested def/class/lambda is untrackable for
        # this scope (closures can mutate `t.extraction_filter` without `nonlocal`/`global`).
        for _st_n in scope_stmts:
            if isinstance(_st_n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                for _sub_n in ast.walk(_st_n):
                    if isinstance(_sub_n, ast.Name):
                        _untrackable_flags.add(_sub_n.id)
        for _expr_n in _collect_expr_nodes_in_scope(stmts):
            if isinstance(_expr_n, ast.Lambda):
                for _sub_n in ast.walk(_expr_n.body):
                    if isinstance(_sub_n, ast.Name):
                        _untrackable_flags.add(_sub_n.id)
            elif isinstance(_expr_n, ast.GeneratorExp):
                # A GeneratorExp's element, filters, and inner loops execute lazily when consumed,
                # so any walrus rebinding or `extraction_filter` mutation inside them can fire at
                # an arbitrary later point in this scope (even after a later safe assignment).
                _lazy_parts: list[ast.AST] = [_expr_n.elt]
                for _gi, _gen in enumerate(_expr_n.generators):
                    if _gi > 0:
                        _lazy_parts.append(_gen.iter)
                    _lazy_parts.append(_gen.target)
                    _lazy_parts.extend(_gen.ifs)
                for _lp in _lazy_parts:
                    for _sub_n in ast.walk(_lp):
                        if isinstance(_sub_n, ast.NamedExpr) and isinstance(_sub_n.target, ast.Name):
                            _untrackable_flags.add(_sub_n.target.id)
                        elif (
                            isinstance(_sub_n, ast.Attribute)
                            and _sub_n.attr == "extraction_filter"
                            and isinstance(_sub_n.ctx, (ast.Store, ast.Del))
                            and isinstance(_sub_n.value, ast.Name)
                        ):
                            _untrackable_flags.add(_sub_n.value.id)
        _untrackable_pep706: set[str] = set(_untrackable_flags)

        # A handle variable can only be tracked as an unaliased TarFile if every binding to it in
        # this scope is a single-target fresh `tarfile.open(...)` / `TarFile(...)` creation (never
        # an alias `t2 = t`, multi-target `t1 = t2 = tarfile.open(...)`, walrus `t2 = (t1 := ...)`,
        # helper return, or non-tar binding).
        def _is_fresh_tar_open_expr(rhs: ast.expr) -> bool:
            if _is_tar_open_expr(rhs, eff_mod, eff_fn):
                return True
            if isinstance(rhs, ast.IfExp):
                return _is_fresh_tar_open_expr(rhs.body) and _is_fresh_tar_open_expr(rhs.orelse)
            return False

        _multi_or_walrus_bound: set[str] = set()
        for _st_a in scope_stmts:
            if isinstance(_st_a, ast.Assign) and len(_st_a.targets) > 1:
                for _t_a in _st_a.targets:
                    _multi_or_walrus_bound.update(_target_store_names(_t_a))
        for _expr_w in _collect_expr_nodes_in_scope(stmts):
            if isinstance(_expr_w, ast.NamedExpr) and isinstance(_expr_w.target, ast.Name):
                _multi_or_walrus_bound.add(_expr_w.target.id)
        for _nm_b in local_all_bound:
            if (
                _nm_b in local_non_tar_vars
                or _nm_b in _multi_or_walrus_bound
                or _nm_b not in cand_by_name
                or not all(_is_fresh_tar_open_expr(_r) for _r in cand_by_name[_nm_b])
            ):
                _untrackable_pep706.add(_nm_b)

        # Any variable loaded outside a strict allowlist of direct TarFile attribute accesses
        # (e.g., aliased `a = t`, stored in `L = [t]`, passed to `fn(t)`/`setattr(t, ...)`,
        # bound-method escape `t.extractall.__self__`, or accessed via `t.__dict__` / `t.__setattr__`)
        # is untrackable for this scope. Bound-method attributes are ONLY allowed when directly invoked
        # as the `.func` of an `ast.Call` so `t.extractall.__self__` cannot escape the handle.
        _safe_tar_data_attrs = frozenset({"extraction_filter", "members", "name", "mode"})
        _safe_tar_call_attrs = frozenset(
            {"extractall", "extract", "getmembers", "getnames", "getmember", "close", "next", "extractfile"}
        )
        _scope_exprs = _collect_expr_nodes_in_scope(stmts)
        _direct_call_func_ids: set[int] = {
            id(_en.func) for _en in _scope_exprs if isinstance(_en, ast.Call) and isinstance(_en.func, ast.Attribute)
        }
        _safe_attr_value_ids: set[int] = set()
        for _expr_n in _scope_exprs:
            if isinstance(_expr_n, ast.Attribute) and isinstance(_expr_n.value, ast.Name):
                if _expr_n.attr in _safe_tar_data_attrs or (
                    _expr_n.attr in _safe_tar_call_attrs and id(_expr_n) in _direct_call_func_ids
                ):
                    _safe_attr_value_ids.add(id(_expr_n.value))
                else:
                    _untrackable_pep706.add(_expr_n.value.id)
        for _expr_n in _scope_exprs:
            if (
                isinstance(_expr_n, ast.Name)
                and isinstance(_expr_n.ctx, ast.Load)
                and id(_expr_n) not in _safe_attr_value_ids
            ):
                _untrackable_pep706.add(_expr_n.id)

        def _is_safe_pep706_rhs(rhs: ast.expr | None) -> bool:
            # Note: 3-arg `getattr(tarfile, "data_filter"|"tar_filter", <fallback>)` is the
            # official PEP 706 Python 3.11.0-3.11.3 compatibility shim (e.g. pypa/cibuildwheel):
            # on PEP 706 interpreters (3.11.4+/3.12+) the attribute always exists (assuming
            # `not tarfile_filter_attrs_mutated`), and on pre-PEP-706 interpreters `extractall`
            # ignores `extraction_filter` altogether.
            if rhs is None or tarfile_filter_attrs_mutated:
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
                and (len(rhs.args) == 2 or not any(isinstance(n, ast.NamedExpr) for n in ast.walk(rhs.args[2])))
            ):
                return True
            return False

        def _is_pep706_hasattr_test(test: ast.expr) -> bool:
            return (
                not tarfile_filter_attrs_mutated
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

        def _branch_safe_extract_receivers(branch_stmts: list[ast.stmt]) -> set[str]:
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
                            ) or _is_safe_pep706_rhs(kw.value):
                                recvs.add(en.func.value.id)
                                break
            return recvs

        def _mark_fallback_extract_calls(branch_stmts: list[ast.stmt], safe_recvs: set[str]) -> None:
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
                    pep706_filtered_extract_call_ids.add(id(en))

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
            for inner in ast.walk(tgt):
                if isinstance(inner, ast.Attribute) and inner.attr == "extraction_filter" and isinstance(inner.value, ast.Name):
                    cur.discard(inner.value.id)
                elif isinstance(inner, ast.Name) and isinstance(inner.ctx, (ast.Store, ast.Del)):
                    cur.discard(inner.id)

        def _eval_pep706_expr(
            node: ast.AST,
            cur: set[str],
            comp_shadowed: frozenset[str],
            flags: set[str] | None = None,
        ) -> None:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                return
            if isinstance(node, ast.Lambda):
                for d in node.args.defaults:
                    _eval_pep706_expr(d, cur, comp_shadowed, flags)
                for d in node.args.kw_defaults:
                    if d is not None:
                        _eval_pep706_expr(d, cur, comp_shadowed, flags)
                return
            if isinstance(node, ast.GeneratorExp):
                # Only the outermost generator's iter expression is evaluated eagerly; the element
                # expression runs lazily later (after `extraction_filter` could be reset), while any
                # walrus or attribute-store inside it still mutates enclosing scope when consumed.
                if node.generators:
                    _eval_pep706_expr(node.generators[0].iter, cur, comp_shadowed, flags)
                for sn in ast.walk(node):
                    if isinstance(sn, ast.NamedExpr) and isinstance(sn.target, ast.Name):
                        cur.discard(sn.target.id)
                        if flags is not None:
                            flags.discard(sn.target.id)
                    elif isinstance(sn, ast.Attribute) and sn.attr == "extraction_filter" and isinstance(sn.ctx, (ast.Store, ast.Del)) and isinstance(sn.value, ast.Name):
                        cur.discard(sn.value.id)
                return
            if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp)):
                cur_sh = set(comp_shadowed)
                for gen in node.generators:
                    _eval_pep706_expr(gen.iter, cur, frozenset(cur_sh), flags)
                    _invalidate_attr_store_targets(gen.target, cur)
                    t_names = _target_store_names(gen.target)
                    cur_sh.update(t_names)
                    for if_e in gen.ifs:
                        _eval_pep706_expr(if_e, cur, frozenset(cur_sh), flags)
                if isinstance(node, ast.DictComp):
                    _eval_pep706_expr(node.key, cur, frozenset(cur_sh), flags)
                    _eval_pep706_expr(node.value, cur, frozenset(cur_sh), flags)
                else:
                    _eval_pep706_expr(node.elt, cur, frozenset(cur_sh), flags)
                return
            if isinstance(node, ast.NamedExpr):
                _eval_pep706_expr(node.value, cur, comp_shadowed, flags)
                if isinstance(node.target, ast.Name):
                    cur.discard(node.target.id)
                    if flags is not None:
                        flags.discard(node.target.id)
                return
            if isinstance(node, ast.Call):
                _eval_pep706_expr(node.func, cur, comp_shadowed, flags)
                for a in node.args:
                    _eval_pep706_expr(a, cur, comp_shadowed, flags)
                for kw in node.keywords:
                    _eval_pep706_expr(kw.value, cur, comp_shadowed, flags)
                if (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("extractall", "extract")
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in cur
                    and node.func.value.id not in comp_shadowed
                ):
                    pep706_filtered_extract_call_ids.add(id(node))
                return
            for ch in ast.iter_child_nodes(node):
                _eval_pep706_expr(ch, cur, comp_shadowed, flags)

        def _walk_pep706_stmts(
            stmt_list: list[ast.stmt],
            cur: set[str],
            hasattr_flags: set[str] | None = None,
        ) -> set[str]:
            cur = set(cur) - _untrackable_pep706
            flags: set[str] = set(hasattr_flags or set()) - _untrackable_flags
            for st in stmt_list:
                if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for dec in st.decorator_list:
                        _eval_pep706_expr(dec, cur, frozenset(), flags)
                    for d in st.args.defaults:
                        _eval_pep706_expr(d, cur, frozenset(), flags)
                    for d in st.args.kw_defaults:
                        if d is not None:
                            _eval_pep706_expr(d, cur, frozenset(), flags)
                    cur.discard(st.name)
                    flags.discard(st.name)
                    continue
                if isinstance(st, ast.ClassDef):
                    for dec in st.decorator_list:
                        _eval_pep706_expr(dec, cur, frozenset(), flags)
                    for b in st.bases:
                        _eval_pep706_expr(b, cur, frozenset(), flags)
                    for kw in st.keywords:
                        _eval_pep706_expr(kw.value, cur, frozenset(), flags)
                    cur.discard(st.name)
                    flags.discard(st.name)
                    continue
                if isinstance(st, ast.Assign):
                    _eval_pep706_expr(st.value, cur, frozenset(), flags)
                    safe_rhs = _is_safe_pep706_rhs(st.value)
                    is_hasattr_rhs = _is_pep706_hasattr_test(st.value)
                    for tgt in st.targets:
                        if (
                            isinstance(tgt, ast.Attribute)
                            and tgt.attr == "extraction_filter"
                            and isinstance(tgt.value, ast.Name)
                        ):
                            if (
                                safe_rhs
                                and tgt.value.id in local_all_bound
                                and tgt.value.id not in _untrackable_pep706
                            ):
                                cur.add(tgt.value.id)
                            else:
                                cur.discard(tgt.value.id)
                        elif (
                            isinstance(tgt, ast.Name)
                            and is_hasattr_rhs
                            and tgt.id in local_all_bound
                            and tgt.id not in _untrackable_flags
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
                        _eval_pep706_expr(st.value, cur, frozenset(), flags)
                    if (
                        isinstance(st.target, ast.Attribute)
                        and st.target.attr == "extraction_filter"
                        and isinstance(st.target.value, ast.Name)
                    ):
                        if (
                            st.value is not None
                            and _is_safe_pep706_rhs(st.value)
                            and st.target.value.id in local_all_bound
                            and st.target.value.id not in _untrackable_pep706
                        ):
                            cur.add(st.target.value.id)
                        else:
                            cur.discard(st.target.value.id)
                    elif (
                        isinstance(st.target, ast.Name)
                        and st.value is not None
                        and _is_pep706_hasattr_test(st.value)
                        and st.target.id in local_all_bound
                        and st.target.id not in _untrackable_flags
                    ):
                        cur.discard(st.target.id)
                        flags.add(st.target.id)
                    else:
                        _invalidate_attr_store_targets(st.target, cur)
                        for nm in _target_store_names(st.target):
                            flags.discard(nm)
                    continue
                if isinstance(st, ast.AugAssign):
                    _eval_pep706_expr(st.value, cur, frozenset(), flags)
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
                        _eval_pep706_expr(wi.context_expr, cur, frozenset(), flags)
                        if wi.optional_vars is not None:
                            _invalidate_attr_store_targets(wi.optional_vars, cur)
                            for nm in _target_store_names(wi.optional_vars):
                                flags.discard(nm)
                    pre_with = set(cur)
                    body_inv = _collect_invalidated_vars(st.body)
                    body_out = _walk_pep706_stmts(st.body, set(cur), flags)
                    # A suppressing context manager (e.g. `with suppress(Exception):`) may abort
                    # before reaching a safe assignment OR after resetting to an unsafe filter before
                    # reaching a later restore, so subtract `body_inv` on exit.
                    cur = (pre_with & body_out) - body_inv
                    flags -= body_inv
                    continue
                if isinstance(st, ast.If):
                    _eval_pep706_expr(st.test, cur, frozenset(), flags)
                    b_out = _walk_pep706_stmts(st.body, set(cur), flags)
                    e_out = _walk_pep706_stmts(st.orelse, set(cur), flags)
                    test_is_hasattr = _is_pep706_hasattr_test(st.test) or (
                        isinstance(st.test, ast.Name) and st.test.id in flags
                    )
                    neg_test_is_hasattr = (
                        isinstance(st.test, ast.UnaryOp)
                        and isinstance(st.test.op, ast.Not)
                        and (
                            _is_pep706_hasattr_test(st.test.operand)
                            or (isinstance(st.test.operand, ast.Name) and st.test.operand.id in flags)
                        )
                    )
                    # Legacy pre-PEP-706 fallback branch (matched on the exact same receiver handle):
                    # `if hasattr(tarfile, "data_filter"): tar.extractall(..., filter="data") else: tar.extractall(...)`
                    if test_is_hasattr and st.orelse:
                        _mark_fallback_extract_calls(st.orelse, _branch_safe_extract_receivers(st.body))
                    elif neg_test_is_hasattr and st.orelse:
                        _mark_fallback_extract_calls(st.body, _branch_safe_extract_receivers(st.orelse))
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
                        and _is_safe_pep706_rhs(st.body[0].value)
                    ):
                        cur = b_out
                    else:
                        cur = b_out & e_out
                    flags -= _collect_invalidated_vars(st.body + st.orelse)
                    continue
                if isinstance(st, (ast.For, ast.AsyncFor)):
                    _eval_pep706_expr(st.iter, cur, frozenset(), flags)
                    loop_inv = _collect_invalidated_vars(st.body) | set(_target_store_names(st.target))
                    for inner in ast.walk(st.target):
                        if isinstance(inner, ast.Attribute) and inner.attr == "extraction_filter" and isinstance(inner.value, ast.Name):
                            loop_inv.add(inner.value.id)
                    loop_in = cur - loop_inv
                    loop_flags = flags - loop_inv
                    _walk_pep706_stmts(st.body, set(loop_in), loop_flags)
                    if st.orelse:
                        e_out = _walk_pep706_stmts(st.orelse, set(loop_in), loop_flags)
                        cur = loop_in & e_out
                    else:
                        cur = loop_in
                    flags = loop_flags - _collect_invalidated_vars(st.orelse)
                    continue
                if isinstance(st, ast.While):
                    loop_inv = _collect_invalidated_vars(st.body) | _collect_invalidated_vars([ast.Expr(st.test)])
                    loop_in = cur - loop_inv
                    loop_flags = flags - loop_inv
                    _eval_pep706_expr(st.test, set(loop_in), frozenset(), set(loop_flags))
                    _walk_pep706_stmts(st.body, set(loop_in), loop_flags)
                    if st.orelse:
                        e_out = _walk_pep706_stmts(st.orelse, set(loop_in), loop_flags)
                        cur = loop_in & e_out
                    else:
                        cur = loop_in
                    flags = loop_flags - _collect_invalidated_vars(st.orelse)
                    continue
                if isinstance(st, _try_types):
                    pre_try = set(cur)
                    body_inv = _collect_invalidated_vars(st.body)
                    t_out = _walk_pep706_stmts(st.body, set(pre_try), flags)
                    _walk_pep706_stmts(st.orelse, set(t_out), flags - body_inv)
                    h_base = pre_try - body_inv
                    h_flags_base = flags - body_inv
                    is_try_star = hasattr(ast, "TryStar") and isinstance(st, ast.TryStar)
                    cum_type_inv: set[str] = set()
                    for h in st.handlers:
                        h_in = h_base - cum_type_inv
                        h_flags_in = h_flags_base - cum_type_inv
                        if h.type is not None:
                            _eval_pep706_expr(h.type, h_in, frozenset(), h_flags_in)
                            cum_type_inv |= _collect_invalidated_vars([ast.Expr(h.type)])
                        if h.name:
                            h_in.discard(h.name)
                            h_flags_in.discard(h.name)
                        _walk_pep706_stmts(h.body, h_in, h_flags_in)
                        if is_try_star:
                            if h.name:
                                cum_type_inv.add(h.name)
                            cum_type_inv |= _collect_invalidated_vars(h.body)
                    all_inv = body_inv | cum_type_inv | _collect_invalidated_vars([s for h in st.handlers for s in h.body] + st.orelse)
                    after_try = pre_try - all_inv
                    flags -= all_inv
                    cur = _walk_pep706_stmts(st.finalbody, after_try, flags) if st.finalbody else after_try
                    flags -= _collect_invalidated_vars(st.finalbody)
                    continue
                if hasattr(st, "cases"):
                    _eval_pep706_expr(st.subject, cur, frozenset(), flags)
                    branch_outs: list[set[str]] = [set(cur)]
                    pat_captured: set[str] = set()
                    cum_guard_inv: set[str] = set()
                    for mc in getattr(st, "cases", []):
                        c_in = set(cur) - cum_guard_inv - pat_captured
                        c_flags = set(flags) - cum_guard_inv - pat_captured
                        for pat_node in ast.walk(mc.pattern):
                            for pat_attr in ("name", "rest"):
                                pv = getattr(pat_node, pat_attr, None)
                                if isinstance(pv, str) and type(pat_node).__name__ in ("MatchAs", "MatchStar", "MatchMapping"):
                                    pat_captured.add(pv)
                                    c_in.discard(pv)
                                    c_flags.discard(pv)
                        if mc.guard is not None:
                            _eval_pep706_expr(mc.guard, c_in, frozenset(), c_flags)
                            cum_guard_inv |= _collect_invalidated_vars([ast.Expr(mc.guard)])
                        branch_outs.append(_walk_pep706_stmts(mc.body, c_in, c_flags))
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
                for ch in ast.iter_child_nodes(st):
                    _eval_pep706_expr(ch, cur, frozenset(), flags)
            return cur

        _walk_pep706_stmts(stmts, set())

        # Class-body bindings are NOT visible to nested functions/methods in Python scope rules.
        child_enc_mod = enc_mod_aliases if is_class_scope else eff_mod
        child_enc_fn = enc_fn_aliases if is_class_scope else eff_fn
        child_enc_tar = enc_tar_vars if is_class_scope else pure_tar
        child_enc_filters = _enc_filters if is_class_scope else eff_filters
        child_enc_sh_builtins = _enc_sh_builtins if is_class_scope else eff_sh_builtins

        for st in scope_stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Scan header expressions in outer scope, then recurse into nested function body
                for dec in st.decorator_list:
                    _scan_exprs_for_extract(dec, frozenset())
                for d in st.args.defaults:
                    _scan_exprs_for_extract(d, frozenset())
                for d in st.args.kw_defaults:
                    if d is not None:
                        _scan_exprs_for_extract(d, frozenset())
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
                for nested_n in ast.walk(st):
                    if nested_n is not st and isinstance(nested_n, ast.Nonlocal):
                        child_nonlocal_mut.update(nested_n.names)
                _analyze_tarfile_extract_scope(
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
                    _scan_exprs_for_extract(dec, frozenset())
                for b in st.bases:
                    _scan_exprs_for_extract(b, frozenset())
                for kw in st.keywords:
                    _scan_exprs_for_extract(kw.value, frozenset())
                _analyze_tarfile_extract_scope(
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
                for child in ast.iter_child_nodes(st):
                    if isinstance(child, (ast.stmt, ast.ExceptHandler)) or type(child).__name__ == "match_case":
                        continue
                    _scan_exprs_for_extract(child, frozenset())

    _analyze_tarfile_extract_scope(tree.body, set(), set(), set(), set(), is_module_scope=True)

    for st in tree.body:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
            module_func_def_names.add(st.name)

    # Track module-scope safe YAML loader aliases and SafeLoader subclasses jointly in a
    # fixed-point convergence loop so:
    # - `SafeLoader = yaml.Loader; class L(SafeLoader): pass` NEVER propagates safety, AND
    # - arbitrarily long safe alias chains `A = yaml.SafeLoader; B = A; ...; F = E` converge.
    global_mutated_names: set[str] = set()
    for fd in func_defs:
        for sub in _iter_func_body_nodes(fd.body):
            if isinstance(sub, ast.Global):
                global_mutated_names.update(sub.names)

    def _is_safe_base(kind: str, root: str | None, bname: str, known_safe: set[str]) -> bool:
        if kind == "attr":
            if _is_attr_monkeypatched(root, bname):
                return False
            if root is not None and root in local_class_names:
                return False
            return bname in base_safe_yaml_loaders and (root is None or root in yaml_module_aliases)
        return bname in known_safe

    seed_safe = set(safe_yaml_loaders) - module_unsafe_names - global_mutated_names - module_func_def_names
    alias_safe: set[str] = set()
    subclass_safe: set[str] = set()
    unsafe_alias_names: set[str] = set(module_unsafe_names) | global_mutated_names | module_func_def_names
    max_fp_iters = max(8, len(module_assign_nodes) + len(class_bases) + 2)
    for _ in range(max_fp_iters):
        known = (seed_safe - unsafe_alias_names) | alias_safe | subclass_safe
        next_safe: set[str] = set()
        next_unsafe: set[str] = set(module_unsafe_names) | global_mutated_names | module_func_def_names
        for anode in module_assign_nodes:
            if isinstance(anode, ast.Assign):
                if all(isinstance(t, ast.Name) for t in anode.targets) and _is_safe_loader_value(anode.value, known):
                    for tgt in anode.targets:
                        if isinstance(tgt, ast.Name):
                            next_safe.add(tgt.id)
                else:
                    for tgt in anode.targets:
                        for inner in ast.walk(tgt):
                            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                                next_unsafe.add(inner.id)
            elif isinstance(anode, ast.AnnAssign):
                if (
                    isinstance(anode.target, ast.Name)
                    and anode.value is not None
                    and _is_safe_loader_value(anode.value, known)
                ):
                    next_safe.add(anode.target.id)
                elif anode.value is not None:
                    for inner in ast.walk(anode.target):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                            next_unsafe.add(inner.id)
        next_safe -= next_unsafe
        known_for_classes = (seed_safe - next_unsafe) | next_safe | subclass_safe
        next_sub: set[str] = set()
        for cname, bspecs in class_bases:
            if any(_is_safe_base(k, rt, bn, known_for_classes) for k, rt, bn in bspecs):
                next_sub.add(cname)
            else:
                next_unsafe.add(cname)
        next_sub -= next_unsafe
        if next_safe == alias_safe and next_sub == subclass_safe and next_unsafe == unsafe_alias_names:
            break
        alias_safe = next_safe
        subclass_safe = next_sub
        unsafe_alias_names = next_unsafe
    # Keep non-func unsafe bindings (imports, classes, assigns, global mutations) for disqualifying
    # shadowed helpers, while adding `module_func_def_names` only to `module_unsafe_names` so
    # `def SafeLoader(...)` cannot be passed as Loader=SafeLoader.
    unsafe_top_level_funcs: set[str] = set(module_unsafe_names) | global_mutated_names
    module_unsafe_names.update(unsafe_alias_names)
    safe_yaml_loaders = (seed_safe - module_unsafe_names) | alias_safe | subclass_safe

    # Track top-level helper functions whose every return path provably returns a SafeLoader/BaseLoader
    # (e.g. SkyPilot's `def _get_safe_loader()`). Disqualify any function name rebound/shadowed anywhere
    # at module scope (including inside module-level `if`/`try`), via `global`, via imports/classes, or
    # redefined non-top-level.
    for anode in module_assign_nodes:
        targets = anode.targets if isinstance(anode, ast.Assign) else [anode.target]
        for tgt in targets:
            for inner in ast.walk(tgt):
                if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                    unsafe_top_level_funcs.add(inner.id)
    rebound_top_level_names: set[str] = set(unsafe_top_level_funcs) | safe_yaml_loaders
    top_level_fdef_ids: set[int] = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.FunctionDef):
            top_level_fdef_ids.add(id(stmt))
            if _func_returns_only_safe_yaml_loader(stmt):
                safe_yaml_loader_funcs.add(stmt.name)
            else:
                unsafe_top_level_funcs.add(stmt.name)
        elif isinstance(stmt, ast.AsyncFunctionDef):
            top_level_fdef_ids.add(id(stmt))
            unsafe_top_level_funcs.add(stmt.name)
            rebound_top_level_names.add(stmt.name)
        elif isinstance(stmt, ast.ClassDef):
            unsafe_top_level_funcs.add(stmt.name)
            rebound_top_level_names.add(stmt.name)
    for fd in func_defs:
        if id(fd) not in top_level_fdef_ids:
            unsafe_top_level_funcs.add(fd.name)
            rebound_top_level_names.add(fd.name)
    safe_yaml_loader_funcs -= unsafe_top_level_funcs

    # Track same-file provably always-raising functions/methods so an unreachable bare `raise`
    # written immediately after calling one (mypy NoReturn narrowing idiom, e.g. SQLMesh
    # `ParsetimeAdapter._raise_parsetime_adapter_call_error(...)`) is not flagged as a runtime bug.
    always_raising_top_funcs: set[str] = set()
    top_func_def_counts: dict[str, int] = {}
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            top_func_def_counts[stmt.name] = top_func_def_counts.get(stmt.name, 0) + 1
    for stmt in tree.body:
        if (
            isinstance(stmt, ast.FunctionDef)
            and not stmt.decorator_list
            and top_func_def_counts.get(stmt.name) == 1
            and stmt.name not in rebound_top_level_names
            and not _contains_yield_in_frame(stmt)
            and _always_raises(stmt.body)
        ):
            always_raising_top_funcs.add(stmt.name)

    # Track per-class always-raising methods, disqualifying any method name that is overridden
    # non-raising on another class in the file, conditionally/multiply defined, mutated on an
    # attribute, async, generator, or decorated with anything other than unshadowed @staticmethod/@classmethod.
    shadowed_builtin_decs: set[str] = set()
    for n_any in ast.walk(tree):
        if isinstance(n_any, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if n_any.name in ("staticmethod", "classmethod"):
                shadowed_builtin_decs.add(n_any.name)
            if isinstance(n_any, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for a in n_any.args.posonlyargs + n_any.args.args + n_any.args.kwonlyargs:
                    if a.arg in ("staticmethod", "classmethod"):
                        shadowed_builtin_decs.add(a.arg)
        elif isinstance(n_any, ast.Name) and isinstance(n_any.ctx, ast.Store) and n_any.id in ("staticmethod", "classmethod"):
            shadowed_builtin_decs.add(n_any.id)
        elif isinstance(n_any, ast.ExceptHandler) and n_any.name in ("staticmethod", "classmethod"):
            shadowed_builtin_decs.add(n_any.name)
        elif hasattr(ast, "MatchAs") and isinstance(n_any, ast.MatchAs) and n_any.name in ("staticmethod", "classmethod"):
            shadowed_builtin_decs.add(n_any.name)
        elif hasattr(ast, "MatchStar") and isinstance(n_any, ast.MatchStar) and n_any.name in ("staticmethod", "classmethod"):
            shadowed_builtin_decs.add(n_any.name)
        elif hasattr(ast, "MatchMapping") and isinstance(n_any, ast.MatchMapping) and n_any.rest in ("staticmethod", "classmethod"):
            shadowed_builtin_decs.add(n_any.rest)
        elif isinstance(n_any, (ast.Import, ast.ImportFrom)):
            for alias in n_any.names:
                bound = alias.asname or alias.name.split(".", 1)[0]
                if bound in ("staticmethod", "classmethod"):
                    shadowed_builtin_decs.add(bound)

    def _collect_cls_body_stmts(stmts: list[ast.stmt], *, direct: bool = True):
        for st in stmts:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                yield st, direct
                continue
            yield st, direct
            if isinstance(st, ast.If):
                yield from _collect_cls_body_stmts(st.body, direct=False)
                yield from _collect_cls_body_stmts(st.orelse, direct=False)
            elif isinstance(st, _try_types):
                yield from _collect_cls_body_stmts(st.body, direct=False)
                for h in st.handlers:
                    yield from _collect_cls_body_stmts(h.body, direct=False)
                yield from _collect_cls_body_stmts(st.orelse, direct=False)
                yield from _collect_cls_body_stmts(st.finalbody, direct=False)
            elif isinstance(st, (ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)):
                yield from _collect_cls_body_stmts(st.body, direct=False)
                orelse = getattr(st, "orelse", None)
                if orelse:
                    yield from _collect_cls_body_stmts(orelse, direct=False)
            elif hasattr(st, "cases"):
                for mc in getattr(st, "cases", []):
                    yield from _collect_cls_body_stmts(mc.body, direct=False)

    non_raising_class_method_names: set[str] = set()
    mutated_attr_names: set[str] = {attr for _, attr in monkeypatched_yaml_attrs}
    cls_candidate_methods: dict[int, set[str]] = {}
    for node_cls in ast.walk(tree):
        if isinstance(node_cls, ast.ClassDef):
            m_counts: dict[str, int] = {}
            cls_assigned: set[str] = set()
            for st, is_direct in _collect_cls_body_stmts(node_cls.body, direct=True):
                if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    m_counts[st.name] = m_counts.get(st.name, 0) + 1
                    if not is_direct:
                        non_raising_class_method_names.add(st.name)
                elif isinstance(st, ast.ClassDef):
                    cls_assigned.add(st.name)
                elif isinstance(st, ast.Assign):
                    for t in st.targets:
                        for inner in ast.walk(t):
                            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                                cls_assigned.add(inner.id)
                elif isinstance(st, (ast.AnnAssign, ast.AugAssign)):
                    for inner in ast.walk(st.target):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                            cls_assigned.add(inner.id)
                elif isinstance(st, (ast.Import, ast.ImportFrom)):
                    for alias in st.names:
                        cls_assigned.add(alias.asname or alias.name.split(".", 1)[0])
            cand: set[str] = set()
            for st in node_cls.body:
                if isinstance(st, ast.AsyncFunctionDef):
                    non_raising_class_method_names.add(st.name)
                elif isinstance(st, ast.FunctionDef):
                    allowed_decs = all(
                        isinstance(d, ast.Name)
                        and d.id in ("staticmethod", "classmethod")
                        and d.id not in shadowed_builtin_decs
                        for d in st.decorator_list
                    )
                    is_gen = _contains_yield_in_frame(st)
                    if (
                        allowed_decs
                        and not is_gen
                        and m_counts.get(st.name) == 1
                        and st.name not in cls_assigned
                        and st.name not in mutated_attr_names
                        and _always_raises(st.body)
                    ):
                        cand.add(st.name)
                    else:
                        non_raising_class_method_names.add(st.name)
            non_raising_class_method_names.update(cls_assigned)
            cls_candidate_methods[id(node_cls)] = cand
    cls_always_raising_methods: dict[int, set[str]] = {
        cid: names - non_raising_class_method_names for cid, names in cls_candidate_methods.items()
    }

    unreachable_bare_raise_lines: set[int] = set()

    def _collect_local_bound_and_reassigned(fdef: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[set[str], set[str]]:
        params = {a.arg for a in fdef.args.posonlyargs + fdef.args.args + fdef.args.kwonlyargs}
        if fdef.args.vararg is not None:
            params.add(fdef.args.vararg.arg)
        if fdef.args.kwarg is not None:
            params.add(fdef.args.kwarg.arg)
        reassigned: set[str] = set()
        for sub in _iter_func_body_nodes(fdef.body, yield_nested_defs=True):
            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                reassigned.add(sub.name)
            elif isinstance(sub, ast.Assign):
                for t in sub.targets:
                    for inner in ast.walk(t):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                            reassigned.add(inner.id)
            elif isinstance(sub, (ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
                for inner in ast.walk(sub.target):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                        reassigned.add(inner.id)
            elif isinstance(sub, (ast.For, ast.AsyncFor)):
                for inner in ast.walk(sub.target):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                        reassigned.add(inner.id)
            elif isinstance(sub, (ast.With, ast.AsyncWith)):
                for item in sub.items:
                    if item.optional_vars is not None:
                        for inner in ast.walk(item.optional_vars):
                            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                                reassigned.add(inner.id)
            elif isinstance(sub, ast.ExceptHandler) and sub.name:
                reassigned.add(sub.name)
            elif hasattr(ast, "MatchAs") and isinstance(sub, ast.MatchAs) and sub.name:
                reassigned.add(sub.name)
            elif hasattr(ast, "MatchStar") and isinstance(sub, ast.MatchStar) and sub.name:
                reassigned.add(sub.name)
            elif hasattr(ast, "MatchMapping") and isinstance(sub, ast.MatchMapping) and sub.rest:
                reassigned.add(sub.rest)
            elif isinstance(sub, ast.ImportFrom):
                for alias in sub.names:
                    reassigned.add(alias.asname or alias.name)
            elif isinstance(sub, ast.Import):
                for alias in sub.names:
                    reassigned.add(alias.asname or alias.name.split(".", 1)[0])
        return params | reassigned, reassigned

    def _walk_stmts_for_unreachable_raise(
        stmts: list[ast.stmt],
        local_bound: set[str],
        reassigned: set[str],
        enclosing_cls: ast.ClassDef | None,
        first_param: str | None,
    ) -> None:
        cls_methods = cls_always_raising_methods.get(id(enclosing_cls), set()) if enclosing_cls is not None else set()
        for idx, st in enumerate(stmts):
            if (
                isinstance(st, ast.Raise)
                and st.exc is None
                and idx > 0
                and isinstance(stmts[idx - 1], ast.Expr)
                and isinstance(stmts[idx - 1].value, ast.Call)
            ):
                call_fn = stmts[idx - 1].value.func
                if (
                    isinstance(call_fn, ast.Name)
                    and call_fn.id in always_raising_top_funcs
                    and call_fn.id not in local_bound
                ):
                    unreachable_bare_raise_lines.add(st.lineno)
                elif (
                    enclosing_cls is not None
                    and isinstance(call_fn, ast.Attribute)
                    and isinstance(call_fn.value, ast.Name)
                    and call_fn.attr in cls_methods
                ):
                    recv = call_fn.value.id
                    if (first_param is not None and recv == first_param and first_param not in reassigned) or (
                        recv == enclosing_cls.name and recv not in local_bound
                    ):
                        unreachable_bare_raise_lines.add(st.lineno)
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_bound, fn_reassigned = _collect_local_bound_and_reassigned(st)
                # Fail closed for nested functions: do not inherit enclosing method's `self`/`cls` receiver.
                _walk_stmts_for_unreachable_raise(
                    st.body,
                    local_bound | fn_bound,
                    fn_reassigned,
                    None,
                    None,
                )
            elif isinstance(st, ast.ClassDef):
                for cst in st.body:
                    if isinstance(cst, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        fn_bound, fn_reassigned = _collect_local_bound_and_reassigned(cst)
                        pos_args = cst.args.posonlyargs + cst.args.args
                        is_static = any(isinstance(d, ast.Name) and d.id == "staticmethod" for d in cst.decorator_list)
                        f_param = None if is_static else (pos_args[0].arg if pos_args else None)
                        _walk_stmts_for_unreachable_raise(
                            cst.body,
                            local_bound | fn_bound,
                            fn_reassigned,
                            st,
                            f_param,
                        )
                    else:
                        _walk_stmts_for_unreachable_raise([cst], local_bound, set(), st, None)
            elif isinstance(st, (ast.If, ast.For, ast.AsyncFor, ast.While)):
                _walk_stmts_for_unreachable_raise(st.body, local_bound, reassigned, enclosing_cls, first_param)
                if st.orelse:
                    _walk_stmts_for_unreachable_raise(st.orelse, local_bound, reassigned, enclosing_cls, first_param)
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                _walk_stmts_for_unreachable_raise(st.body, local_bound, reassigned, enclosing_cls, first_param)
            elif isinstance(st, _try_types):
                _walk_stmts_for_unreachable_raise(st.body, local_bound, reassigned, enclosing_cls, first_param)
                for h in st.handlers:
                    _walk_stmts_for_unreachable_raise(h.body, local_bound, reassigned, enclosing_cls, first_param)
                if st.orelse:
                    _walk_stmts_for_unreachable_raise(st.orelse, local_bound, reassigned, enclosing_cls, first_param)
                if st.finalbody:
                    _walk_stmts_for_unreachable_raise(st.finalbody, local_bound, reassigned, enclosing_cls, first_param)
            elif hasattr(st, "cases"):
                for mc in getattr(st, "cases", []):
                    _walk_stmts_for_unreachable_raise(mc.body, local_bound, reassigned, enclosing_cls, first_param)

    _walk_stmts_for_unreachable_raise(tree.body, set(), set(), None, None)

    # Propagate per-scope safe/unsafe local bindings and scoped PyYAML module/direct-load imports across
    # nested functions & lambdas so:
    # - a function-local `loader = yaml.SafeLoader` IS accepted at `yaml.load(s, Loader=loader)`,
    # - a function-local `from sqlmesh.utils import yaml` shadows `"yaml"` only inside that scope,
    # - a function-local `import yaml as y` or `from yaml import load` IS caught inside that scope, AND
    # - a closure/lambda inside `def outer(SafeLoader): return (lambda: yaml.load(s, Loader=SafeLoader))()`
    #   inherits `SafeLoader` as unsafe/shadowed.
    call_scope_safe: dict[int, set[str]] = {}
    call_scope_unsafe: dict[int, set[str]] = {}
    call_scope_yaml_aliases: dict[int, set[str]] = {}
    call_scope_yaml_direct: dict[int, dict[str, str]] = {}
    call_scope_comp_bound: dict[int, set[str]] = {}

    def _walk_func_outer_exprs(
        fdef: ast.FunctionDef | ast.AsyncFunctionDef,
        cur_safe: set[str],
        cur_unsafe: set[str],
        cur_yaml_aliases: set[str],
        cur_yaml_direct: dict[str, str],
        method_enclosing: tuple[set[str], set[str], set[str], dict[str, str]] | None,
    ) -> None:
        for expr in fdef.decorator_list:
            _walk_scope_for_calls(expr, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing)
        for expr in fdef.args.defaults:
            _walk_scope_for_calls(expr, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing)
        for expr in fdef.args.kw_defaults:
            if expr is not None:
                _walk_scope_for_calls(expr, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing)
        if fdef.returns is not None:
            _walk_scope_for_calls(fdef.returns, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing)
        for a in fdef.args.posonlyargs + fdef.args.args + fdef.args.kwonlyargs:
            if a.annotation is not None:
                _walk_scope_for_calls(
                    a.annotation, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing
                )
        if fdef.args.vararg and fdef.args.vararg.annotation is not None:
            _walk_scope_for_calls(
                fdef.args.vararg.annotation, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing
            )
        if fdef.args.kwarg and fdef.args.kwarg.annotation is not None:
            _walk_scope_for_calls(
                fdef.args.kwarg.annotation, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing
            )

    def _walk_scope_for_calls(
        node_cur: ast.AST,
        cur_safe: set[str],
        cur_unsafe: set[str],
        cur_yaml_aliases: set[str],
        cur_yaml_direct: dict[str, str],
        method_enclosing: tuple[set[str], set[str], set[str], dict[str, str]] | None = None,
        cur_comp_bound: set[str] = frozenset(),  # type: ignore[assignment]
    ) -> None:
        if isinstance(node_cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Decorators, default arguments, and annotations execute in the immediate enclosing scope
            # (which IS the class body for methods), whereas the function body skips class scopes.
            _walk_func_outer_exprs(
                node_cur, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing
            )
            if method_enclosing is not None:
                body_safe, body_unsafe, body_yaml_aliases, body_yaml_direct = method_enclosing
            else:
                body_safe, body_unsafe, body_yaml_aliases, body_yaml_direct = (
                    cur_safe,
                    cur_unsafe,
                    cur_yaml_aliases,
                    cur_yaml_direct,
                )

            loc_glob_nonloc: set[str] = set()
            loc_rebound_names: set[str] = set()
            loc_pyyaml_aliases: set[str] = set()
            loc_pyyaml_direct: dict[str, str] = {}
            for sub in _iter_func_body_nodes(node_cur.body, yield_nested_defs=True):
                if isinstance(sub, (ast.Global, ast.Nonlocal)):
                    loc_glob_nonloc.update(sub.names)
                elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    loc_rebound_names.add(sub.name)
                elif isinstance(sub, ast.Assign):
                    for t in sub.targets:
                        for inner in ast.walk(t):
                            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                                loc_rebound_names.add(inner.id)
                elif isinstance(sub, (ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
                    for inner in ast.walk(sub.target):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                            loc_rebound_names.add(inner.id)
                elif isinstance(sub, (ast.For, ast.AsyncFor)):
                    for inner in ast.walk(sub.target):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                            loc_rebound_names.add(inner.id)
                elif isinstance(sub, (ast.With, ast.AsyncWith)):
                    for item in sub.items:
                        if item.optional_vars is not None:
                            for inner in ast.walk(item.optional_vars):
                                if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                                    loc_rebound_names.add(inner.id)
                elif isinstance(sub, ast.ExceptHandler) and sub.name:
                    loc_rebound_names.add(sub.name)
                elif hasattr(ast, "MatchAs") and isinstance(sub, ast.MatchAs) and sub.name:
                    loc_rebound_names.add(sub.name)
                elif hasattr(ast, "MatchStar") and isinstance(sub, ast.MatchStar) and sub.name:
                    loc_rebound_names.add(sub.name)
                elif hasattr(ast, "MatchMapping") and isinstance(sub, ast.MatchMapping) and sub.rest:
                    loc_rebound_names.add(sub.rest)
                elif isinstance(sub, ast.Import):
                    for alias in sub.names:
                        if alias.name == "yaml" or (alias.name == "ruamel.yaml" and alias.asname):
                            loc_pyyaml_aliases.add(alias.asname or alias.name.split(".", 1)[0])
                elif isinstance(sub, ast.ImportFrom):
                    if sub.level == 0 and sub.module in ("yaml", "ruamel.yaml"):
                        for alias in sub.names:
                            if alias.name == "*":
                                loc_pyyaml_direct["load"] = "load"
                                loc_pyyaml_direct["unsafe_load"] = "unsafe_load"
                            elif alias.name in ("load", "unsafe_load"):
                                loc_pyyaml_direct[alias.asname or alias.name] = alias.name
                    elif sub.level == 0 and sub.module == "ruamel":
                        for alias in sub.names:
                            if alias.name == "yaml":
                                loc_pyyaml_aliases.add(alias.asname or alias.name)
            # Disqualify any local name mutated via `nonlocal` in a nested closure AND propagate any
            # `nonlocal`-rebound PyYAML/ruamel imports back to this enclosing function's scope.
            for nested_sub in ast.walk(node_cur):
                if nested_sub is node_cur:
                    continue
                if isinstance(nested_sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    n_nonloc: set[str] = set()
                    n_pyyaml_aliases: set[str] = set()
                    n_pyyaml_direct: dict[str, str] = {}
                    for nsub in _iter_func_body_nodes(nested_sub.body):
                        if isinstance(nsub, ast.Nonlocal):
                            n_nonloc.update(nsub.names)
                        elif isinstance(nsub, ast.Import):
                            for alias in nsub.names:
                                if alias.name == "yaml" or (alias.name == "ruamel.yaml" and alias.asname):
                                    n_pyyaml_aliases.add(alias.asname or alias.name.split(".", 1)[0])
                        elif isinstance(nsub, ast.ImportFrom):
                            if nsub.level == 0 and nsub.module in ("yaml", "ruamel.yaml"):
                                for alias in nsub.names:
                                    if alias.name in ("load", "unsafe_load"):
                                        n_pyyaml_direct[alias.asname or alias.name] = alias.name
                            elif nsub.level == 0 and nsub.module == "ruamel":
                                for alias in nsub.names:
                                    if alias.name == "yaml":
                                        n_pyyaml_aliases.add(alias.asname or alias.name)
                    loc_rebound_names.update(n_nonloc)
                    loc_pyyaml_aliases.update(n_nonloc & n_pyyaml_aliases)
                    for b_nm, b_kind in n_pyyaml_direct.items():
                        if b_nm in n_nonloc:
                            loc_pyyaml_direct[b_nm] = b_kind
            loc_uncond_non_pyyaml: set[str] = set()
            for st in node_cur.body:
                if isinstance(st, ast.ImportFrom) and _is_non_pyyaml_import_from(st):
                    for alias in st.names:
                        bound = alias.asname or alias.name
                        if bound not in loc_glob_nonloc and bound not in loc_rebound_names:
                            loc_uncond_non_pyyaml.add(bound)
                elif isinstance(st, ast.Import):
                    for alias in st.names:
                        if alias.name != "yaml" and not alias.name.startswith(("yaml.", "ruamel.")):
                            bound = alias.asname or alias.name.split(".", 1)[0]
                            if bound not in loc_glob_nonloc and bound not in loc_rebound_names:
                                loc_uncond_non_pyyaml.add(bound)
            child_yaml_aliases = (body_yaml_aliases - loc_uncond_non_pyyaml) | loc_pyyaml_aliases
            child_yaml_direct = {
                k: v for k, v in body_yaml_direct.items() if k not in loc_uncond_non_pyyaml
            }
            child_yaml_direct.update(loc_pyyaml_direct)

            loc_safe, loc_unsafe, _ = _analyze_func_local_loaders(
                node_cur, body_safe, body_unsafe, yaml_aliases=child_yaml_aliases
            )
            child_safe = (body_safe - loc_unsafe) | loc_safe
            child_unsafe = (body_unsafe | loc_unsafe) - loc_safe

            for st in node_cur.body:
                _walk_scope_for_calls(
                    st, child_safe, child_unsafe, child_yaml_aliases, child_yaml_direct, None, cur_comp_bound
                )
            return
        if isinstance(node_cur, ast.ClassDef):
            # Class decorators, bases, and metaclass keywords evaluate in the enclosing scope.
            for expr in node_cur.decorator_list:
                _walk_scope_for_calls(expr, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing)
            for expr in node_cur.bases:
                _walk_scope_for_calls(expr, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing)
            for kw in node_cur.keywords:
                _walk_scope_for_calls(
                    kw.value, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing
                )
            # In Python, class namespace bindings are visible to class-body statements, NOT methods.
            enclosing_for_methods = method_enclosing or (cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct)
            cls_unsafe: set[str] = set()
            cls_pyyaml_aliases: set[str] = set()
            cls_pyyaml_direct: dict[str, str] = {}
            for st, _ in _collect_cls_body_stmts(node_cur.body, direct=True):
                if isinstance(st, ast.Assign):
                    for t in st.targets:
                        for inner in ast.walk(t):
                            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                                cls_unsafe.add(inner.id)
                elif isinstance(st, (ast.AnnAssign, ast.AugAssign)):
                    for inner in ast.walk(st.target):
                        if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                            cls_unsafe.add(inner.id)
                elif isinstance(st, ast.Import):
                    for alias in st.names:
                        if alias.name == "yaml" or (alias.name == "ruamel.yaml" and alias.asname):
                            cls_pyyaml_aliases.add(alias.asname or alias.name.split(".", 1)[0])
                elif isinstance(st, ast.ImportFrom):
                    if st.level == 0 and st.module in ("yaml", "ruamel.yaml"):
                        for alias in st.names:
                            if alias.name == "*":
                                cls_pyyaml_direct["load"] = "load"
                                cls_pyyaml_direct["unsafe_load"] = "unsafe_load"
                            elif alias.name in ("load", "unsafe_load"):
                                cls_pyyaml_direct[alias.asname or alias.name] = alias.name
                    elif st.level == 0 and st.module == "ruamel":
                        for alias in st.names:
                            if alias.name == "yaml":
                                cls_pyyaml_aliases.add(alias.asname or alias.name)
            cls_yaml_aliases = cur_yaml_aliases | cls_pyyaml_aliases
            cls_yaml_direct = {**cur_yaml_direct, **cls_pyyaml_direct}
            for st in node_cur.body:
                _walk_scope_for_calls(
                    st,
                    cur_safe - cls_unsafe,
                    cur_unsafe | cls_unsafe,
                    cls_yaml_aliases,
                    cls_yaml_direct,
                    enclosing_for_methods,
                )
            return
        if isinstance(node_cur, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            comp_unsafe: set[str] = set()
            for gen in node_cur.generators:
                for inner in ast.walk(gen.target):
                    if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                        comp_unsafe.add(inner.id)
            # Fail closed when a comprehension binds a loop variable named `yaml` (could hold PyYAML),
            # and track `comp_bound` so comprehension targets cannot inherit a safe ruamel.yaml exemption.
            comp_yaml_aliases = cur_yaml_aliases | ({"yaml"} & comp_unsafe)
            next_comp_bound = set(cur_comp_bound) | comp_unsafe
            for child in ast.iter_child_nodes(node_cur):
                _walk_scope_for_calls(
                    child,
                    cur_safe - comp_unsafe,
                    cur_unsafe | comp_unsafe,
                    comp_yaml_aliases,
                    cur_yaml_direct,
                    method_enclosing,
                    next_comp_bound,
                )
            return
        if isinstance(node_cur, ast.Lambda):
            for expr in node_cur.args.defaults:
                _walk_scope_for_calls(expr, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing)
            for expr in node_cur.args.kw_defaults:
                if expr is not None:
                    _walk_scope_for_calls(
                        expr, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing
                    )
            lam_params = {
                a.arg for a in node_cur.args.posonlyargs + node_cur.args.args + node_cur.args.kwonlyargs
            }
            if node_cur.args.vararg is not None:
                lam_params.add(node_cur.args.vararg.arg)
            if node_cur.args.kwarg is not None:
                lam_params.add(node_cur.args.kwarg.arg)
            lam_base_safe, lam_base_unsafe, lam_base_aliases, lam_base_direct = (
                method_enclosing or (cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct)
            )
            _walk_scope_for_calls(
                node_cur.body,
                lam_base_safe - lam_params,
                lam_base_unsafe | lam_params,
                lam_base_aliases,
                lam_base_direct,
                None,
                cur_comp_bound,
            )
            return
        if isinstance(node_cur, ast.Call):
            call_scope_safe[id(node_cur)] = cur_safe
            call_scope_unsafe[id(node_cur)] = cur_unsafe
            call_scope_yaml_aliases[id(node_cur)] = cur_yaml_aliases
            call_scope_yaml_direct[id(node_cur)] = cur_yaml_direct
            if cur_comp_bound:
                call_scope_comp_bound[id(node_cur)] = set(cur_comp_bound)
        for child in ast.iter_child_nodes(node_cur):
            _walk_scope_for_calls(
                child, cur_safe, cur_unsafe, cur_yaml_aliases, cur_yaml_direct, method_enclosing, cur_comp_bound
            )

    _walk_scope_for_calls(tree, safe_yaml_loaders, set(), yaml_module_aliases, yaml_direct_load_funcs)

    for node in ast.walk(tree):
        # 1. `if x == "a" or "b":` — always-truthy non-empty string literal in boolean condition
        if isinstance(node, ast.If):
            if isinstance(node.test, ast.BoolOp) and isinstance(node.test.op, ast.Or):
                for val in node.test.values[1:]:
                    if isinstance(val, ast.Constant) and isinstance(val.value, str) and len(val.value) > 0:
                        add(
                            "if_or_nonempty_str_always_true",
                            "high",
                            node.lineno,
                            f"Always-truthy string literal {val.value!r} in `or` condition makes subsequent branches unreachable",
                            "isolated_hook_and_boundary_tests",
                        )
                        break

        # 2. `assert (cond, "msg")` — always-truthy 2-tuple assertion
        if isinstance(node, ast.Assert):
            if isinstance(node.test, ast.Tuple) and len(node.test.elts) >= 2 and node.msg is None:
                add(
                    "assert_nonempty_tuple_always_true",
                    "high",
                    node.lineno,
                    "Non-empty tuple assertion `assert (cond, msg)` is always truthy and never fails",
                    "isolated_hook_and_boundary_tests",
                )

        # 3. `x in ("foo")` / `x not in ("a, b")` — missing comma turns 1-tuple into substring match
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn)):
            comp = node.comparators[0]
            if isinstance(comp, ast.Constant) and isinstance(comp.value, str) and len(comp.value) >= 2:
                lt = line_text(node.lineno)
                if re.search(r"\b(?:not\s+)?in\s*\(\s*['\"][^'\"]+['\"]\s*\)", lt):
                    add(
                        "in_parenthesized_str_not_tuple",
                        "high",
                        node.lineno,
                        f"Membership check against parenthesized string ({comp.value!r}) performs substring match; add trailing comma for a tuple or use `==`",
                        "allowlist_and_constant_time",
                    )

        # 4. Duplicate `if`/`elif` condition with DIFFERENT branch bodies (copy-paste dead branch)
        # Skip conditions containing stateful/impure calls (e.g. fdp.ConsumeBool(), next(it), random())
        if isinstance(node, ast.If):
            _PURE_CALL_NAMES = frozenset({"isinstance", "issubclass", "hasattr", "len", "type", "bool", "int", "str", "abs"})
            seen_conds: dict[str, tuple[int, str]] = {}
            cur: ast.If | None = node
            while isinstance(cur, ast.If):
                has_stateful_call = any(
                    isinstance(sub, ast.Call)
                    and not (isinstance(sub.func, ast.Name) and sub.func.id in _PURE_CALL_NAMES)
                    for sub in ast.walk(cur.test)
                )
                cond_dump = ast.dump(cur.test)
                body_dump = ast.dump(ast.Module(body=cur.body, type_ignores=[]))
                if not has_stateful_call and cond_dump in seen_conds:
                    first_ln, first_body = seen_conds[cond_dump]
                    if body_dump != first_body:
                        add(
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

        # 5. Double `os.close(fd)` in try/except (masks real exception with EBADF + FD-reuse race CWE-675)
        if isinstance(node, ast.Try):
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

            def _is_int_lit(expr: ast.expr, expected: int) -> bool:
                return isinstance(expr, ast.Constant) and type(expr.value) is int and expr.value == expected

            def _is_neg1(expr: ast.expr) -> bool:
                return (
                    isinstance(expr, ast.UnaryOp)
                    and isinstance(expr.op, ast.USub)
                    and _is_int_lit(expr.operand, 1)
                )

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

            inner_closed: set[str] = set()
            cleared_after_close: dict[str, str] = {}
            for idx, st in enumerate(node.body):
                # Skip `os.close(fd)` immediately followed by `return`/`break` (cannot reach subsequent statements)
                next_exits = idx + 1 < len(node.body) and isinstance(node.body[idx + 1], (ast.Return, ast.Break))
                if next_exits:
                    continue
                if isinstance(st, ast.Expr):
                    fd_nm = _is_os_close_call(st.value)
                    # Only flag if there is another statement after os.close(fd) in the try body that can fail
                    if fd_nm is not None and idx + 1 < len(node.body):
                        skind = _sentinel_assign_kind(node.body[idx + 1], fd_nm)
                        if skind is not None and fd_nm not in inner_closed:
                            # If fd = None/-1 is followed by another statement, track sentinel kind for except guard check
                            if idx + 2 < len(node.body):
                                cleared_after_close[fd_nm] = skind
                        else:
                            inner_closed.add(fd_nm)
                            cleared_after_close.pop(fd_nm, None)
            if inner_closed or cleared_after_close:
                for h in node.handlers:
                    # Disqualify any fd reassigned inside the except handler (e.g. `fd = saved` restoring closed fd)
                    # or closed more than once inside the same handler.
                    rebound_in_handler: set[str] = set()
                    close_counts_in_handler: dict[str, int] = {}
                    for hsub in ast.walk(h):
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
                                add(
                                    "double_os_close_in_except",
                                    "high",
                                    cur_node.lineno,
                                    f"`os.close({fd_nm})` called both mid-try and in `except` handler (EBADF / CWE-675 FD-reuse risk)",
                                    "atomic_persistence_and_fds",
                                )
                        for child in ast.iter_child_nodes(cur_node):
                            _walk_except_for_close(child, g_none, g_neg)

                    for hst in h.body:
                        _walk_except_for_close(hst, set(), set())

        # 6. Mutating dict via `del d[k]` or `d.pop(k)` while iterating directly over `d`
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
                    add(
                        "mutate_dict_during_iteration",
                        "critical",
                        mut_ln,
                        f"Mutates `{iter_name}` while iterating directly over it (L{node.lineno}); raises RuntimeError on dict/OrderedDict",
                        "isolated_hook_and_boundary_tests",
                    )

        # 7. Bare `raise` outside an `except` handler (unconditional RuntimeError)
        if (
            isinstance(node, ast.Raise)
            and node.exc is None
            and node.lineno not in except_lines
            and node.lineno not in except_helper_lines
            and node.lineno not in unreachable_bare_raise_lines
            and node.lineno not in sys_guarded_bare_raise_lines
        ):
            lt_raise = line_text(node.lineno)
            if not re.search(r"#.*\b(?:misplaced-bare-raise|PLE0704|noqa)\b", lt_raise):
                add(
                    "bare_raise_outside_except",
                    "high",
                    node.lineno,
                    "Bare `raise` outside an `except` block raises RuntimeError: No active exception to reraise",
                    "isolated_hook_and_boundary_tests",
                )

        # 8. Call-based checks
        if isinstance(node, ast.Call):
            fn = node.func
            # 8a. `re.sub(pat, repl, s, re.IGNORECASE)` -> flags passed as `count=`
            if (
                isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.value.id in ("re", "regex")
                and fn.attr in ("sub", "subn")
                and len(node.args) == 4
                and _is_re_flag_expr(node.args[3])
            ):
                add(
                    "re_sub_flags_as_count_bug",
                    "high",
                    node.lineno,
                    f"`{fn.value.id}.{fn.attr}` passes regex flag as positional 4th arg (`count`), not `flags=`",
                    "isolated_hook_and_boundary_tests",
                )

            # 8b. `re.split(pat, s, re.IGNORECASE)` -> flags passed as `maxsplit=`
            if (
                isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.value.id in ("re", "regex")
                and fn.attr == "split"
                and len(node.args) == 3
                and _is_re_flag_expr(node.args[2])
            ):
                add(
                    "re_split_flags_as_maxsplit_bug",
                    "high",
                    node.lineno,
                    f"`{fn.value.id}.split` passes regex flag as positional 3rd arg (`maxsplit`), not `flags=`",
                    "isolated_hook_and_boundary_tests",
                )

            # 8c. Non-raw regex `\b` -> ASCII backspace `\x08` + ReDoS nested quantifier check
            if (
                isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.value.id in ("re", "regex")
                and fn.attr in _RE_FUNCS
            ):
                pat_expr = node.args[0] if node.args else next(
                    (kw.value for kw in node.keywords if kw.arg == "pattern"),
                    None,
                )
                if isinstance(pat_expr, ast.Constant) and isinstance(pat_expr.value, str):
                    pat_val = pat_expr.value
                    if "\x08" in pat_val:
                        lt = line_text(node.lineno)
                        if "\\u0008" not in lt and "\\x08" not in lt:
                            add(
                                "nonraw_regex_backspace_escape",
                                "high",
                                node.lineno,
                                "Non-raw string literal in regex contains `\\b` parsed as ASCII backspace `\\x08` instead of word boundary `r'\\b'`",
                                "isolated_hook_and_boundary_tests",
                            )
                    if _has_nested_quantifier_redos(pat_val) and not (
                        fn.attr in _UNANCHORED_RE_FUNCS and _is_tailfree_single_atomic_group(pat_val)
                    ):
                        add(
                            "redos_nested_quantifier",
                            "high",
                            node.lineno,
                            f"Regex pattern {pat_val[:60]!r} contains nested unbounded quantifiers (catastrophic backtracking / ReDoS CWE-1333)",
                            "safe_eval_and_parsers",
                        )

            # 8d. `.lstrip("models/")` / `.rstrip(".json")` character-set misuse for prefix/suffix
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
                    add(
                        f"str_{fn.attr}_charset_bug",
                        "high",
                        node.lineno,
                        f"`.{fn.attr}({arg_s!r})` strips any character in the set rather than the literal prefix/suffix; use `.{repl}({arg_s!r})`",
                        "safe_archive_and_paths",
                    )

            # 8e. `tar.extractall(dest)` or scoped `tar.extract(member, dest)` without `filter=` or `data_filter` guard
            # Matches BOTH exact AST `tarfile.open()` bindings (even 1-letter `as t:`) AND tar-named vars (extractall),
            # plus exact scope-tracked `tarfile.open()` handles for `.extract()` (e.g. torchaudio datasets/utils.py).
            is_extractall_cand = (
                isinstance(fn, ast.Attribute)
                and fn.attr == "extractall"
                and (
                    id(node) in exact_tarfile_extractall_call_ids
                    or (
                        isinstance(fn.value, ast.Name)
                        and (
                            fn.value.id in tarfile_vars
                            or any(k in fn.value.id.lower() for k in ("tar", "tf", "archive"))
                        )
                    )
                )
            )
            is_scoped_extract_cand = (
                isinstance(fn, ast.Attribute)
                and fn.attr == "extract"
                and id(node) in exact_tarfile_extract_call_ids
            )
            raw_pep706_attr = id(node) in pep706_filtered_extract_call_ids
            has_pep706_attr_guard = raw_pep706_attr and _guard_trusted("data_filter_guard")
            if (
                (is_extractall_cand or is_scoped_extract_cand)
                and not any(kw.arg == "filter" for kw in node.keywords)
                and not has_pep706_attr_guard
            ):
                recv_name = fn.value.id if isinstance(fn.value, ast.Name) else None
                is_exact_tar = (
                    is_scoped_extract_cand
                    or id(node) in exact_tarfile_extractall_call_ids
                    or (recv_name is not None and recv_name in tarfile_vars)
                )
                # Distinguish `with zipfile.ZipFile(...) as f: f.extractall(...)` from a sibling function's
                # `with tarfile.open(...) as f:` reusing the same variable name `f` (e.g. PyG data/extract.py).
                is_local_zipfile_var = False
                if recv_name is not None:
                    for _znode in ast.walk(tree):
                        if isinstance(_znode, ast.With) and getattr(_znode, "lineno", 0) <= node.lineno <= getattr(_znode, "end_lineno", 0):
                            for _zitem in _znode.items:
                                if (
                                    isinstance(_zitem.optional_vars, ast.Name)
                                    and _zitem.optional_vars.id == recv_name
                                    and isinstance(_zitem.context_expr, ast.Call)
                                    and (
                                        (isinstance(_zitem.context_expr.func, ast.Attribute) and _zitem.context_expr.func.attr == "ZipFile")
                                        or (isinstance(_zitem.context_expr.func, ast.Name) and _zitem.context_expr.func.id == "ZipFile")
                                    )
                                ):
                                    is_local_zipfile_var = True
                                    break
                        if is_local_zipfile_var:
                            break
                if is_local_zipfile_var:
                    continue
                # Check preceding 25 lines (comments stripped) for an explicit member path + link/type validation loop,
                # OR a unique undecorated same-file `members=_helper(...)` helper whose AST calls containment + member-type checks.
                pre_window = "\n".join(code_lines[max(0, node.lineno - 26) : max(0, node.lineno - 1)])
                helper_ast_valid = False
                if not has_any_module_wildcard_import:
                    for kw in node.keywords:
                        if (
                            kw.arg == "members"
                            and isinstance(kw.value, ast.Call)
                            and isinstance(kw.value.func, ast.Name)
                        ):
                            hname = kw.value.func.id
                            matching_helpers = [
                                st
                                for st in tree.body
                                if isinstance(st, ast.FunctionDef)
                                and st.name == hname
                                and not st.decorator_list
                            ]
                            helper_locally_shadowed = False
                            for _fd in func_defs:
                                if getattr(_fd, "lineno", 0) <= node.lineno <= getattr(_fd, "end_lineno", 0):
                                    _params = {
                                        a.arg
                                        for a in (
                                            _fd.args.posonlyargs
                                            + _fd.args.args
                                            + _fd.args.kwonlyargs
                                            + ([_fd.args.vararg] if _fd.args.vararg else [])
                                            + ([_fd.args.kwarg] if _fd.args.kwarg else [])
                                        )
                                    }
                                    if hname in _params:
                                        helper_locally_shadowed = True
                                        break
                                    for _sub in _iter_func_body_nodes(_fd.body):
                                        if isinstance(_sub, ast.Name) and _sub.id == hname and isinstance(_sub.ctx, (ast.Store, ast.Del)):
                                            helper_locally_shadowed = True
                                            break
                                        if isinstance(_sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and _sub.name == hname:
                                            helper_locally_shadowed = True
                                            break
                                    if helper_locally_shadowed:
                                        break
                            if (
                                len(matching_helpers) == 1
                                and hname not in rebound_top_level_names
                                and not helper_locally_shadowed
                            ):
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
                has_hand_guard = raw_hand_guard and _guard_trusted("hand_tar_guard")
                if not has_hand_guard and (
                    is_exact_tar or "zip" not in src[max(0, src.find(line_text(node.lineno)) - 200) : src.find(line_text(node.lineno)) + 50].lower()
                ):
                    override_note = ""
                    if raw_pep706_attr and not _guard_trusted("data_filter_guard"):
                        override_note = " [guard disqualified: data_filter_guard]"
                    elif raw_hand_guard and not has_hand_guard:
                        override_note = " [guard disqualified: hand_tar_guard]"
                    scar_id = "tarfile_extract_no_filter" if is_scoped_extract_cand else "tarfile_extractall_no_filter"
                    call_label = "tarfile.extract()" if is_scoped_extract_cand else "tarfile.extractall()"
                    add(
                        scar_id,
                        "high",
                        node.lineno,
                        f"Unfiltered `{call_label}` without `filter='data'` or explicit member/symlink validation (CWE-22 TarSlip)" + override_note,
                        "safe_archive_and_paths",
                    )

            # 8f. `yaml.load(text)` / `yaml.unsafe_load(text)` (including scoped import aliases `import yaml as y`,
            # `from yaml import load, unsafe_load`, `from ruamel import yaml`), respecting receiver-bound
            # `ruamel.yaml.YAML(typ='safe'|'rt')` and unconditional non-PyYAML wrapper imports.
            scope_yaml_aliases = call_scope_yaml_aliases.get(id(node), yaml_module_aliases)
            scope_yaml_direct = call_scope_yaml_direct.get(id(node), yaml_direct_load_funcs)
            yaml_call_kind: str | None = None
            raw_safe_ruamel_call = False
            if (
                isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.attr in ("load", "unsafe_load")
                and (
                    fn.value.id in scope_yaml_aliases
                    or fn.value.id in safe_ruamel_vars
                    or fn.value.id in unsafe_ruamel_vars
                    or (fn.attr == "unsafe_load" and fn.value.id == "yaml")
                )
            ):
                yaml_call_kind = fn.attr
                raw_safe_ruamel_call = (
                    fn.attr == "load"
                    and fn.value.id in safe_ruamel_vars
                    and fn.value.id not in call_scope_comp_bound.get(id(node), ())
                )
            elif isinstance(fn, ast.Name) and fn.id in scope_yaml_direct:
                yaml_call_kind = scope_yaml_direct[fn.id]

            if yaml_call_kind is not None and not (raw_safe_ruamel_call and _guard_trusted("ruamel_safe_yaml_guard")):
                scope_safe = call_scope_safe.get(id(node), safe_yaml_loaders)
                scope_unsafe = call_scope_unsafe.get(id(node), set())

                def _is_safe_loader_expr(expr: ast.AST) -> bool:
                    if isinstance(expr, ast.IfExp):
                        return _is_safe_loader_expr(expr.body) and _is_safe_loader_expr(expr.orelse)
                    if isinstance(expr, ast.Call):
                        if isinstance(expr.func, ast.Name):
                            if expr.func.id == "getattr":
                                return _is_safe_loader_value(expr, scope_safe, yaml_aliases=scope_yaml_aliases)
                            if expr.func.id in scope_unsafe:
                                return False
                            return expr.func.id in safe_yaml_loader_funcs
                        return False
                    if isinstance(expr, ast.Name) and expr.id in scope_unsafe:
                        return False
                    return _is_safe_loader_value(
                        expr, scope_safe, allow_ext_suffix=True, yaml_aliases=scope_yaml_aliases
                    )

                raw_noqa = yaml_call_kind != "unsafe_load" and any(
                    ln in noqa_s506_lines for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1)
                )
                has_safe_loader = raw_noqa and _guard_trusted("noqa_s506_guard")
                if yaml_call_kind != "unsafe_load":
                    for kw in node.keywords:
                        if kw.arg == "Loader" and _is_safe_loader_expr(kw.value):
                            has_safe_loader = True
                    if len(node.args) >= 2 and _is_safe_loader_expr(node.args[1]):
                        has_safe_loader = True
                if not has_safe_loader:
                    override_note = ""
                    if yaml_call_kind != "unsafe_load" and raw_safe_ruamel_call and not _guard_trusted("ruamel_safe_yaml_guard"):
                        override_note = " [guard disqualified: ruamel_safe_yaml_guard]"
                    elif raw_noqa and not _guard_trusted("noqa_s506_guard"):
                        override_note = " [guard disqualified: noqa_s506_guard]"
                    add(
                        "unsafe_yaml_load",
                        "critical",
                        node.lineno,
                        f"`yaml.{yaml_call_kind}()` called without SafeLoader/BaseLoader (arbitrary object deserialization CWE-502){override_note}",
                        "safe_eval_and_parsers",
                    )

    # Deduplicate by (scar_type, file, line)
    seen: set[tuple[str, str, int]] = set()
    uniq: list[dict[str, Any]] = []
    for item in findings:
        key = (item["scar_type"], item["file"], item["line"])
        if key not in seen:
            seen.add(key)
            uniq.append(item)
    return uniq


def scan_python_defects(
    sources_by_path: Mapping[str, str],
    *,
    max_findings: int = 40,
    guard_ledger: Any = None,
) -> list[dict[str, Any]]:
    """Stage-1 deterministic Python AST defect & security-boundary scar scanner.

    When `guard_ledger` (`prism.guard_tallies.GuardLedger`) is provided, any suppression
    rule marked disqualified (`contradicted > confirmed`) is refused so it cannot silence
    findings (ADR-0017 fail-toward-visible-error invariant).
    """
    out: list[dict[str, Any]] = []
    for path, src in sorted(sources_by_path.items()):
        if not path.endswith(".py") or _is_test_band(path):
            continue
        out.extend(_scan_one_python_file(path, src, guard_ledger=guard_ledger))
    sev_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    out.sort(key=lambda r: (sev_order.get(r["severity"], 9), r["file"], r["line"]))
    return out[:max_findings]


# ------------------------------------------------------------------ White-Light Security Refraction

_TRUST_BOUNDARY_CODE_RX = re.compile(
    r"\b(?:"
    r"tarfile|zipfile|extractall|subprocess|os\.system|os\.popen|shutil\.unpack_archive"
    r"|yaml\.load|yaml\.safe_load|pickle\.loads?|marshal\.loads|shelve|eval\(|exec\("
    r"|requests\.|urllib\.|httpx|aiohttp|socket\.|ssl\.|tls|sqlite3|psycopg|sqlalchemy|cursor\.execute"
    r"|jwt|hmac\.|hashlib|secrets\.|cryptography|fernet|oauth|csrf|cors|seccomp|sandbox"
    r"|os\.open|tempfile\.mkstemp|os\.replace|os\.rename|chmod"
    r")\b",
)

def _score_to_grade(score: int) -> str:
    if score >= 85:
        return "A"
    if score >= 72:
        return "B"
    if score >= 58:
        return "C"
    if score >= 42:
        return "D"
    return "F"


def assess_security_posture(
    sources_by_path: Mapping[str, str],
    *,
    defects: Sequence[Mapping[str, Any]] = (),
    dependency_cycles: int = 0,
    top_hotspots: int = 5,
) -> dict[str, Any]:
    """Compute Prism's White-Light Security Refraction directly on the 6 Major <-> Minor Chromatic Pairs.

    Security is the white-light problem: it spans every domain, with no untouched wavelengths.
    Prism refracts security across three nested levels of its native chromatic geometry:
      - Level 0 (White Light): weakest-link composite (`0.55 * min + 0.45 * mean`) across both axes.
      - Level 1 (2 Polarities / Axes): `trust_boundary_score` (files crossing untrusted I/O) vs.
        `structural_integrity_score` (whole-repo Major/Minor balance, UNIT/INT shell, cycles, AST/ReDoS).
      - Level 2 (6 Chromatic Pairs from `SE_MAJOR_MINOR_PAIRS`): MODEL<->TYPES, CONTROLLER<->CONTRACT,
        VIEW<->INTERACTION, INTEGRATION<->UNIT, DOMAIN<->ARCH, PROCESS<->DEVOPS — each scored for
        Major/Minor closure (`closed`, `open_major_only`, `minor_only`, `dark`), BND%, R, and defects.
      - Level 3 (12 SE Bands x 12 Semantic Poles): exact band shares and pole spectrum.
    """
    from prism.mcp_server import _POLES_12, _compute_text_spectrum

    defects_by_file: Counter[str] = Counter()
    for d in defects:
        f = str(d.get("file", ""))
        if f:
            defects_by_file[f] += 1

    per_band_toks: dict[str, int] = {k: 0 for k in SE_BIN_KEYS}
    per_band_files: dict[str, int] = {k: 0 for k in SE_BIN_KEYS}
    per_band_sem: dict[str, int] = {k: 0 for k in SE_BIN_KEYS}
    per_band_bnd: dict[str, float] = {k: 0.0 for k in SE_BIN_KEYS}
    per_band_press: dict[str, float] = {k: 0.0 for k in SE_BIN_KEYS}
    per_band_defects: dict[str, int] = {k: 0 for k in SE_BIN_KEYS}

    pole_totals: Counter[str] = Counter()
    total_sem_toks = 0
    weighted_h = 0.0
    weighted_risk = 0.0
    high_risk_files = 0
    elevated_risk_files = 0
    prod_files = 0

    # Trust-boundary cross-cutting overlay accumulators
    tb_files = 0
    tb_sem_toks = 0
    tb_bnd_toks = 0.0
    tb_press_toks = 0.0
    tb_tru_err_toks = 0.0
    tb_high_risk = 0
    tb_defects = 0

    hotspots: list[dict[str, Any]] = []
    tb_hotspots: list[dict[str, Any]] = []

    for path, src in sorted(sources_by_path.items()):
        if not src:
            continue
        band = infer_se_band(path)
        raw_toks = max(1, len(src) // 4)
        per_band_toks[band] = per_band_toks.get(band, 0) + raw_toks
        per_band_files[band] = per_band_files.get(band, 0) + 1
        per_band_defects[band] = per_band_defects.get(band, 0) + defects_by_file.get(path, 0)

        if band in ("UNIT", "INTEGRATION", "TEST"):
            continue
        sp = _compute_text_spectrum(src, path)
        st = int(sp["semantic_tokens"])
        if st <= 0:
            continue
        prod_files += 1
        total_sem_toks += st
        weighted_h += float(sp["shannon_entropy_h"]) * st
        weighted_risk += float(sp["risk_score"]) * st
        for pole, share in sp["pole_shares"].items():
            pole_totals[pole] += float(share) * st

        file_bnd_toks = float(sp["pole_shares"].get("BND", 0.0)) * st
        file_press_toks = (
            float(sp["pole_shares"].get("SEP", 0.0))
            + float(sp["pole_shares"].get("ORD", 0.0))
            + float(sp["pole_shares"].get("END", 0.0))
        ) * st
        file_tru_err_toks = (
            float(sp["pole_shares"].get("TRU", 0.0))
            + float(sp["pole_shares"].get("ERR", 0.0))
        ) * st

        per_band_sem[band] = per_band_sem.get(band, 0) + st
        per_band_bnd[band] = per_band_bnd.get(band, 0.0) + file_bnd_toks
        per_band_press[band] = per_band_press.get(band, 0.0) + file_press_toks

        if sp["risk_tier"] == "high":
            high_risk_files += 1
        elif sp["risk_tier"] == "elevated":
            elevated_risk_files += 1

        is_tb = band in ("ARCH", "CONTRACT", "CONTROLLER") or bool(_TRUST_BOUNDARY_CODE_RX.search(src))
        if is_tb:
            tb_files += 1
            tb_sem_toks += st
            tb_bnd_toks += file_bnd_toks
            tb_press_toks += file_press_toks
            tb_tru_err_toks += file_tru_err_toks
            tb_defects += defects_by_file.get(path, 0)
            if sp["risk_tier"] == "high":
                tb_high_risk += 1

        if st >= 40:
            row = {
                "file": path,
                "band": band,
                "is_trust_boundary": is_tb,
                "risk_score": sp["risk_score"],
                "pressure_to_bnd_r": sp["rework_risk_r"],
                "bnd_pct": sp["bnd_pct"],
                "pressure_pct": sp["pressure_pct"],
                "semantic_tokens": st,
            }
            hotspots.append(row)
            if is_tb:
                tb_hotspots.append(row)

    total_band_toks = max(1, sum(per_band_toks.values()))
    se_band_pcts = {k: round(100.0 * per_band_toks.get(k, 0) / total_band_toks, 1) for k in SE_BIN_KEYS}
    unit_band_pct = round(se_band_pcts.get("UNIT", 0.0) + se_band_pcts.get("INTEGRATION", 0.0), 1)
    major_toks = sum(per_band_toks.get(k, 0) for k, (pol, _) in SE_TWELVE_BINS.items() if pol == "major")
    minor_toks = sum(per_band_toks.get(k, 0) for k, (pol, _) in SE_TWELVE_BINS.items() if pol == "minor")
    major_pct = round(100.0 * major_toks / total_band_toks, 1)
    minor_pct = round(100.0 * minor_toks / total_band_toks, 1)

    denom = max(1, total_sem_toks)
    poles_pct = {p: round(100.0 * pole_totals.get(p, 0.0) / denom, 2) for p in _POLES_12}
    bnd_pct = poles_pct.get("BND", 0.0)
    pressure_pct = round(poles_pct.get("SEP", 0.0) + poles_pct.get("ORD", 0.0) + poles_pct.get("END", 0.0), 2)
    tru_pct = poles_pct.get("TRU", 0.0)
    err_pct = poles_pct.get("ERR", 0.0)
    ord_pct = poles_pct.get("ORD", 0.0)
    r_ratio = round(pressure_pct / (bnd_pct + 1.0), 3) if total_sem_toks else 0.0
    high_risk_pct = round(100.0 * high_risk_files / max(1, prod_files), 1)

    # --- Axis 1: Trust-Boundary Posture Score (0-100) ---
    if tb_sem_toks > 0:
        tb_bnd_pct = round(100.0 * tb_bnd_toks / tb_sem_toks, 2)
        tb_press_pct = round(100.0 * tb_press_toks / tb_sem_toks, 2)
        tb_tru_err_pct = round(100.0 * tb_tru_err_toks / tb_sem_toks, 2)
        tb_r = round(tb_press_pct / (tb_bnd_pct + 1.0), 3)
        tb_hi_pct = round(100.0 * tb_high_risk / max(1, tb_files), 1)
    else:
        tb_bnd_pct, tb_press_pct, tb_tru_err_pct, tb_r, tb_hi_pct = bnd_pct, pressure_pct, round(tru_pct + err_pct, 2), r_ratio, high_risk_pct

    tb_score = 100.0
    if tb_r > 0.50:
        tb_score -= min(35.0, (tb_r - 0.50) * 45.0)
    if tb_bnd_pct < 13.0 and (tb_sem_toks or total_sem_toks):
        tb_score -= min(20.0, (13.0 - tb_bnd_pct) * 3.0)
    if tb_hi_pct > 5.0:
        tb_score -= min(20.0, (tb_hi_pct - 5.0) * 0.8)
    if tb_tru_err_pct < 2.0 and (tb_sem_toks or total_sem_toks):
        tb_score -= min(10.0, (2.0 - tb_tru_err_pct) * 5.0)
    if tb_defects > 0:
        tb_score -= min(25.0, tb_defects * 8.0)
    tb_score_int = max(0, min(100, round(tb_score)))
    tb_grade = _score_to_grade(tb_score_int)

    # --- Axis 2: Structural & Parser Integrity Score (0-100 across ALL 6 pairs) ---
    total_defects = len(defects)
    struct_score = 100.0
    if unit_band_pct < 30.0 and len(sources_by_path) >= 2:
        struct_score -= min(28.0, (30.0 - unit_band_pct) * 0.95)
    if minor_pct < 35.0 and len(sources_by_path) >= 2:
        struct_score -= min(15.0, (35.0 - minor_pct) * 0.5)
    if r_ratio > 0.65:
        struct_score -= min(22.0, (r_ratio - 0.65) * 30.0)
    if high_risk_pct > 10.0:
        struct_score -= min(15.0, (high_risk_pct - 10.0) * 0.6)
    if dependency_cycles > 0:
        struct_score -= min(15.0, dependency_cycles * 6.0)
    if total_defects > 0:
        struct_score -= min(20.0, total_defects * 5.0)
    struct_score_int = max(0, min(100, round(struct_score)))
    struct_grade = _score_to_grade(struct_score_int)

    # --- Level 0: White-Light Composite (weakest-link aware: no untouched wavelengths) ---
    wl_score_int = max(
        0,
        min(
            100,
            round(0.55 * min(tb_score_int, struct_score_int) + 0.45 * ((tb_score_int + struct_score_int) / 2.0)),
        ),
    )
    wl_grade = _score_to_grade(wl_score_int)

    # --- Level 2: Native 6 Major <-> Minor Chromatic Pairs (`SE_MAJOR_MINOR_PAIRS`) ---
    chromatic_pairs: dict[str, dict[str, Any]] = {}
    for maj, _maj_desc, min_, _min_desc in SE_MAJOR_MINOR_PAIRS:
        pair_key = f"{maj}/{min_}"
        m_files = per_band_files.get(maj, 0)
        n_files = per_band_files.get(min_, 0)
        m_toks = per_band_toks.get(maj, 0)
        n_toks = per_band_toks.get(min_, 0)
        p_toks = m_toks + n_toks
        p_sem = per_band_sem.get(maj, 0) + per_band_sem.get(min_, 0)
        p_bnd = round(100.0 * (per_band_bnd.get(maj, 0.0) + per_band_bnd.get(min_, 0.0)) / p_sem, 1) if p_sem else 0.0
        p_press = round(100.0 * (per_band_press.get(maj, 0.0) + per_band_press.get(min_, 0.0)) / p_sem, 1) if p_sem else 0.0
        p_r = round(p_press / (p_bnd + 1.0), 2) if p_sem else 0.0
        p_defects = per_band_defects.get(maj, 0) + per_band_defects.get(min_, 0)
        if m_files == 0 and n_files == 0:
            status = "dark"
        elif m_files > 0 and n_files == 0:
            status = "open_major_only"
        elif m_files == 0 and n_files > 0:
            status = "minor_only"
        else:
            status = "closed"
        chromatic_pairs[pair_key] = {
            "major_band": maj,
            "minor_band": min_,
            "major_files": m_files,
            "minor_files": n_files,
            "major_token_pct": round(100.0 * m_toks / total_band_toks, 1),
            "minor_token_pct": round(100.0 * n_toks / total_band_toks, 1),
            "minor_share_of_pair_pct": round(100.0 * n_toks / p_toks, 1) if p_toks else 0.0,
            "bnd_pct": p_bnd,
            "pressure_to_bnd_r": p_r,
            "defects": p_defects,
            "status": status,
        }

    hotspots.sort(key=lambda h: (-h["risk_score"], -h["pressure_to_bnd_r"], h["file"]))
    tb_hotspots.sort(key=lambda h: (-h["risk_score"], -h["pressure_to_bnd_r"], h["file"]))
    return {
        "white_light_score": wl_score_int,
        "white_light_grade": wl_grade,
        "trust_boundary_score": tb_score_int,
        "trust_boundary_grade": tb_grade,
        "trust_boundary_files": tb_files,
        "trust_boundary_bnd_pct": tb_bnd_pct,
        "trust_boundary_r": tb_r,
        "trust_boundary_tru_err_pct": tb_tru_err_pct,
        "structural_integrity_score": struct_score_int,
        "structural_integrity_grade": struct_grade,
        "major_band_pct": major_pct,
        "minor_band_pct": minor_pct,
        "dependency_cycles": dependency_cycles,
        # Backwards-compatible aliases
        "posture_score": wl_score_int,
        "posture_grade": wl_grade,
        "prod_files": prod_files,
        "shannon_entropy_h": round(weighted_h / denom, 3) if total_sem_toks else 0.0,
        "bnd_pct": bnd_pct,
        "pressure_pct": pressure_pct,
        "pressure_to_bnd_r": r_ratio,
        "tru_pct": tru_pct,
        "err_pct": err_pct,
        "ord_pct": ord_pct,
        "mean_risk_score": round(weighted_risk / denom, 3) if total_sem_toks else 0.0,
        "high_risk_file_pct": high_risk_pct,
        "elevated_risk_file_pct": round(100.0 * elevated_risk_files / max(1, prod_files), 1),
        "unit_band_pct": unit_band_pct,
        "chromatic_pairs": chromatic_pairs,
        "se_band_pcts": se_band_pcts,
        "poles_12_pct": poles_pct,
        "trust_boundary_hotspots": tb_hotspots[:top_hotspots],
        "hotspots": hotspots[:top_hotspots],
    }
