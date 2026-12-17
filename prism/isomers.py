"""Prism Structural Isomers, 1-WL Symmetry & Chiral Commutator Engine (Zero-Dependency Stdlib Core).

Unifies Stereochemistry (Chemistry), Gauge Invariance & Parity Violation (Physics),
1-WL Graph Color Refinement & Kendall-Tau Order Metrics (Mathematics), and
Contrapuntal Symmetry — Canon / Retrograde / Augmentation (Music) over code:

  1. **1-WL Weisfeiler-Leman Color Refinement (`wl_graph_hash`)**:
     Deterministic polynomial-time canonical structural graph fingerprint invariant
     under arbitrary vertex relabeling (local gauge symmetry), encoding explicit
     self-loop parity and edge cardinality.
  2. **Gauge-Invariant Function Fingerprinting (`fingerprint_function_structure`)**:
     Builds an alpha-normalized structural graph (iterative Python AST when parseable,
     encoding statement causality, asymmetric operand roles, and branch polarity;
     language-aware comment/string-stripped polyglot fallback otherwise) yielding:
       - ``molecular_formula``: exact multiset of structural compute atoms (order-blind).
       - ``wl_hash``: 1-WL structural hash capturing wiring & causal statement order.
       - ``op_sequence``: ordered operator contour for counterpoint/retrograde distance.
  3. **Non-Commuting Operator Commutator Audit (`audit_chiral_commutators`)**:
     Detects chiral parity inversions (``[guard, sink] != 0``) where a security/safety
     guard and its paired sensitive sink both lie on the same execution path inside a
     function, yet the sink executes BEFORE the guard (Python uses path-sensitive
     evaluation-order AST analysis handling nested calls, f-strings, mutually exclusive
     branches, and nested defs; polyglot uses language-aware tokenization).
  4. **Contrapuntal Pair Classification (`classify_counterpoint_pair`)**:
     Compares two function bodies into ``EXACT_CANON`` (gauge-equivalent clone),
     ``RETROGRADE_CHIRAL`` (same formula/operators with reversed causal parity),
     ``STRUCTURAL_ISOMER`` (same molecular formula, different 1-WL wiring),
     ``AUGMENTATION`` (one motif embedded in a padded variant), or ``DISTINCT``,
     using ``O(M log M)`` merge-sort Kendall-tau inversion counting.
  5. **Cross-File Isomer & Clone Detection (`detect_structural_isomers`)**:
     Groups gauge-equivalent clone families, structural-isomer families, and chiral
     parity inversions across a codebase while preserving exact untruncated totals.

Leaf-safe dependency rule: module-level imports ONLY Python stdlib -> guaranteed 0 cycles.
"""
from __future__ import annotations

import ast
from collections import Counter
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import textwrap
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "COMMUTATOR_PAIRS",
    "WLSignature",
    "FunctionFingerprint",
    "ChiralInversion",
    "CounterpointComparison",
    "IsomerGroup",
    "IsomerReport",
    "wl_graph_hash",
    "fingerprint_function_structure",
    "audit_chiral_commutators",
    "classify_counterpoint_pair",
    "detect_structural_isomers",
    "analyze_paths_isomers",
    "format_isomer_report",
]

# Non-commuting operator commutator pairs: (rule_id, guard_regex, sink_regex, description)
# Qualified bare eval/exec exclude attribute methods like model.eval() or regex.exec().
COMMUTATOR_PAIRS: tuple[tuple[str, re.Pattern[str], re.Pattern[str], str], ...] = (
    (
        "verify_before_import",
        re.compile(r"\b(?:verify_sha256|verify_digest|verify_signature|check_hash|verify_manifest|attest_hash)\b"),
        re.compile(
            r"(?<![\w.])(?:dlopen|__import__)\b|"
            r"\b(?:importlib\.)?(?:import_module|exec_module|spec_from_file_location)\b"
        ),
        "Import/dynamic load precedes cryptographic verification",
    ),
    (
        "auth_before_exec",
        re.compile(r"\b(?:check_auth|verify_auth|require_auth|authorize|check_permission|check_allowlist|is_allowed)\b"),
        re.compile(
            r"(?<![\w.])(?:eval|exec|execve)\b|"
            r"\b(?:subprocess\.(?:run|Popen|call|check_output|check_call)|os\.system)\b"
        ),
        "Execution sink precedes authorization/allowlist guard",
    ),
    (
        "sanitize_before_write",
        re.compile(r"\b(?:sanitize|escape_html|quote_ident|validate_path|is_safe_path|check_path_traversal|check_bounds)\b"),
        re.compile(
            r"(?<![\w.])(?:unlink|rmtree)\b|"
            r"\b(?:os\.unlink|os\.remove|os\.replace|shutil\.rmtree|shutil\.move|cursor\.execute)\b|"
            r"\.innerHTML\b"
        ),
        "Destructive/sink operation precedes validation or sanitization guard",
    ),
    (
        "kill_before_collect",
        re.compile(r"\b(?:killpg|SIGKILL|terminate_guest|stop_vm|freeze_guest)\b"),
        re.compile(r"\b(?:extract_outputs|collect_outputs|publish_atomic|publish_outputs)\b"),
        "Output collection/publish precedes guest termination/freeze",
    ),
)

_PY_SUFFIXES: frozenset[str] = frozenset({".py", ".pyi", ".pyw"})
_RUST_SUFFIXES: frozenset[str] = frozenset({".rs"})
_JS_SUFFIXES: frozenset[str] = frozenset({".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"})
_HASH_COMMENT_SUFFIXES: frozenset[str] = frozenset({".sh", ".bash", ".zsh", ".rb", ".pl", ".r", ".mk", ".yaml", ".yml", ".toml"})
_NON_CODE_SUFFIXES: frozenset[str] = frozenset({".md", ".rst", ".txt", ".adoc"})
_SKIP_EVENT_KINDS: frozenset[str] = frozenset(
    {
        "doc", "imports", "block", "const", "assign", "type", "interface", "struct", "class",
        "heading", "section", "markdown", "doc_section", "prose", "text",
    }
)
_ISOMER_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
        "target", "dist", "build", ".prism_hub", ".prism_tag_team",
    }
)

_NON_COMMUTATIVE_BINOPS = (ast.Sub, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.LShift, ast.RShift)

# Polyglot control/operator keywords for non-Python structural fingerprinting
_POLY_CONTROL_KW: dict[str, str] = {
    "if": "BRANCH", "elif": "BRANCH", "else": "BRANCH", "switch": "BRANCH", "match": "BRANCH", "case": "BRANCH",
    "for": "LOOP", "while": "LOOP", "loop": "LOOP", "do": "LOOP",
    "try": "TRY", "catch": "TRY", "except": "TRY", "finally": "TRY",
    "return": "RET", "yield": "RET", "throw": "RAISE", "raise": "RAISE", "panic": "RAISE",
    "await": "AWAIT", "async": "ASYNC", "break": "JUMP", "continue": "JUMP", "goto": "JUMP",
    "with": "CTX", "defer": "CTX", "unsafe": "UNSAFE",
}

