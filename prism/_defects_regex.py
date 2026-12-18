"""Stateless regex ReDoS (detector, tail-free guard), comment noqa, loop-mutation, and ruamel.yaml helpers for ``prism.defects``."""
from __future__ import annotations

import ast
import io
import re
import tokenize
from typing import Any, Mapping

from prism import _tree_walk
from prism.skeleton import infer_se_band

__all__ = [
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
    "_is_tailfree_linear_repeat",
    "_redos_tailfree_verdict",
    "_refine_tailfree_redos",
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


# ------------------------------------------------------------------ tail-free guard: widened shape

#: Most characters a failed attempt may inspect in fixed-width pieces (the minimum repeat
#: counts of the prefix atoms plus each branch's first atom). Keeps the linear bound's
#: constant small: `(?:a{50000,})+` is "linear" too, with a constant nobody wants.
_TAILFREE_MAX_FIXED_WIDTH = 64

_SIMPLE_ESCAPE_LETTERS = frozenset("dDsSwWtnrfva")
_REGEX_META_CHARS = frozenset("\\^$|()[]{}*+?")
_QUANT_RE = re.compile(r"(?:(?P<sym>[*+?])|\{(?P<lo>\d*)(?P<comma>,(?P<hi>\d*))?\})[?+]?")
_TAILFREE_OUTER_QUANT_RE = re.compile(r"(?:[+*]|\{[01]?,\d*\})[?+]?")
_NAMED_GROUP_OPEN_RE = re.compile(r"\(\?P<[A-Za-z_][A-Za-z0-9_]*>")


def _quant_bounds(quant: str) -> tuple[int, int | None] | None:
    """`(min, max)` repeat counts of a tokenized quantifier (`max` None = unbounded), or None if unreadable."""
    if not quant:
        return (1, 1)
    m = _QUANT_RE.fullmatch(quant)
    if m is None:
        return None
    sym = m.group("sym")
    if sym is not None:
        return {"*": (0, None), "+": (1, None), "?": (0, 1)}[sym]
    lo_s, hi_s = m.group("lo"), m.group("hi")
    if m.group("comma") is None:
        # `{}` is two literal characters to `re`, not a quantifier
        return (int(lo_s), int(lo_s)) if lo_s else None
    lo = int(lo_s) if lo_s else 0
    hi = int(hi_s) if hi_s else None
    if hi is not None and hi < lo:
        return None
    return (lo, hi)


def _is_plain_char_class(atom: str) -> bool:
    """True iff `atom` is one complete `[...]` set with no nested-set or set-operation syntax."""
    n = len(atom)
    if n < 3 or atom[0] != "[" or atom[-1] != "]":
        return False
    i = 1
    if atom[i] == "^":
        i += 1
    if i < n and atom[i] == "]":
        i += 1  # a leading `]` is a literal member
    while i < n - 1:
        ch = atom[i]
        if ch == "\\":
            i += 2
            continue
        if ch in "[]":
            return False
        i += 1
    if i != n - 1:
        return False  # unterminated, or an escape swallowed the closing bracket
    body = atom[1:-1]
    return not any(op in body for op in ("--", "&&", "~~", "||"))


def _is_simple_regex_atom(atom: str) -> bool:
    """True iff `atom` matches exactly one character and nothing else: a literal, `.`, a plain
    `[...]` class, or a whitelisted escape. Groups, anchors, `\\b`-style assertions, backreferences
    and multi-character escapes (`\\x41`, `\\u00e9`, `\\N{...}`) are all refused."""
    if len(atom) == 1:
        return atom not in _REGEX_META_CHARS
    if atom[0] == "\\":
        if len(atom) != 2:
            return False
        ch = atom[1]
        return ch in _SIMPLE_ESCAPE_LETTERS or not (ch.isascii() and ch.isalnum())
    if atom[0] == "[":
        return _is_plain_char_class(atom)
    return False


def _is_tailfree_linear_repeat(pattern: str, *, multiline: bool = False) -> bool:
    """True iff `pattern` is a tail-free repeat that provably runs in linear time when matched
    with an unanchored `re` function (`_UNANCHORED_RE_FUNCS`) and without `re.VERBOSE`.

    Accepted shape (anything else returns False, so the finding stays)::

        [^ | \\A]  prefix-atom*  ( branch | branch ... ) outer-quantifier  <end of pattern>

    * atom: one single-character matcher (a literal, `.`, a `[...]` class, or a simple escape
      such as `\\s` or `\\.`) with any quantifier: greedy, lazy or possessive. The one group is
      the only parenthesis in the pattern: no nested group, lookaround, anchor, `\\b` or
      backreference inside it or before it.
    * outer quantifier: minimum 0 or 1 (`*`, `+`, `{0,n}`, `{1,n}`), with nothing after it.
    * branch: only its FIRST atom may be mandatory; every later atom has minimum 0.
    * prefix: at most one variable-width atom, and only when the start is pinned, by `\\A` or
      by `^` with `multiline=False`.
    * the minimum repeat counts of the prefix atoms and of each branch's first atom sum to at
      most `_TAILFREE_MAX_FIXED_WIDTH`.

    Why that is linear in the text length n (K is that sum, |P| the number of atoms):

    1. Nothing follows the group, and `search` / `match` / `sub` / `subn` / `findall` /
       `finditer` / `split` accept as soon as the end of the pattern is reached. (The one
       exception, that a match may not be empty where the previous one ended, only rejects
       paths that consumed nothing, and there are O(|P|) of those per position.) So once the
       group has matched its minimum of at most one iteration, what follows cannot fail and
       the engine never backtracks into a completed iteration. With a tail every completed
       iteration is a choice point, which is the exponential; without one, none is.
    2. An iteration tries its branches in order. A branch can only fail on its first atom,
       within that atom's minimum count of characters, because every later atom may match
       empty. Once the first atom matches, the rest keep whatever they take first and the
       iteration is final by (1). A failed iteration costs O(K); a successful one costs
       O(characters consumed + |P|), with no backtracking inside it.
    3. So from any position the group costs O(n * |P|): successful iterations consume disjoint
       text (one that consumes nothing ends the loop) and a single attempt fails, the one that
       ends the loop.
    4. Fixed-width prefix: an attempt fails within O(K) characters or reaches the group.
       Matches do not overlap and each start position is tried once, so a whole scan is
       O(n * (K + |P|)), anchored or not.
    5. One variable-width prefix atom: on failure it gives back (lazy: takes) one character at
       a time and the O(K) test of what follows is repeated, O(n * K) for that attempt. The
       pinned start means only one attempt can pay that; every other start position fails on
       the anchor in O(1).

    Every restriction is load-bearing. Measured on CPython 3.11 to 3.15: an unpinned
    variable-width prefix (`\\s*(?:[-*]+\\s*)+`, or `^\\s*(?:[-*]+\\s*)+` under MULTILINE) is
    quadratic, seconds on 16k whitespace characters; two variable-width prefix atoms are
    quadratic even when pinned, and three are cubic; an optional atom before the mandatory one
    in a branch (`(?:\\s*[-*]+)+`) is quadratic unless pinned; a second mandatory atom
    (`(?:[\\w.]+\\.)+`) is quadratic; an outer minimum of m >= 2 can try 2**(m-1) splits. None
    of those is accepted here.
    """
    p = pattern
    pinned = False
    if p.startswith("\\A"):
        p, pinned = p[2:], True
    elif p.startswith("^"):
        p, pinned = p[1:], not multiline
    if len(_split_top_level_branches(p)) != 1:
        return False
    items = _tokenize_regex_branch(p)
    if not items:
        return False
    group, outer = items[-1]
    if not (group.startswith("(") and group.endswith(")")) or not _TAILFREE_OUTER_QUANT_RE.fullmatch(outer):
        return False
    if group.startswith("(?:"):
        body = group[3:-1]
    elif group.startswith("(?"):
        m_name = _NAMED_GROUP_OPEN_RE.match(group)
        if m_name is None:
            return False  # lookaround, atomic, conditional, inline-flag or comment group
        body = group[m_name.end() : -1]
    else:
        body = group[1:-1]

    fixed_width = 0
    sliding = 0
    for atom, quant in items[:-1]:
        bounds = _quant_bounds(quant)
        if bounds is None or not _is_simple_regex_atom(atom):
            return False
        fixed_width += bounds[0]
        if bounds[1] != bounds[0]:
            sliding += 1
    if sliding > 1 or (sliding == 1 and not pinned):
        return False

    for branch in _split_top_level_branches(body):
        atoms = _tokenize_regex_branch(branch)
        if not atoms:
            return False
        for idx, (atom, quant) in enumerate(atoms):
            bounds = _quant_bounds(quant)
            if bounds is None or not _is_simple_regex_atom(atom):
                return False
            if idx == 0:
                fixed_width += bounds[0]
            elif bounds[0] != 0:
                return False
    if fixed_width > _TAILFREE_MAX_FIXED_WIDTH:
        return False

    # Cross-check this module's tokenizer against the real parser: the pattern must compile and
    # must have exactly the capture groups read above. A mismatch means it was misread.
    try:
        compiled = re.compile(pattern)
    except Exception:
        return False
    return compiled.groups == (0 if group.startswith("(?:") else 1)


# ------------------------------------------------------------------ tail-free guard: call and use sites

#: `re` flags under which the linearity arguments still hold. MULTILINE is tolerated but un-pins
#: `^`; VERBOSE changes how the pattern text tokenizes, so it is never accepted.
_TAILFREE_SAFE_FLAGS = frozenset("ISAULM")
_RE_FLAG_LETTERS = {
    "NOFLAG": "",
    "I": "I", "IGNORECASE": "I",
    "S": "S", "DOTALL": "S",
    "A": "A", "ASCII": "A",
    "U": "U", "UNICODE": "U",
    "L": "L", "LOCALE": "L",
    "M": "M", "MULTILINE": "M",
    "X": "X", "VERBOSE": "X",
}
_RE_FLAGS_ARG_INDEX = {
    "compile": 1,
    "search": 2, "match": 2, "findall": 2, "finditer": 2,
    "split": 3,
    "sub": 4, "subn": 4,
}
_RE_CALL_KEYWORDS = frozenset({"pattern", "repl", "string", "count", "maxsplit", "flags"})

# Ways code can look up or rebind a module or class attribute without naming it. A file that
# uses any of them gets no use-site resolution at all: the visible references may not be the
# only ones. (Merely obtaining the module object, `sys.modules[__name__]` or `import_module`,
# is not listed: reaching an attribute from it still takes one of these or a visible `.name`.)
_REFLECTIVE_NAMES = frozenset({
    "globals", "locals", "vars", "eval", "exec", "__builtins__",
    "setattr", "delattr", "attrgetter", "methodcaller", "getmembers", "getattr_static",
})
_REFLECTIVE_ATTRS = _REFLECTIVE_NAMES | {
    "getattr", "__dict__", "__globals__", "__getattribute__", "f_globals", "f_locals",
}
_REFLECTIVE_STRINGS = frozenset({"__dict__", "__globals__", "f_globals", "f_locals"})


def _static_re_flags(expr: ast.AST | None) -> frozenset[str] | None:
    """One-letter names of the flags in a `re.I | re.S`-style expression, or None if not static."""
    letters: set[str] = set()
    pending = [] if expr is None else [expr]
    while pending:  # iterative: a very long `|` chain is a deeply left-nested tree
        cur = pending.pop()
        if isinstance(cur, ast.BinOp) and isinstance(cur.op, ast.BitOr):
            pending.extend((cur.left, cur.right))
        elif isinstance(cur, ast.Attribute) and isinstance(cur.value, ast.Name) and cur.value.id == "re":
            letter = _RE_FLAG_LETTERS.get(cur.attr)
            if letter is None:
                return None
            letters.update(letter)
        elif not (isinstance(cur, ast.Constant) and type(cur.value) is int and cur.value == 0):
            return None
    return frozenset(letters)


def _re_call_static_flags(call: ast.Call, func: str) -> frozenset[str] | None:
    """Flags a `re.<func>(...)` call passes, or None when they (or its arguments) are not static."""
    index = _RE_FLAGS_ARG_INDEX.get(func)
    if index is None or any(isinstance(arg, ast.Starred) for arg in call.args):
        return None
    flags_expr: ast.AST | None = None
    for kw in call.keywords:
        if kw.arg not in _RE_CALL_KEYWORDS:  # includes `**kwargs` (arg is None)
            return None
        if kw.arg == "flags":
            flags_expr = kw.value
    if len(call.args) > index:
        if flags_expr is not None or len(call.args) > index + 1:
            return None
        flags_expr = call.args[index]
    return _static_re_flags(flags_expr)


def _is_re_compile_call(expr: ast.AST | None) -> bool:
    return (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Attribute)
        and expr.func.attr == "compile"
        and isinstance(expr.func.value, ast.Name)
        and expr.func.value.id == "re"
    )


class _RegexFileFacts:
    """What the tail-free guard needs to know about a file beyond the call it is looking at."""

    __slots__ = ("re_is_stdlib", "constant_methods")

    def __init__(self, re_is_stdlib: bool, constant_methods: dict[int, frozenset[str]]) -> None:
        #: `re` is bound in this file by plain `import re` and by nothing else.
        self.re_is_stdlib = re_is_stdlib
        #: `id(re.compile(...) call)` -> methods called on the private constant it is bound to,
        #: present only when EVERY reference to that constant in the file is such a call.
        self.constant_methods = constant_methods


def _collect_regex_file_facts(tree: ast.Module) -> _RegexFileFacts:
    """Resolve, within one file, how each private compiled-pattern constant is used.

    A candidate is `_name = re.compile(...)` (plain or annotated assignment to one name with a
    single leading underscore) written directly in the module body or in a class body. It
    resolves only when the file's view of it is closed:

    * the name is bound exactly once in the file (no rebinding, parameter, import, `global`,
      `del`, or second class defining the same attribute);
    * every other mention, as a bare name or as any `x.<name>` attribute, is the receiver of
      a method call `<ref>.<method>(...)`; a mention that is passed, returned, aliased, stored,
      read through `.pattern`, or left as an uncalled bound method closes nothing;
    * the name appears in no string or bytes literal (`__all__`, `getattr(obj, "<name>")`,
      `eval`, patch targets) other than a docstring, the file has no wildcard import, and it
      uses none of the reflective accessors in `_REFLECTIVE_NAMES` / `_REFLECTIVE_ATTRS`.

    The scan is deliberately scope-blind: any mention of the identifier anywhere counts, so a
    shadowing local can only make a candidate fail to resolve, never resolve wrongly.
    """
    bindings: dict[str, list[ast.Call]] = {}

    def scan_body(stmts: list[ast.stmt]) -> None:
        for st in stmts:
            if isinstance(st, ast.ClassDef):
                scan_body(st.body)
                continue
            if isinstance(st, ast.Assign) and len(st.targets) == 1:
                target, value = st.targets[0], st.value
            elif isinstance(st, ast.AnnAssign):
                target, value = st.target, st.value
            else:
                continue
            if isinstance(target, ast.Name) and isinstance(value, ast.Call) and _is_re_compile_call(value):
                bindings.setdefault(target.id, []).append(value)

    scan_body(tree.body)
    names = {
        name
        for name, calls in bindings.items()
        if len(calls) == 1 and name.startswith("_") and not name.startswith("__")
    }
    token_rx = (
        re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(n) for n in sorted(names)) + r")(?![A-Za-z0-9_])")
        if names
        else None
    )

    re_imported = False
    re_rebound = False
    blocked = False
    stores = dict.fromkeys(names, 0)
    spoiled: set[str] = set()
    references: dict[str, list[ast.AST]] = {name: [] for name in names}
    receiver_method: dict[int, str] = {}
    getattr_loads: list[int] = []
    literal_getattr: set[int] = set()
    inert_strings: set[int] = set()

    for node in _tree_walk.walk(tree):  # breadth-first: a statement is always seen before its expression
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                if node.id in names:
                    references[node.id].append(node)
                elif node.id == "getattr":
                    getattr_loads.append(id(node))
                elif node.id in _REFLECTIVE_NAMES:
                    blocked = True
            elif node.id in names:
                stores[node.id] += 1
            elif node.id == "re":
                re_rebound = True
        elif isinstance(node, ast.Attribute):
            if node.attr in names:
                if isinstance(node.ctx, ast.Load):
                    references[node.attr].append(node)
                else:
                    spoiled.add(node.attr)
            elif node.attr in _REFLECTIVE_ATTRS:
                blocked = True
        elif isinstance(node, ast.Constant):
            text = node.value.decode("latin-1") if isinstance(node.value, bytes) else node.value
            if isinstance(text, str) and id(node) not in inert_strings:
                if text in _REFLECTIVE_STRINGS:
                    blocked = True
                elif token_rx is not None:
                    spoiled.update(token_rx.findall(text))
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and isinstance(func.value, (ast.Name, ast.Attribute)):
                receiver_method[id(func.value)] = func.attr
            elif (
                isinstance(func, ast.Name)
                and func.id == "getattr"
                and not node.keywords
                and len(node.args) in (2, 3)
                and not any(isinstance(arg, ast.Starred) for arg in node.args)
                and isinstance(node.args[1], ast.Constant)
                and isinstance(node.args[1].value, str)
            ):
                literal_getattr.add(id(func))  # `getattr(x, "literal")`: the string scan covers it
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if alias.name == "*":
                    blocked = re_rebound = True
                    continue
                bound = alias.asname or (alias.name.split(".")[0] if isinstance(node, ast.Import) else alias.name)
                if bound == "re":
                    if isinstance(node, ast.Import) and alias.name == "re":
                        re_imported = True
                    else:
                        re_rebound = True
                if isinstance(node, ast.ImportFrom) and (alias.name == "getattr" or alias.name in _REFLECTIVE_NAMES):
                    blocked = True
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            inert_strings.add(id(node.value))  # a docstring or bare string statement: evaluated and dropped
        else:
            # Every other place an identifier can hide: parameters, `def`/`class` names, `except ... as`,
            # `global`/`nonlocal`, import aliases, keyword-argument names, match-pattern captures.
            binds_re = not isinstance(node, (ast.keyword, ast.alias))
            for field in node._fields:
                value = getattr(node, field, None)
                if isinstance(value, str):
                    idents = [value]
                elif isinstance(value, list):
                    idents = [item for item in value if isinstance(item, str)]
                else:
                    continue
                for ident in idents:
                    spoiled.update(part for part in ident.split(".") if part in names)
                    if binds_re and ident == "re":
                        re_rebound = True

    if any(node_id not in literal_getattr for node_id in getattr_loads):
        blocked = True

    constant_methods: dict[int, frozenset[str]] = {}
    if not blocked:
        for name in names:
            if name in spoiled or stores[name] != 1:
                continue
            methods = [receiver_method.get(id(ref)) for ref in references[name]]
            if methods and None not in methods:
                constant_methods[id(bindings[name][0])] = frozenset(m for m in methods if m is not None)
    return _RegexFileFacts(re_imported and not re_rebound, constant_methods)