_PHYSICAL_LINE_RX = re.compile(r"\r\n|\n|\r")

_PY_STRIP_RX = re.compile(
    r'("""(?:\\.|[^\\])*?"""|\'\'\'(?:\\.|[^\\])*?\'\'\'|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|#[^\n]*)',
    re.DOTALL,
)
# Rust: match lifetime tokens `'ident` BEFORE single-char literals `'x'` so lifetimes never swallow code!
_RUST_STRIP_RX = re.compile(
    r"(\'(?:[A-Za-z_][A-Za-z0-9_]*)(?!\')|'(?:\\.|[^'\\\n])'|\"(?:\\.|[^\"\\\n])*\"|/\*.*?\*/|//[^\n]*)",
    re.DOTALL,
)
_JS_STRIP_RX = re.compile(
    r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`|/\*.*?\*/|//[^\n]*|'
    r'(?<=[=(,:!&|?\[])\s*/(?:\\.|[^/\\\n])+/[gimsuy]*)',
    re.DOTALL,
)
_HASH_STRIP_RX = re.compile(
    r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|#[^\n]*)',
    re.DOTALL,
)
_CLIKE_STRIP_RX = re.compile(
    r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`|/\*.*?\*/|//[^\n]*)',
    re.DOTALL,
)


def _split_physical_lines(src: str) -> list[str]:
    """Split strictly on physical newlines (\\r\\n, \\n, \\r), matching `skeleton_types.split_source_lines`."""
    if not src:
        return []
    lines = _PHYSICAL_LINE_RX.split(src)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _strip_comments_and_strings(text: str, *, path: str = "snippet.py") -> str:
    """Language-aware comment & literal stripping preserving physical newlines and Rust lifetimes."""
    suffix = Path(path).suffix.lower()
    if suffix in _PY_SUFFIXES:
        rx = _PY_STRIP_RX
    elif suffix in _RUST_SUFFIXES:
        rx = _RUST_STRIP_RX
    elif suffix in _JS_SUFFIXES:
        rx = _JS_STRIP_RX
    elif suffix in _HASH_COMMENT_SUFFIXES:
        rx = _HASH_STRIP_RX
    else:
        rx = _CLIKE_STRIP_RX

    def _repl(m: re.Match[str]) -> str:
        s = m.group(0)
        # Preserve Rust lifetime tokens intact (e.g. `'a`, `'static`)
        if suffix in _RUST_SUFFIXES and s.startswith("'") and not s.endswith("'"):
            return s
        nl_cnt = s.count("\n")
        stripped = s.lstrip()
        if stripped.startswith(("#", "//", "/*")):
            return "\n" * nl_cnt
        if suffix in _JS_SUFFIXES and stripped.startswith("/"):
            return '""' + ("\n" * nl_cnt)
        return '""' + ("\n" * nl_cnt)

    return rx.sub(_repl, text)


def _normalize_edges(edges: Mapping[str, Iterable[str]]) -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    for src, dsts in edges.items():
        if not isinstance(src, str):
            raise ValueError(f"edge key must be str, got {type(src).__name__}")
        if dsts is None:
            out[src] = ()
            continue
        if isinstance(dsts, (str, bytes, bytearray)):
            raise ValueError(f"neighbors for {src!r} must be an iterable of str, not {type(dsts).__name__}")
        mat: list[str] = []
        for d in dsts:
            if not isinstance(d, str):
                raise ValueError(f"neighbor of {src!r} must be str, got {type(d).__name__}")
            mat.append(d)
        out[src] = tuple(mat)
    return out


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WLSignature:
    graph_hash: str
    vertices: int
    edges: int
    iterations: int
    color_classes: int
    directed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "graph_hash": self.graph_hash,
            "vertices": self.vertices,
            "edges": self.edges,
            "iterations": self.iterations,
            "color_classes": self.color_classes,
            "directed": self.directed,
        }


@dataclass(frozen=True)
class FunctionFingerprint:
    event_id: str
    path: str
    language: str
    op_count: int
    molecular_formula: str
    wl_hash: str
    op_sequence: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "path": self.path,
            "language": self.language,
            "op_count": self.op_count,
            "molecular_formula": self.molecular_formula,
            "wl_hash": self.wl_hash,
            "op_sequence": list(self.op_sequence[:24]),
        }


@dataclass(frozen=True)
class ChiralInversion:
    event_id: str
    path: str
    rule_id: str
    sink_token: str
    sink_line: int
    guard_token: str
    guard_line: int
    description: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "path": self.path,
            "rule_id": self.rule_id,
            "sink_token": self.sink_token,
            "sink_line": self.sink_line,
            "guard_token": self.guard_token,
            "guard_line": self.guard_line,
            "description": self.description,
        }


@dataclass(frozen=True)
class CounterpointComparison:
    classification: str  # EXACT_CANON | RETROGRADE_CHIRAL | STRUCTURAL_ISOMER | AUGMENTATION | DISTINCT
    gauge_equivalent: bool
    same_formula: bool
    formula_jaccard: float
    kendall_inversion_rate: float
    op_count_a: int
    op_count_b: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "classification": self.classification,
            "gauge_equivalent": self.gauge_equivalent,
            "same_formula": self.same_formula,
            "formula_jaccard": self.formula_jaccard,
            "kendall_inversion_rate": self.kendall_inversion_rate,
            "op_count_a": self.op_count_a,
            "op_count_b": self.op_count_b,
        }


@dataclass(frozen=True)
class IsomerGroup:
    kind: str  # "gauge_clone" | "structural_isomer"
    signature: str
    molecular_formula: str
    op_count: int
    members: tuple[str, ...]
    distinct_wl_hashes: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "signature": self.signature,
            "molecular_formula": self.molecular_formula,
            "op_count": self.op_count,
            "members": list(self.members),
            "distinct_wl_hashes": self.distinct_wl_hashes,
        }


@dataclass(frozen=True)
class IsomerReport:
    functions_analyzed: int
    gauge_clone_groups: tuple[IsomerGroup, ...]
    structural_isomer_groups: tuple[IsomerGroup, ...]
    chiral_inversions: tuple[ChiralInversion, ...]
    total_clone_groups: int | None = None
    total_clone_members: int | None = None
    total_isomer_groups: int | None = None
    total_chiral_inversions: int | None = None

    @property
    def clone_group_count(self) -> int:
        return self.total_clone_groups if self.total_clone_groups is not None else len(self.gauge_clone_groups)

    @property
    def clone_member_count(self) -> int:
        return (
            self.total_clone_members
            if self.total_clone_members is not None
            else sum(len(g.members) for g in self.gauge_clone_groups)
        )

    @property
    def isomer_group_count(self) -> int:
        return self.total_isomer_groups if self.total_isomer_groups is not None else len(self.structural_isomer_groups)

    @property
    def chiral_inversion_count(self) -> int:
        return self.total_chiral_inversions if self.total_chiral_inversions is not None else len(self.chiral_inversions)

    def to_dict(self) -> dict[str, Any]:
        return {
            "functions_analyzed": self.functions_analyzed,
            "clone_group_count": self.clone_group_count,
            "clone_member_count": self.clone_member_count,
            "isomer_group_count": self.isomer_group_count,
            "chiral_inversion_count": self.chiral_inversion_count,
            "gauge_clone_groups": [g.to_dict() for g in self.gauge_clone_groups],
            "structural_isomer_groups": [g.to_dict() for g in self.structural_isomer_groups],
            "chiral_inversions": [c.to_dict() for c in self.chiral_inversions],
        }


# ---------------------------------------------------------------------------
# 1. Exact 1-WL Weisfeiler-Leman Graph Color Refinement
# ---------------------------------------------------------------------------


def wl_graph_hash(
    edges: Mapping[str, Iterable[str]],
    *,
    node_labels: Mapping[str, str] | None = None,
    iterations: int = 4,
    directed: bool = True,
) -> WLSignature:
    """Compute a deterministic 1-WL (Weisfeiler-Leman) canonical graph color-refinement hash.

    Strictly invariant under arbitrary vertex relabeling (local gauge symmetry).
    Explicitly encodes self-loop presence and edge cardinality so loopy vs non-loopy
    regular graphs separate cleanly.
    """
    if isinstance(iterations, bool) or not isinstance(iterations, int) or iterations < 0:
        raise ValueError("iterations must be an integer >= 0")
    norm = _normalize_edges(edges)

    nodes_set: set[str] = set()
    for src, dsts in norm.items():
        nodes_set.add(src)
        nodes_set.update(dsts)
    if node_labels is not None:
        for k, v in node_labels.items():
            if not isinstance(k, str) or not isinstance(v, str):
                raise ValueError("node_labels keys and values must be str")
            nodes_set.add(k)

    nodes = sorted(nodes_set)
    n = len(nodes)
    if n == 0:
        return WLSignature(hashlib.sha256(b"wl:empty").hexdigest()[:24], 0, 0, 0, 0, bool(directed))

    idx = {nm: i for i, nm in enumerate(nodes)}
    out_adj: list[list[int]] = [[] for _ in range(n)]
    in_adj: list[list[int]] = [[] for _ in range(n)]
    has_loop = [False] * n
    edge_set: set[tuple[int, int]] = set()

    for src, dsts in norm.items():
        u = idx[src]
        for d in dsts:
            v = idx[d]
            if u == v:
                has_loop[u] = True
            if directed:
                if (u, v) not in edge_set:
                    edge_set.add((u, v))
                    out_adj[u].append(v)
                    in_adj[v].append(u)
            else:
                a, b = (u, v) if u <= v else (v, u)
                if (a, b) not in edge_set:
                    edge_set.add((a, b))
                    out_adj[a].append(b)
                    if a != b:
                        out_adj[b].append(a)

    # Initial vertex colors from explicit labels + degree profile + self-loop flag
    colors: list[str] = []
    for i, nm in enumerate(nodes):
        lbl = node_labels.get(nm, "V") if node_labels is not None else "V"
        sl_flag = int(has_loop[i])
        if directed:
            init_key = f"0|{lbl}|o{len(out_adj[i])}|i{len(in_adj[i])}|sl{sl_flag}"
        else:
            init_key = f"0|{lbl}|d{len(out_adj[i])}|sl{sl_flag}"
        colors.append(hashlib.sha256(init_key.encode("utf-8")).hexdigest()[:16])

    iters_run = 0
    for step in range(1, iterations + 1):
        iters_run = step
        next_colors: list[str] = []
        for u in range(n):
            if directed:
                out_c = ",".join(sorted(colors[v] for v in out_adj[u]))
                in_c = ",".join(sorted(colors[v] for v in in_adj[u]))
                sig = f"{step}|{colors[u]}|O[{out_c}]|I[{in_c}]"
            else:
                nb_c = ",".join(sorted(colors[v] for v in out_adj[u]))
                sig = f"{step}|{colors[u]}|N[{nb_c}]"
            next_colors.append(hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16])
        if len(set(next_colors)) == len(set(colors)) and step >= 2:
            colors = next_colors
            break
        colors = next_colors

    hist = Counter(colors)
    canon_str = "|".join(f"{c}x{cnt}" for c, cnt in sorted(hist.items()))
    g_hash = hashlib.sha256(
        f"wl1:{int(bool(directed))}:e{len(edge_set)}:{canon_str}".encode("utf-8")
    ).hexdigest()[:24]
    return WLSignature(
        graph_hash=g_hash,
        vertices=n,
        edges=len(edge_set),
        iterations=iters_run,
        color_classes=len(hist),
        directed=bool(directed),
    )


# ---------------------------------------------------------------------------
# 2. Gauge-Invariant Function Structural Fingerprinting
# ---------------------------------------------------------------------------


def _call_polarity(callee_name: str) -> str:
    """Tag security-critical non-commuting guard/sink calls while keeping ordinary calls gauge-invariant."""
    if not callee_name:
        return "CALL"
    for _, guard_rx, sink_rx, _ in COMMUTATOR_PAIRS:
        if guard_rx.search(callee_name):
            return "CALL:GUARD"
        if sink_rx.search(callee_name):
            return "CALL:SINK"
    return "CALL"


def _callee_text(func_node: ast.AST) -> str:
    parts: list[str] = []
    cur: ast.AST = func_node
    for _ in range(16):
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
            break
        if isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        else:
            return ""
    return ".".join(reversed(parts))