def _regex_file_facts(tree: ast.Module) -> _RegexFileFacts:
    """Per-tree memo of `_collect_regex_file_facts`, kept on the tree so it lives exactly as long."""
    facts = getattr(tree, "_prism_regex_file_facts", None)
    if facts is None:
        facts = _collect_regex_file_facts(tree)
        setattr(tree, "_prism_regex_file_facts", facts)
    return facts


def _redos_tailfree_verdict(tree: ast.Module, call: ast.Call, pattern: str) -> tuple[str, tuple[str, ...]] | None:
    """How the tail-free guard (`redos_tailfree_guard`) reads a flagged `pattern` literal passed
    to `re.<func>(...)` / `regex.<func>(...)`. `_refine_tailfree_redos` asks this for every call
    behind a `redos_nested_quantifier` finding. Three answers, graded by how complete the proof is:

    * `("linear", ())`: the literal goes straight into an unanchored function, its shape is a
      `_is_tailfree_linear_repeat` and its flags are statically harmless. The call is the only
      use, so the proof is complete and there is nothing to report. (The engines clear the older
      single-atom shape themselves, so such a call never gets this far.)
    * `("latent", methods)`: the literal is compiled into a private module or class constant
      whose every reference in this file is an unanchored method call. Linear as used, but the
      constant is a named object that an importer or subclass in another file can still match
      with `fullmatch`, and one appended character makes it exponential. That part of the proof
      rests on code this scanner cannot see, so the finding stays, at low severity.
    * `None`: no guard applies and the finding keeps its full severity.

    The widened shape and the compiled-constant resolution are only argued (and measured) for
    CPython's `re`. A `regex.*` call keeps the engines' single-atom guard and nothing more.
    """
    fn = call.func
    if not (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name)):
        return None
    module, func = fn.value.id, fn.attr
    if module != "re" or not (func == "compile" or func in _UNANCHORED_RE_FUNCS):
        return None
    flags = _re_call_static_flags(call, func)
    if flags is None or not flags <= _TAILFREE_SAFE_FLAGS:
        return None
    if not (_is_tailfree_single_atomic_group(pattern) or _is_tailfree_linear_repeat(pattern, multiline="M" in flags)):
        return None
    facts = _regex_file_facts(tree)
    if not facts.re_is_stdlib:
        return None
    if func != "compile":
        return ("linear", ())
    methods = facts.constant_methods.get(id(call))
    if methods and methods <= _UNANCHORED_RE_FUNCS:
        return ("latent", tuple(sorted(methods)))
    return None