def _ast_atom_label(node: ast.AST) -> str | None:
    """Map a Python AST node to its alpha-invariant structural atom (ignoring names/literals,
    preserving guard/sink polarity for non-commuting operators)."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return "FN"
    if isinstance(node, ast.If):
        return "BRANCH"
    if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
        return "LOOP"
    if isinstance(node, ast.Try):
        return "TRY"
    if isinstance(node, (ast.With, ast.AsyncWith)):
        return "CTX"
    if isinstance(node, ast.Return):
        return "RET"
    if isinstance(node, (ast.Yield, ast.YieldFrom)):
        return "YIELD"
    if isinstance(node, ast.Raise):
        return "RAISE"
    if isinstance(node, ast.Assert):
        return "ASSERT"
    if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
        return "ASSIGN"
    if isinstance(node, ast.Call):
        return _call_polarity(_callee_text(node.func))
    if isinstance(node, ast.Compare):
        ops = "+".join(type(o).__name__ for o in node.ops)
        return f"CMP:{ops}"
    if isinstance(node, ast.BinOp):
        return f"BIN:{type(node.op).__name__}"
    if isinstance(node, ast.BoolOp):
        return f"BOOL:{type(node.op).__name__}"
    if isinstance(node, ast.UnaryOp):
        return f"UN:{type(node.op).__name__}"
    if isinstance(node, ast.Subscript):
        return "INDEX"
    if isinstance(node, ast.Await):
        return "AWAIT"
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
        return "COMP"
    if isinstance(node, ast.Lambda):
        return "LAMBDA"
    if isinstance(node, (ast.Break, ast.Continue)):
        return "JUMP"
    return None


def _is_docstring_expr(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def _fingerprint_python_ast(source: str, event_id: str, path: str) -> FunctionFingerprint | None:
    dedented = textwrap.dedent(source)
    try:
        tree = ast.parse(dedented)
    except (SyntaxError, RecursionError, ValueError, MemoryError):
        return None

    # Iterative alpha-invariant AST + causal sibling-order + asymmetric-role graph builder
    # (zero Python call-stack recursion -> immune to RecursionError on arbitrarily deep expressions!)
    edges: dict[str, list[str]] = {}
    labels: dict[str, str] = {}
    op_seq: list[str] = []
    counter = 0

    def _new_node(lbl: str, parent_id: str | None) -> str:
        nonlocal counter
        nid = f"n{counter}"
        counter += 1
        labels[nid] = lbl
        edges.setdefault(nid, [])
        if parent_id is not None:
            edges[parent_id].append(nid)
        return nid

    # Explicit stack frames:
    # ("node", ast_node, parent_id, seq_slot) where seq_slot = [prev_stmt_nid] for sibling chains
    # ("role", role_label, child_ast_or_list, parent_id, is_stmt_block)
    root_slot: list[str | None] = [None]
    stack: list[tuple[Any, ...]] = []
    for top in reversed(tree.body):
        stack.append(("node", top, None, root_slot))

    try:
        while stack:
            frame = stack.pop()
            kind = frame[0]
            if kind == "role":
                _, role_lbl, payload, parent_id, is_block = frame
                role_nid = _new_node(role_lbl, parent_id)
                if is_block and isinstance(payload, list):
                    blk_slot: list[str | None] = [None]
                    for item in reversed(payload):
                        if isinstance(item, ast.AST):
                            stack.append(("node", item, role_nid, blk_slot))
                elif isinstance(payload, ast.AST):
                    stack.append(("node", payload, role_nid, None))
                continue

            _, node, parent_id, seq_slot = frame
            if isinstance(node, ast.stmt) and _is_docstring_expr(node):
                continue

            lbl = _ast_atom_label(node)
            cur_id = parent_id
            if lbl is not None:
                nid = _new_node(lbl, parent_id)
                if seq_slot is not None:
                    prev_s = seq_slot[0]
                    if prev_s is not None and prev_s != nid:
                        edges.setdefault(prev_s, []).append(nid)
                    seq_slot[0] = nid
                if lbl != "FN":
                    op_seq.append(lbl)
                cur_id = nid

            # Push children in reverse so left-to-right order executes first
            child_frames: list[tuple[Any, ...]] = []
            # Asymmetric operand roles: preserve LHS vs RHS on non-commutative BinOp & Compare
            if isinstance(node, ast.BinOp) and isinstance(node.op, _NON_COMMUTATIVE_BINOPS):
                child_frames.append(("role", "ROLE:LHS", node.left, cur_id, False))
                child_frames.append(("role", "ROLE:RHS", node.right, cur_id, False))
            elif isinstance(node, ast.Compare):
                child_frames.append(("role", "ROLE:LHS", node.left, cur_id, False))
                for comp in node.comparators:
                    child_frames.append(("role", "ROLE:RHS", comp, cur_id, False))
            elif isinstance(node, ast.If):
                child_frames.append(("node", node.test, cur_id, None))
                if node.body:
                    child_frames.append(("role", "ROLE:THEN", node.body, cur_id, True))
                if node.orelse:
                    child_frames.append(("role", "ROLE:ELSE", node.orelse, cur_id, True))
            else:
                # Pass seq_slot down through wrapper nodes (e.g. ast.Expr) so bare calls connect sequentially
                passthrough_slot = seq_slot if lbl is None else None
                for field_name, value in ast.iter_fields(node):
                    if isinstance(value, list):
                        if field_name in ("body", "orelse", "finalbody", "handlers"):
                            blk_slot = [None]
                            for item in value:
                                if isinstance(item, ast.AST):
                                    child_frames.append(("node", item, cur_id, blk_slot))
                        else:
                            for item in value:
                                if isinstance(item, ast.AST):
                                    child_frames.append(("node", item, cur_id, None))
                    elif isinstance(value, ast.AST):
                        child_frames.append(("node", value, cur_id, passthrough_slot))

            for cf in reversed(child_frames):
                stack.append(cf)
    except (RecursionError, ValueError, MemoryError):
        return None

    if not op_seq:
        return FunctionFingerprint(event_id, path, "python", 0, "", wl_graph_hash({}).graph_hash, ())

    atom_hist = Counter(op_seq)
    formula = "|".join(f"{k}:{v}" for k, v in sorted(atom_hist.items()))
    wl = wl_graph_hash(edges, node_labels=labels, iterations=4, directed=True)
    return FunctionFingerprint(
        event_id=event_id,
        path=path,
        language="python",
        op_count=len(op_seq),
        molecular_formula=formula,
        wl_hash=wl.graph_hash,
        op_sequence=tuple(op_seq),
    )


def _fingerprint_polyglot(source: str, event_id: str, path: str, lang: str) -> FunctionFingerprint:
    cleaned = _strip_comments_and_strings(source, path=path)
    op_seq: list[str] = []
    combined_rx = re.compile(
        r"(?P<call>\b[A-Za-z_][A-Za-z0-9_.]*\s*\()|(?P<kw>\b[A-Za-z_][A-Za-z0-9_]*\b)|"
        r"(?P<arrow>->|=>)|(?P<op>==|!=|<=|>=|&&|\|\||<<|>>|\+=|-=|\*=|/=|[+\-*/%&|^<>]=?)"
    )
    for m in combined_rx.finditer(cleaned):
        if m.group("arrow") is not None:
            continue  # Skip type/lambda arrows (`->`, `=>`)
        if m.group("call") is not None:
            word = m.group("call")[:-1].strip()
            short = word.rsplit(".", 1)[-1]
            mapped = _POLY_CONTROL_KW.get(short)
            op_seq.append(mapped if mapped is not None else _call_polarity(word))
        elif m.group("kw") is not None:
            mapped = _POLY_CONTROL_KW.get(m.group("kw"))
            if mapped is not None:
                op_seq.append(mapped)
        elif m.group("op") is not None:
            op_s = m.group("op")
            if op_s in ("==", "!=", "<=", ">=", "<", ">"):
                op_seq.append(f"CMP:{op_s}")
            elif op_s in ("&&", "||"):
                op_seq.append(f"BOOL:{op_s}")
            elif op_s in ("+=", "-=", "*=", "/="):
                op_seq.append("ASSIGN")
            else:
                op_seq.append(f"BIN:{op_s}")

    if not op_seq:
        return FunctionFingerprint(event_id, path, lang, 0, "", wl_graph_hash({}).graph_hash, ())

    edges: dict[str, list[str]] = {}
    labels: dict[str, str] = {}
    for i, op in enumerate(op_seq):
        nid = f"p{i}"
        labels[nid] = op
        edges[nid] = []
        if i + 1 < len(op_seq):
            edges[nid].append(f"p{i + 1}")
        if i + 2 < len(op_seq):
            edges[nid].append(f"p{i + 2}")

    atom_hist = Counter(op_seq)
    formula = "|".join(f"{k}:{v}" for k, v in sorted(atom_hist.items()))
    wl = wl_graph_hash(edges, node_labels=labels, iterations=4, directed=True)
    return FunctionFingerprint(
        event_id=event_id,
        path=path,
        language=lang,
        op_count=len(op_seq),
        molecular_formula=formula,
        wl_hash=wl.graph_hash,
        op_sequence=tuple(op_seq),
    )


def fingerprint_function_structure(
    source: str,
    *,
    event_id: str = "<fn>",
    path: str = "snippet.py",
) -> FunctionFingerprint:
    """Compute alpha-invariant molecular formula, 1-WL structural hash, and operator sequence."""
    if not isinstance(source, str):
        raise ValueError(f"source must be str, got {type(source).__name__}")
    suffix = Path(path).suffix.lower()
    if suffix in _PY_SUFFIXES:
        ast_fp = _fingerprint_python_ast(source, event_id, path)
        if ast_fp is not None:
            return ast_fp
        return _fingerprint_polyglot(source, event_id, path, "python")
    lang = suffix.lstrip(".") or "text"
    return _fingerprint_polyglot(source, event_id, path, lang)


# ---------------------------------------------------------------------------
# 3. Non-Commuting Operator Commutator Audit (Chiral Parity Inversions)
# ---------------------------------------------------------------------------


def _audit_python_ast_chiral(
    source: str,
    *,
    event_id: str,
    path: str,
    base_line: int,
) -> tuple[ChiralInversion, ...] | None:
    """Path-sensitive, evaluation-order AST commutator audit for Python functions.

    - Visits call arguments BEFORE the enclosing call (`check_auth(eval(x))` -> sink before guard;
      `eval(check_auth())` -> guard before sink).
    - Visits f-string `FormattedValue` expressions.
    - Ignores `def <name>(...)` declaration headers and skips uncalled nested `def`/`class` bodies.
    - Respects mutually exclusive `if`/`else` branches so a sink in `if` is never falsely paired
      with a guard that only lives in `else`.
    """
    dedented = textwrap.dedent(source)
    try:
        tree = ast.parse(dedented)
    except (SyntaxError, RecursionError, ValueError, MemoryError):
        return None

    # Determine target statement list: if top-level is a single function def, audit its body only
    if len(tree.body) == 1 and isinstance(tree.body[0], (ast.FunctionDef, ast.AsyncFunctionDef)):
        stmts: list[ast.stmt] = list(tree.body[0].body)
    else:
        stmts = list(tree.body)

    # Extract ordered (role_kind, rule_id, token, lineno) for an expression in true Python evaluation order
    def _eval_expr_ops(expr: ast.AST | None) -> list[tuple[str, str, str, int]]:
        if expr is None:
            return []
        ops: list[tuple[str, str, str, int]] = []
        # Post-order iterative stack for exact argument-before-call evaluation order
        estk: list[tuple[ast.AST, bool]] = [(expr, False)]
        while estk:
            node, expanded = estk.pop()
            if isinstance(node, (ast.Lambda, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue  # Uncalled inner scope
            if not expanded:
                estk.append((node, True))
                # Push children in reverse evaluation order
                if isinstance(node, ast.Call):
                    for kw in reversed(node.keywords):
                        estk.append((kw.value, False))
                    for arg in reversed(node.args):
                        estk.append((arg, False))
                    estk.append((node.func, False))
                else:
                    children = list(ast.iter_child_nodes(node))
                    for ch in reversed(children):
                        estk.append((ch, False))
            else:
                ln = base_line + max(0, int(getattr(node, "lineno", 1)) - 1)
                if isinstance(node, ast.Call):
                    callee = _callee_text(node.func)
                    if callee:
                        for rule_id, guard_rx, sink_rx, _ in COMMUTATOR_PAIRS:
                            mg = guard_rx.search(callee)
                            if mg is not None:
                                ops.append(("guard", rule_id, mg.group(0), ln))
                            ms = sink_rx.search(callee)
                            if ms is not None:
                                ops.append(("sink", rule_id, ms.group(0), ln))
                elif isinstance(node, ast.Name):
                    # Catch bare symbol guards like SIGKILL passed as argument
                    for rule_id, guard_rx, _, _ in COMMUTATOR_PAIRS:
                        if node.id == "SIGKILL" and guard_rx.search(node.id):
                            ops.append(("guard", rule_id, node.id, ln))
                elif isinstance(node, ast.Attribute) and node.attr == "innerHTML":
                    ops.append(("sink", "sanitize_before_write", ".innerHTML", ln))
        return ops

    # Path-sensitive state per rule:
    # - guarded: bool (a guard has executed on all paths reaching here)
    # - unguarded_sink: (sink_tok, sink_line) | None (an unguarded sink ran earlier on a live path)
    # - found: dict[rule_id, ChiralInversion]
    found: dict[str, ChiralInversion] = {}
    desc_by_rule = {r: d for r, _, _, d in COMMUTATOR_PAIRS}

    def _apply_ops(
        ops: Sequence[tuple[str, str, str, int]],
        guarded: dict[str, bool],
        unguarded_sink: dict[str, tuple[str, int] | None],
    ) -> None:
        for role, rule_id, tok, ln in ops:
            if role == "guard":
                if not guarded.get(rule_id, False) and unguarded_sink.get(rule_id) is not None:
                    if rule_id not in found:
                        s_tok, s_ln = unguarded_sink[rule_id]  # type: ignore[misc]
                        found[rule_id] = ChiralInversion(
                            event_id=event_id,
                            path=path,
                            rule_id=rule_id,
                            sink_token=s_tok,
                            sink_line=s_ln,
                            guard_token=tok,
                            guard_line=ln,
                            description=desc_by_rule[rule_id],
                        )
                guarded[rule_id] = True
            elif role == "sink":
                if not guarded.get(rule_id, False) and unguarded_sink.get(rule_id) is None:
                    unguarded_sink[rule_id] = (tok, ln)

    def _walk_stmts(
        block: Sequence[ast.stmt],
        guarded: dict[str, bool],
        unguarded_sink: dict[str, tuple[str, int] | None],
        depth: int = 0,
    ) -> tuple[dict[str, bool], dict[str, tuple[str, int] | None]]:
        if depth > 64:
            return guarded, unguarded_sink
        g = dict(guarded)
        us = dict(unguarded_sink)
        for st in block:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue  # Nested uncalled definitions do not execute inline
            if isinstance(st, ast.If):
                _apply_ops(_eval_expr_ops(st.test), g, us)
                g_t, us_t = _walk_stmts(st.body, g, us, depth + 1)
                if st.orelse:
                    g_e, us_e = _walk_stmts(st.orelse, g, us, depth + 1)
                    # Merge mutually exclusive branches: guarded only if BOTH branches guard;
                    # unguarded sink survives if EITHER branch left one unguarded.
                    for rule_id, _, _, _ in COMMUTATOR_PAIRS:
                        g[rule_id] = g_t.get(rule_id, False) and g_e.get(rule_id, False)
                        us[rule_id] = us_t.get(rule_id) or us_e.get(rule_id)
                else:
                    # Without else, the `if` body may be skipped; keep conservative pre-if guard state
                    for rule_id, _, _, _ in COMMUTATOR_PAIRS:
                        g[rule_id] = g.get(rule_id, False)
                        us[rule_id] = us.get(rule_id) or us_t.get(rule_id)
            elif isinstance(st, (ast.For, ast.AsyncFor)):
                _apply_ops(_eval_expr_ops(st.iter), g, us)
                g, us = _walk_stmts(st.body, g, us, depth + 1)
                if st.orelse:
                    g, us = _walk_stmts(st.orelse, g, us, depth + 1)
            elif isinstance(st, ast.While):
                _apply_ops(_eval_expr_ops(st.test), g, us)
                g, us = _walk_stmts(st.body, g, us, depth + 1)
                if st.orelse:
                    g, us = _walk_stmts(st.orelse, g, us, depth + 1)
            elif isinstance(st, (ast.With, ast.AsyncWith)):
                for item in st.items:
                    _apply_ops(_eval_expr_ops(item.context_expr), g, us)
                g, us = _walk_stmts(st.body, g, us, depth + 1)
            elif isinstance(st, ast.Try):
                g_b, us_b = _walk_stmts(st.body, g, us, depth + 1)
                for h in st.handlers:
                    _walk_stmts(h.body, g, us, depth + 1)
                if st.orelse:
                    g_b, us_b = _walk_stmts(st.orelse, g_b, us_b, depth + 1)
                g, us = g_b, us_b
                if st.finalbody:
                    g, us = _walk_stmts(st.finalbody, g, us, depth + 1)
            else:
                # Simple statement: evaluate child expressions in order
                for ch in ast.iter_child_nodes(st):
                    _apply_ops(_eval_expr_ops(ch), g, us)
        return g, us

    try:
        _walk_stmts(stmts, {}, {})
    except RecursionError:
        return None
    return tuple(found.values())


def audit_chiral_commutators(
    source: str,
    *,
    event_id: str = "<fn>",
    path: str = "snippet.py",
    base_line: int = 1,
) -> tuple[ChiralInversion, ...]:
    """Detect non-commuting operator parity inversions (``sink`` strictly before first ``guard``)
    inside a single function body. Uses path-sensitive AST evaluation order for Python and
    language-aware stripped body scanning for polyglot sources."""
    if not isinstance(source, str):
        raise ValueError(f"source must be str, got {type(source).__name__}")
    if isinstance(base_line, bool) or not isinstance(base_line, int) or base_line < 1:
        raise ValueError("base_line must be an integer >= 1")

    suffix = Path(path).suffix.lower()
    if suffix in _NON_CODE_SUFFIXES:
        return ()

    if suffix in _PY_SUFFIXES:
        ast_invs = _audit_python_ast_chiral(source, event_id=event_id, path=path, base_line=base_line)
        if ast_invs is not None:
            return ast_invs

    cleaned = _strip_comments_and_strings(source, path=path)

    # Skip function signature header (e.g. `fn unlink(...) {` or `def unlink(...):`) so a wrapper
    # named after a sink never triggers a false inversion on line 1!
    body_offset = 0
    m_sig = re.match(r"^\s*(?:(?:pub|export|async|static|inline|unsafe|extern)\s+)*(?:def|fn|function|func)\s+[^{:\n]+[{\n:]", cleaned)
    if m_sig is not None:
        body_offset = m_sig.end()

    line_starts = [0]
    for idx_ch, ch in enumerate(cleaned):
        if ch == "\n":
            line_starts.append(idx_ch + 1)

    def _offset_to_line(pos: int) -> int:
        lo, hi = 0, len(line_starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if line_starts[mid] <= pos:
                lo = mid
            else:
                hi = mid - 1
        return base_line + lo

    inversions: list[ChiralInversion] = []
    for rule_id, guard_rx, sink_rx, desc in COMMUTATOR_PAIRS:
        first_guard = guard_rx.search(cleaned, body_offset)
        first_sink = sink_rx.search(cleaned, body_offset)
        if first_guard is None or first_sink is None:
            continue
        if first_sink.start() < first_guard.start():
            inversions.append(
                ChiralInversion(
                    event_id=event_id,
                    path=path,
                    rule_id=rule_id,
                    sink_token=first_sink.group(0),
                    sink_line=_offset_to_line(first_sink.start()),
                    guard_token=first_guard.group(0),
                    guard_line=_offset_to_line(first_guard.start()),
                    description=desc,
                )
            )
    return tuple(inversions)


# ---------------------------------------------------------------------------
# 4. Contrapuntal Pair Classification (Canon / Retrograde / Isomer / Augmentation)
# ---------------------------------------------------------------------------


def _count_inversions_mergesort(arr: list[int]) -> int:
    """Exact O(M log M) inversion count via iterative bottom-up merge sort (zero recursion)."""
    n = len(arr)
    if n < 2:
        return 0
    work = arr[:]
    buf = [0] * n
    invs = 0
    width = 1
    while width < n:
        for left in range(0, n, 2 * width):
            mid = min(left + width, n)
            right = min(left + 2 * width, n)
            i, j, k = left, mid, left
            while i < mid and j < right:
                if work[i] <= work[j]:
                    buf[k] = work[i]
                    i += 1
                else:
                    buf[k] = work[j]
                    invs += mid - i
                    j += 1
                k += 1
            while i < mid:
                buf[k] = work[i]
                i += 1
                k += 1
            while j < right:
                buf[k] = work[j]
                j += 1
                k += 1
            work[left:right] = buf[left:right]
        width *= 2
    return invs


def _kendall_inversion_rate(seq_a: Sequence[str], seq_b: Sequence[str]) -> float:
    """Normalized Kendall-tau inversion rate on the matched occurrence subsequence in ``[0, 1]``
    in ``O(M log M)`` time."""
    if len(seq_a) == len(seq_b) and tuple(seq_a) == tuple(seq_b):
        return 0.0
    pos_b: dict[str, list[int]] = {}
    for i, op in enumerate(seq_b):
        pos_b.setdefault(op, []).append(i)
    cursors: dict[str, int] = {}
    mapped: list[int] = []
    for op in seq_a:
        lst = pos_b.get(op)
        if not lst:
            continue
        c = cursors.get(op, 0)
        if c < len(lst):
            mapped.append(lst[c])
            cursors[op] = c + 1
    m = len(mapped)
    if m < 2:
        return 0.0
    invs = _count_inversions_mergesort(mapped)
    return invs / (m * (m - 1) / 2.0)


def _is_subsequence(short_seq: Sequence[str], long_seq: Sequence[str]) -> bool:
    it = iter(long_seq)
    return all(any(item == x for item in it) for x in short_seq)


def classify_counterpoint_pair(
    source_a: str,
    source_b: str,
    *,
    path_a: str = "a.py",
    path_b: str = "b.py",
) -> CounterpointComparison:
    """Classify structural symmetry between two functions using Music/Chemistry/Physics lenses:
    ``EXACT_CANON``, ``RETROGRADE_CHIRAL``, ``STRUCTURAL_ISOMER``, ``AUGMENTATION``, or ``DISTINCT``."""
    fp_a = fingerprint_function_structure(source_a, event_id="a", path=path_a)
    fp_b = fingerprint_function_structure(source_b, event_id="b", path=path_b)

    ca = Counter(fp_a.op_sequence)
    cb = Counter(fp_b.op_sequence)
    inter = sum((ca & cb).values())
    union = sum((ca | cb).values())
    jaccard = (inter / union) if union > 0 else 1.0

    same_formula = bool(fp_a.molecular_formula) and (fp_a.molecular_formula == fp_b.molecular_formula)
    gauge_eq = bool(fp_a.op_count > 0) and (fp_a.wl_hash == fp_b.wl_hash) and same_formula
    inv_rate = _kendall_inversion_rate(fp_a.op_sequence, fp_b.op_sequence)

    if gauge_eq:
        cls = "EXACT_CANON"
    elif same_formula:
        if inv_rate >= 0.5:
            cls = "RETROGRADE_CHIRAL"
        else:
            cls = "STRUCTURAL_ISOMER"
    elif (
        fp_a.op_count >= 3
        and fp_b.op_count >= 3
        and fp_a.op_count != fp_b.op_count
        and jaccard >= 0.5
        and (
            _is_subsequence(fp_a.op_sequence, fp_b.op_sequence)
            if fp_a.op_count < fp_b.op_count
            else _is_subsequence(fp_b.op_sequence, fp_a.op_sequence)
        )
    ):
        cls = "AUGMENTATION"
    else:
        cls = "DISTINCT"

    return CounterpointComparison(
        classification=cls,
        gauge_equivalent=gauge_eq,
        same_formula=same_formula,
        formula_jaccard=round(jaccard, 4),
        kendall_inversion_rate=round(inv_rate, 4),
        op_count_a=fp_a.op_count,
        op_count_b=fp_b.op_count,
    )


# ---------------------------------------------------------------------------
# 5. Cross-File Isomer, Clone & Chiral Inversion Detector
# ---------------------------------------------------------------------------


def detect_structural_isomers(
    events: Sequence[Any],
    sources_by_path: Mapping[str, str],
    *,
    min_ops: int = 5,
    top_k: int | None = 12,
) -> IsomerReport:
    """Group gauge-equivalent clones, structural isomers, and chiral commutator inversions across events.

    Always computes exact untruncated totals before slicing preview tuples to ``top_k``
    (pass ``top_k=None`` to retain all groups and inversions without truncation).
    """
    if isinstance(min_ops, bool) or not isinstance(min_ops, int) or min_ops < 1:
        raise ValueError("min_ops must be an integer >= 1")
    if top_k is not None and (isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1):
        raise ValueError("top_k must be None or an integer >= 1")

    lines_by_path: dict[str, list[str]] = {
        p: _split_physical_lines(src) for p, src in sources_by_path.items() if isinstance(src, str)
    }

    fps: list[FunctionFingerprint] = []
    chiral_all: list[ChiralInversion] = []
    seen_eids: set[str] = set()

    for ev in events:
        eid = getattr(ev, "event_id", "")
        kind = str(getattr(ev, "kind", "") or "").lower()
        if not isinstance(eid, str) or not eid or eid in seen_eids:
            continue
        if kind in _SKIP_EVENT_KINDS:
            continue
        seen_eids.add(eid)
        path = str(getattr(ev, "path", "") or "")
        if Path(path).suffix.lower() in _NON_CODE_SUFFIXES:
            continue
        file_lines = lines_by_path.get(path)
        if not file_lines:
            continue
        raw_s = getattr(ev, "start_line", 1)
        raw_e = getattr(ev, "end_line", raw_s)
        s_ln = raw_s if isinstance(raw_s, int) and not isinstance(raw_s, bool) else 1
        e_ln = raw_e if isinstance(raw_e, int) and not isinstance(raw_e, bool) else s_ln
        if s_ln < 1 or e_ln < s_ln or s_ln > len(file_lines):
            continue
        snippet = "\n".join(file_lines[s_ln - 1 : min(e_ln, len(file_lines))])
        if not snippet.strip():
            continue

        chiral_all.extend(audit_chiral_commutators(snippet, event_id=eid, path=path, base_line=s_ln))

        fp = fingerprint_function_structure(snippet, event_id=eid, path=path)
        if fp.op_count >= min_ops:
            fps.append(fp)

    by_wl: dict[tuple[str, str], list[FunctionFingerprint]] = {}
    for fp in fps:
        by_wl.setdefault((fp.wl_hash, fp.molecular_formula), []).append(fp)

    clone_groups: list[IsomerGroup] = []
    for (wl_h, formula), grp in by_wl.items():
        if len(grp) >= 2:
            members = tuple(sorted(g.event_id for g in grp))
            clone_groups.append(
                IsomerGroup(
                    kind="gauge_clone",
                    signature=wl_h,
                    molecular_formula=formula,
                    op_count=grp[0].op_count,
                    members=members,
                    distinct_wl_hashes=1,
                )
            )
    clone_groups.sort(key=lambda g: (-len(g.members), -g.op_count, g.members[0]))

    by_formula: dict[str, list[FunctionFingerprint]] = {}
    for fp in fps:
        by_formula.setdefault(fp.molecular_formula, []).append(fp)

    isomer_groups: list[IsomerGroup] = []
    for formula, grp in by_formula.items():
        wl_set = {g.wl_hash for g in grp}
        if len(wl_set) >= 2:
            members = tuple(sorted(g.event_id for g in grp))
            isomer_groups.append(
                IsomerGroup(
                    kind="structural_isomer",
                    signature=hashlib.sha256(formula.encode("utf-8")).hexdigest()[:16],
                    molecular_formula=formula,
                    op_count=grp[0].op_count,
                    members=members,
                    distinct_wl_hashes=len(wl_set),
                )
            )
    isomer_groups.sort(key=lambda g: (-g.distinct_wl_hashes, -len(g.members), -g.op_count, g.members[0]))

    chiral_all.sort(key=lambda c: (c.path, c.sink_line, c.rule_id, c.event_id))
    tot_clones = len(clone_groups)
    tot_clone_mems = sum(len(g.members) for g in clone_groups)
    tot_isos = len(isomer_groups)
    tot_chirals = len(chiral_all)

    if top_k is not None:
        clone_out = tuple(clone_groups[:top_k])
        iso_out = tuple(isomer_groups[:top_k])
        chiral_out = tuple(chiral_all[:top_k])
    else:
        clone_out = tuple(clone_groups)
        iso_out = tuple(isomer_groups)
        chiral_out = tuple(chiral_all)

    return IsomerReport(
        functions_analyzed=len(fps),
        gauge_clone_groups=clone_out,
        structural_isomer_groups=iso_out,
        chiral_inversions=chiral_out,
        total_clone_groups=tot_clones,
        total_clone_members=tot_clone_mems,
        total_isomer_groups=tot_isos,
        total_chiral_inversions=tot_chirals,
    )


# ---------------------------------------------------------------------------
# End-to-End CLI Analyzer & Formatter
# ---------------------------------------------------------------------------


def analyze_paths_isomers(
    paths: Sequence[str | Path],
    *,
    min_ops: int = 5,
    top_k: int = 12,
) -> dict[str, Any]:
    """End-to-end Structural Isomer, Gauge Clone & Chiral Commutator audit over paths."""
    if isinstance(min_ops, bool) or not isinstance(min_ops, int) or min_ops < 1:
        raise ValueError("min_ops must be an integer >= 1")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")
    from prism.skeleton import (
        SUPPORTED_SKELETON_FILENAMES,
        SUPPORTED_SKELETON_SUFFIXES,
        extract_skeleton,
    )

    sources: dict[str, str] = {}
    all_events = []
    seen_files: set[Path] = set()
    unreadable_paths: list[str] = []

    def _walk_err(err: OSError) -> None:
        bad_p = getattr(err, "filename", None)
        unreadable_paths.append(str(bad_p) if bad_p else str(err))

    for raw_p in paths:
        p = Path(raw_p)
        targets: list[Path] = []
        if p.is_file():
            targets.append(p)
        elif p.is_dir():
            for root_dir, dirnames, filenames in os.walk(p, followlinks=False, onerror=_walk_err):
                dirnames[:] = sorted(
                    d for d in dirnames if d not in _ISOMER_SKIP_DIRS and not d.startswith(".")
                )
                for fn in sorted(filenames):
                    fp = Path(root_dir) / fn
                    if not fp.is_symlink() and (
                        fp.suffix.lower() in SUPPORTED_SKELETON_SUFFIXES
                        or fn in SUPPORTED_SKELETON_FILENAMES
                    ):
                        targets.append(fp)
        else:
            unreadable_paths.append(str(raw_p))

        for fp in targets:
            try:
                resolved = fp.resolve()
            except OSError:
                unreadable_paths.append(str(fp))
                continue
            if resolved in seen_files:
                continue
            seen_files.add(resolved)
            rel = str(fp)
            try:
                src = fp.read_text(encoding="utf-8", errors="replace")
            except OSError:
                unreadable_paths.append(rel)
                continue
            sources[rel] = src
            all_events.extend(extract_skeleton(src, rel))

    rep = detect_structural_isomers(all_events, sources, min_ops=min_ops, top_k=top_k)
    return {
        "ok": True,
        "files_analyzed": len(sources),
        "symbols_analyzed": len(all_events),
        "unreadable_paths": unreadable_paths,
        **rep.to_dict(),
    }


def format_isomer_report(report: Mapping[str, Any]) -> str:
    """Format a compact human-readable Structural Isomer, Gauge Clone & Chiral Commutator report."""
    lines = [
        f"# PRISM STRUCTURAL ISOMERS & CHIRAL SYMMETRY | files={report['files_analyzed']} | funcs={report['functions_analyzed']}",
        f"  Gauge Clones (Exact Canon) : {report['clone_group_count']} group(s) ({report['clone_member_count']} functions)",
        f"  Structural Isomers         : {report['isomer_group_count']} family(ies) (same atoms, different 1-WL wiring)",
        f"  Chiral Parity Inversions   : {report['chiral_inversion_count']} [guard, sink] order inversion(s)",
    ]
    clones = report.get("gauge_clone_groups", [])
    if clones:
        lines.append("\n## Gauge-Equivalent Clone Families (Exact 1-WL Canon)")
        for g in clones[:8]:
            mems = ", ".join(g["members"][:5])
            extra = f" (+{len(g['members']) - 5} more)" if len(g["members"]) > 5 else ""
            lines.append(f"  [{g['signature'][:10]} | {g['op_count']} ops] {mems}{extra}")
    isos = report.get("structural_isomer_groups", [])
    if isos:
        lines.append("\n## Structural Isomer Families (Same Formula, Distinct 1-WL Topology)")
        for g in isos[:6]:
            mems = ", ".join(g["members"][:5])
            lines.append(f"  [{g['distinct_wl_hashes']} topologies | {g['op_count']} ops] {mems}")
    chirals = report.get("chiral_inversions", [])
    if chirals:
        lines.append("\n## Chiral Parity Inversions (Sink Precedes Guard)")
        for c in chirals[:8]:
            lines.append(
                f"  [{c['rule_id']}] {c['event_id']} | sink `{c['sink_token']}` L{c['sink_line']} BEFORE guard `{c['guard_token']}` L{c['guard_line']}"
            )
    return "\n".join(lines)