_REDOS_SCAR_TYPE = "redos_nested_quantifier"
_TAILFREE_GUARD_RULE = "redos_tailfree_guard"


def _flagged_redos_calls_by_line(tree: ast.Module) -> dict[int, list[tuple[ast.Call, str]]]:
    """The `re.<func>(<literal>)` / `regex.<func>(<literal>)` calls that the scan engines report as
    `redos_nested_quantifier`, keyed by the line the finding carries. The test is the one in
    `_defects_calls._check_call_regex_and_str`, which the native engine mirrors."""
    by_line: dict[int, list[tuple[ast.Call, str]]] = {}
    for node in _tree_walk.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if not (
            isinstance(fn, ast.Attribute)
            and isinstance(fn.value, ast.Name)
            and fn.value.id in ("re", "regex")
            and fn.attr in _RE_FUNCS
        ):
            continue
        pat_expr = node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg == "pattern"), None)
        if not (isinstance(pat_expr, ast.Constant) and isinstance(pat_expr.value, str)):
            continue
        pattern = pat_expr.value
        if _has_nested_quantifier_redos(pattern) and not (
            fn.attr in _UNANCHORED_RE_FUNCS and _is_tailfree_single_atomic_group(pattern)
        ):
            by_line.setdefault(node.lineno, []).append((node, pattern))
    return by_line


def _refine_tailfree_redos(
    findings: list[dict[str, Any]],
    sources_by_path: Mapping[str, str],
    *,
    guard_ledger: Any = None,
    _ast_cache: dict[str, ast.Module | None] | None = None,
) -> list[dict[str, Any]]:
    """Apply the tail-free guard to the `redos_nested_quantifier` findings of whichever engine ran.

    The pure-Python and the native engine both report every nested unbounded quantifier that
    their own single-atom guard does not clear. This step looks at the same calls again with the
    evidence neither engine has: the wider provably linear shape, the flags, and every use of a
    compiled constant across the file. Doing it once, here, keeps the two engines identical by
    construction. For each such finding, over every flagged call on its line:

    * any call the guard cannot clear: the finding is returned untouched, at high;
    * every call linear in place: the finding is dropped;
    * otherwise (at least one compiled constant, none unexplained): it becomes low, "latent".

    A file that this Python cannot parse, or a line on which no flagged call is found, keeps its
    finding. With `redos_tailfree_guard` disqualified in `guard_ledger` nothing is dropped or
    lowered; a finding the guard would have softened says so in its detail.

    Returns `findings` itself when nothing changes, else a new list (lowered findings keep their
    place, so the caller sorts).
    """
    if not any(f.get("scar_type") == _REDOS_SCAR_TYPE and f.get("severity") == "high" for f in findings):
        return findings
    trusted = guard_ledger is None or bool(guard_ledger.is_trusted(_TAILFREE_GUARD_RULE))
    parsed: dict[str, tuple[ast.Module, dict[int, list[tuple[ast.Call, str]]]] | None] = {}

    def parse(path: str) -> tuple[ast.Module, dict[int, list[tuple[ast.Call, str]]]] | None:
        if _ast_cache is not None and path in _ast_cache:
            tree = _ast_cache[path]
        else:
            src = sources_by_path.get(path)
            try:
                tree = ast.parse(src, filename=path) if isinstance(src, str) else None
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                tree = None
            if _ast_cache is not None and isinstance(src, str):
                _ast_cache[path] = tree
        if tree is None:
            return None
        try:
            return tree, _flagged_redos_calls_by_line(tree)
        except (RecursionError, MemoryError):
            return None

    def refine(finding: dict[str, Any]) -> dict[str, Any] | None:
        path = finding["file"]
        if path not in parsed:
            parsed[path] = parse(path)
        entry = parsed[path]
        calls = entry[1].get(finding["line"]) if entry is not None else None
        if entry is None or not calls:
            return finding
        try:
            verdicts = [(call, pattern, _redos_tailfree_verdict(entry[0], call, pattern)) for call, pattern in calls]
        except (RecursionError, MemoryError):
            return finding
        if any(verdict is None for _, _, verdict in verdicts):
            return finding
        if not trusted:
            return {**finding, "detail": finding["detail"] + f" [guard disqualified: {_TAILFREE_GUARD_RULE}]"}
        latent = [(call.col_offset, pattern, verdict[1]) for call, pattern, verdict in verdicts if verdict[0] == "latent"]
        if not latent:
            return None
        _, pattern, methods = min(latent, key=lambda item: item[0])
        uses = ", ".join(f".{meth}" for meth in methods)
        return {
            **finding,
            "severity": "low",
            "detail": (
                f"Regex pattern {pattern[:60]!r} nests unbounded quantifiers with no failing continuation: linear as used "
                f"in this file (unanchored {uses}), exponential once a tail is appended or it is matched with fullmatch "
                "(latent ReDoS CWE-1333)"
            ),
        }

    out: list[dict[str, Any]] = []
    changed = False
    for finding in findings:
        if finding.get("scar_type") == _REDOS_SCAR_TYPE and finding.get("severity") == "high":
            new = refine(finding)
            changed = changed or new is not finding
            if new is not None:
                out.append(new)
        else:
            out.append(finding)
    return out if changed else findings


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

