"""Self-healing static analyzer and multi-domain doctor for Prism `.ac` contracts.

Wraps ``parse_domains``, ``parse``, ``combine``, ``compile_release``, and ``evidence``
to surface actionable syntax rewrites, 1-hop counterfactual axis sensitivity,
structural/modeling smells, posture calibration, and copy-pasteable hole stubs
without altering core parser or compression semantics.
"""
from __future__ import annotations

import ast
from decimal import Decimal, InvalidOperation
import difflib
from fractions import Fraction
import hashlib
from itertools import islice, product
import json
import math
import re
from typing import Any

from prism.skeleton_types import split_source_lines

from .compiler import compile_release, formula
from .evidence import output_invariants, probe_empty_space, rule_compression
from .syntax import MAX_CASES, _identity, _value as _syntax_value, combine, parse, parse_domains

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_CLAUSE_RE = re.compile(r"^(for|given|default|expect)\s+([A-Za-z0-9_-]+)\s*(in|=)\s*(.+)$")
_CONSTANTS = frozenset({"true", "false", "null"})
_PYTHON_CONST_MAP = {"True": "true", "False": "false", "None": "null"}
_CMP_OP_STR = {
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Is: "is",
    ast.IsNot: "is not",
    ast.In: "in",
    ast.NotIn: "not in",
}
_NUMERIC_LAW_FORMS = frozenset({
    "polynomial",
    "guarded",
    "rational",
    "mod_affine",
    "div_affine",
    "piecewise",
    "minmax",
    "remainder",
    "quotient",
})
_HEADROOM_NODES_LIMIT = 150
_HEADROOM_NODES_WARN = 112
_HEADROOM_CHARS_LIMIT = 1024
_HEADROOM_CHARS_WARN = 768
_HEADROOM_CASES_WARN = 5000


def _to_snake(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_]+", "_", name)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s).lower()
    s = re.sub(r"_+", "_", s).strip("_")
    if not s or not s[0].isalpha():
        s = "x_" + s if s else "name"
    return s


def _safe_field_name(name: str) -> str:
    cand = _to_snake(name)
    return f"is_{cand}" if cand in _CONSTANTS else cand


def _ac_literal(v) -> str:
    if type(v) is Fraction:
        return str(v)
    if isinstance(v, dict) and list(v.keys()) == ["$rational"] and isinstance(v["$rational"], str):
        return v["$rational"]
    if type(v) is bool:
        return "true" if v else "false"
    if v is None:
        return "null"
    if type(v) is int:
        return str(v)
    return json.dumps(v, ensure_ascii=False)


def _json_safe_value(v: Any) -> Any:
    """Convert exact ``Fraction`` scalars into JSON-native ``{"$rational": ...}`` tags."""
    if type(v) is Fraction:
        return {"$rational": str(v)}
    if isinstance(v, dict):
        return {k: _json_safe_value(val) for k, val in v.items()}
    if isinstance(v, list):
        return [_json_safe_value(item) for item in v]
    if isinstance(v, tuple):
        return [_json_safe_value(item) for item in v]
    return v


def _float_token_to_rational_hint(raw_token: str | None, fallback_val: float) -> tuple[str, str | None]:
    """Convert an exact float source token (without binary-float rounding) to an `.ac` rational hint."""
    tok = raw_token.strip() if isinstance(raw_token, str) and raw_token.strip() else str(fallback_val)
    try:
        dec = Decimal(tok.replace("_", ""))
    except (InvalidOperation, ValueError):
        if not math.isfinite(fallback_val):
            return tok, None
        try:
            dec = Decimal(str(fallback_val))
        except InvalidOperation:
            return tok, None
    if not dec.is_finite():
        return tok, None
    exp = dec.as_tuple().exponent
    if not isinstance(exp, int) or abs(exp) > 512:
        return tok, None
    try:
        frac = Fraction(dec)
    except (ValueError, ZeroDivisionError, OverflowError):
        return tok, None
    if max(frac.numerator.bit_length(), frac.denominator.bit_length()) > 512:
        return tok, None
    if frac.denominator == 1:
        return tok, str(frac.numerator)
    return tok, f"({frac.numerator}/{frac.denominator})"


def _strip_inline_comment(line: str) -> tuple[str, bool]:
    """Return (text_before_comment, had_inline_comment) ignoring `#` inside quotes."""
    in_quote = None
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_quote:
            if ch == "\\":
                escaped = True
            elif ch == in_quote:
                in_quote = None
            continue
        if ch in ("'", '"'):
            in_quote = ch
        elif ch == "#":
            return line[:idx].rstrip(), True
    return line.rstrip(), False


def _domain_start_lines(text: str) -> dict[str, int]:
    """Map each valid `domain <name>` block in *text* to its 1-based line number."""
    raw_lines = split_source_lines(text.removeprefix("\ufeff"))
    starts: dict[str, int] = {}
    for lineno, line in enumerate(raw_lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("domain "):
            parts = stripped.split()
            if len(parts) == 2 and _NAME_RE.fullmatch(parts[1]) and parts[1] not in starts:
                starts[parts[1]] = lineno
    return starts


def _finding(
    code: str,
    severity: str,
    message: str,
    fix: str,
    *,
    domain: str | None = None,
    law: str | None = None,
    line: int | None = None,
) -> dict:
    return {
        "code": code,
        "severity": severity,
        "domain": domain,
        "law": law,
        "line": line,
        "message": message,
        "fix": fix,
    }


def _is_runtime_str_add(node: ast.AST, row: dict) -> bool:
    """Return True iff the exact subexpression throwing 'arithmetic needs numbers' is string `+`."""
    if isinstance(node, ast.IfExp):
        try:
            cond = _syntax_value(node.test, row)
        except (ValueError, ArithmeticError, TypeError):
            return _is_runtime_str_add(node.test, row)
        if type(cond) is not bool:
            return False
        return _is_runtime_str_add(node.body if cond else node.orelse, row)
    if isinstance(node, ast.BinOp):
        try:
            lv = _syntax_value(node.left, row)
        except (ValueError, ArithmeticError, TypeError):
            return _is_runtime_str_add(node.left, row)
        try:
            rv = _syntax_value(node.right, row)
        except (ValueError, ArithmeticError, TypeError):
            return _is_runtime_str_add(node.right, row)
        return isinstance(node.op, ast.Add) and (isinstance(lv, str) or isinstance(rv, str))
    if isinstance(node, ast.UnaryOp):
        return _is_runtime_str_add(node.operand, row)
    if isinstance(node, ast.BoolOp):
        for part in node.values:
            try:
                val = _syntax_value(part, row)
            except (ValueError, ArithmeticError, TypeError):
                return _is_runtime_str_add(part, row)
            if type(val) is not bool:
                return False
            if val == isinstance(node.op, ast.Or):
                return False
        return False
    if isinstance(node, ast.Compare):
        try:
            _syntax_value(node.left, row)
        except (ValueError, ArithmeticError, TypeError):
            return _is_runtime_str_add(node.left, row)
        for comp in node.comparators:
            try:
                _syntax_value(comp, row)
            except (ValueError, ArithmeticError, TypeError):
                return _is_runtime_str_add(comp, row)
        return False
    if isinstance(node, ast.List):
        for elt in node.elts:
            try:
                _syntax_value(elt, row)
            except (ValueError, ArithmeticError, TypeError):
                return _is_runtime_str_add(elt, row)
        return False
    return False


def _inspect_expression_issue(
    expr_src: str,
    known_inputs: set[str],
    prior_outputs: set[str],
) -> tuple[str, str] | None:
    """Return (message, fix) for a known `.ac` expression mistake, or None."""
    code, had_comment = _strip_inline_comment(expr_src)
    if not code.strip():
        return ("Empty expression.", "Provide a valid literal, field name, arithmetic, or boolean expression.")
    if len(expr_src) > _HEADROOM_CHARS_LIMIT:
        return (
            f"Expression length {len(expr_src)} exceeds the {_HEADROOM_CHARS_LIMIT}-char limit.",
            "Split the law into sibling laws with `where` guards or separate domains.",
        )
    try:
        tree = ast.parse(code, mode="eval").body
    except SyntaxError as exc:
        if had_comment:
            return (
                f"Invalid expression syntax near inline comment ({exc.msg}).",
                "Move `# ...` comments onto their own line above the clause.",
            )
        return (
            f"Expression syntax error: {exc.msg}.",
            "Use Python-style expressions with `.ac` literals (`true`, `false`, `null`, integers, quoted strings, `if ... else ...`).",
        )

    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > _HEADROOM_NODES_LIMIT:
        return (
            f"Expression has {node_count} AST nodes (limit is {_HEADROOM_NODES_LIMIT}).",
            "Split nested conditionals into multiple sibling laws with `where` filters.",
        )

    def _fmt_subexpr(sub) -> str:
        raw = ast.get_source_segment(code, sub) if hasattr(ast, "get_source_segment") else None
        s = raw.strip() if isinstance(raw, str) and raw.strip() else (ast.unparse(sub) if hasattr(ast, "unparse") else "x")
        if isinstance(sub, (ast.IfExp, ast.BoolOp, ast.Compare)) or (
            isinstance(sub, ast.UnaryOp) and isinstance(sub.op, ast.Not)
        ):
            return f"({s})"
        return s

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and type(node.value) is float:
            raw_tok = ast.get_source_segment(code, node) if hasattr(ast, "get_source_segment") else None
            disp, rat = _float_token_to_rational_hint(raw_tok, node.value)
            if rat is None:
                return (
                    f"Non-finite or out-of-range float literal `{disp}` is not allowed in `.ac`.",
                    "Replace with a finite integer or exact rational within the 512-bit `.ac` scalar limit, or model overflow as an explicit string/Boolean regime.",
                )
            return (
                f"Float literal `{disp}` is not allowed in `.ac` (exact rationals only).",
                f"Rewrite `{disp}` as exact rational `{rat}` (or scale inputs to integers).",
            )
        if isinstance(node, ast.Constant) and (type(node.value) is bool or node.value is None):
            py_name = repr(node.value)
            low = _PYTHON_CONST_MAP[py_name]
            return (
                f"Python literal `{py_name}` is not a valid `.ac` constant.",
                f"Replace `{py_name}` with lowercase `{low}`.",
            )
        if isinstance(node, ast.Compare):
            if any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
                lhs = _fmt_subexpr(node.left)
                is_not = any(isinstance(op, ast.NotIn) for op in node.ops)
                op_s = "!=" if is_not else "=="
                join_s = " and " if is_not else " or "
                if len(node.comparators) == 1 and isinstance(node.comparators[0], (ast.List, ast.Tuple, ast.Set)):
                    elts = node.comparators[0].elts
                    if elts and hasattr(ast, "unparse"):
                        if len(elts) <= 8:
                            rewrite = "(" + join_s.join(f"{lhs} {op_s} {_fmt_subexpr(e)}" for e in elts) + ")"
                        else:
                            head = join_s.join(f"{lhs} {op_s} {_fmt_subexpr(e)}" for e in elts[:6])
                            rewrite = f"({head}{join_s}... /* {len(elts)} items total */)"
                        return (
                            "Membership operator `in` / `not in` is unsupported in `.ac` expressions.",
                            f"Rewrite as explicit comparisons: `{rewrite}`.",
                        )
                return (
                    "Membership operator `in` / `not in` is unsupported in `.ac` expressions.",
                    f"Rewrite using explicit `{op_s}` combined with `{join_s.strip()}`.",
                )
            if len(node.ops) > 1:
                if hasattr(ast, "unparse"):
                    parts = []
                    left = node.left
                    for op, right in zip(node.ops, node.comparators):
                        op_str = _CMP_OP_STR.get(type(op))
                        if op_str is not None:
                            parts.append(f"{_fmt_subexpr(left)} {op_str} {_fmt_subexpr(right)}")
                        else:
                            parts.append(ast.unparse(ast.Compare(left=left, ops=[op], comparators=[right])))
                        left = right
                    rewrite = "(" + " and ".join(parts) + ")"
                else:
                    rewrite = "(a <= x and x <= b)"
                return (
                    "Chained comparisons are unsupported in `.ac` expressions.",
                    f"Split into a conjunction: `{rewrite}`.",
                )
        if isinstance(node, ast.Call):
            fn = node.func.id if isinstance(node.func, ast.Name) else "func"
            if fn == "abs" and len(node.args) == 1 and hasattr(ast, "unparse"):
                a = _fmt_subexpr(node.args[0])
                fix = f"Rewrite `abs(...)` as `({a} if {a} >= 0 else -({a}))`."
            elif fn in ("min", "max") and len(node.args) == 2 and hasattr(ast, "unparse"):
                a, b = _fmt_subexpr(node.args[0]), _fmt_subexpr(node.args[1])
                cmp_op = "<=" if fn == "min" else ">="
                fix = f"Rewrite `{fn}(...)` as `({a} if {a} {cmp_op} {b} else {b})`."
            else:
                fix = "`.ac` has no function calls; express the rule with arithmetic, comparisons, and `a if cond else b`."
            return (f"Function call `{fn}(...)` is unsupported in `.ac`.", fix)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            return (
                "Exponent operator `**` is unsupported in `.ac`.",
                "Use explicit multiplication (e.g. `x * x` instead of `x ** 2`).",
            )
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitAnd, ast.BitOr, ast.BitXor, ast.LShift, ast.RShift)):
            return (
                "Bitwise operators (`&`, `|`, `^`, `<<`, `>>`) are unsupported in `.ac`.",
                "Use logical `and`/`or`/`not` for Booleans or integer arithmetic (`*`, `//`, `%`).",
            )
        if isinstance(node, ast.Name) and node.id not in _CONSTANTS and node.id not in known_inputs:
            if node.id in prior_outputs:
                return (
                    f"Output `{node.id}` cannot be referenced inside another `expect` or `where` expression.",
                    f"Reference only `for`/`given`/`default` input fields; inline the expression for `{node.id}` or promote it to an input axis.",
                )
            close = difflib.get_close_matches(node.id, sorted(known_inputs), n=2, cutoff=0.6)
            if close:
                return (
                    f"Unknown field `{node.id}`.",
                    f"Did you mean `{close[0]}`? Declared inputs in this law: {', '.join(sorted(known_inputs)) or '<none>'}.",
                )
            if known_inputs:
                return (
                    f"Unknown field `{node.id}`.",
                    f"Declare `{node.id}` via `for {node.id} in [...]` or `given {node.id} = ...` (known inputs: {', '.join(sorted(known_inputs))}).",
                )
            return (
                f"Unknown field `{node.id}`.",
                f"Declare `{node.id}` via `for {node.id} in [...]` or `given {node.id} = ...`.",
            )
    return None


def _diagnose_parse_domains_error(text: str, exc: Exception) -> list[dict]:
    """Produce self-healing findings when ``parse_domains(text)`` itself fails."""
    msg = str(exc)
    raw_lines = split_source_lines(text.removeprefix("\ufeff"))
    m_line = re.search(r"line (\d+)", msg)
    lineno = int(m_line.group(1)) if m_line else None

    if "at least one domain" in msg or not any(s.strip() and not s.lstrip().startswith("#") for s in raw_lines):
        return [_finding(
            "SYNTAX_FIX",
            "FAIL",
            "Empty contract: no `domain <name>` block found.",
            "Start with `domain my_contract`, followed by `law my_law`, `for`/`given` axes, and `expect out = ...`.",
            line=1,
        )]

    if lineno is not None and 1 <= lineno <= len(raw_lines):
        raw = raw_lines[lineno - 1].strip()
        if "invalid domain header" in msg:
            code_part, had_comment = _strip_inline_comment(raw)
            if had_comment and re.fullmatch(r"domain +[a-z][a-z0-9_]*", code_part):
                return [_finding(
                    "SYNTAX_FIX",
                    "FAIL",
                    f"Inline `#` comment is not allowed on a `domain` header (line {lineno}).",
                    f"Move the comment onto its own line above `{code_part}`.",
                    line=lineno,
                )]
            parts = code_part.split()
            suggested = _to_snake(parts[1]) if len(parts) >= 2 else "my_domain"
            return [_finding(
                "SYNTAX_FIX",
                "FAIL",
                f"Invalid domain header on line {lineno}: `{raw}`.",
                f"Use lowercase snake_case `[a-z][a-z0-9_]*`: `domain {suggested}`.",
                line=lineno,
            )]
        if "duplicate domain" in msg:
            m_dom = re.search(r"duplicate domain '([^']+)'", msg)
            dname = m_dom.group(1) if m_dom else None
            return [_finding(
                "SYNTAX_FIX",
                "FAIL",
                msg,
                f"Rename the duplicate domain `{dname or ''}` or merge its laws into the first `domain {dname or ''}` block.",
                domain=dname,
                line=lineno,
            )]
        if "before statement" in msg:
            return [_finding(
                "SYNTAX_FIX",
                "FAIL",
                f"Statement `{raw}` appears before any `domain <name>` header (line {lineno}).",
                "Add `domain <snake_case_name>` above the first `law`.",
                line=lineno,
            )]

    return [_finding(
        "SYNTAX_FIX",
        "FAIL",
        msg,
        "Ensure each block begins with `domain <snake_case_name>` followed by `law <name>` blocks.",
        line=lineno,
    )]


def _diagnose_domain_error(domain_name: str, dsrc: str, start_line: int, exc: Exception) -> list[dict]:
    """Pinpoint the exact file line and `.ac` rewrite when ``parse`` or ``combine`` fails."""
    msg = str(exc)
    lines = split_source_lines(dsrc)

    def _to_file_line(local_line: int | None) -> int | None:
        if local_line is None:
            return start_line
        return start_line + local_line - 1

    # 1. Check for combine() disagreement between two laws
    m_dis = re.fullmatch(r"([a-z][a-z0-9_]*) and ([a-z][a-z0-9_]*) disagree on ([a-z][a-z0-9_]*) for (.+)", msg)
    if m_dis:
        law1, law2, field, row_repr = m_dis.groups()
        law_lines = {}
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if st.startswith("law "):
                parts = st.split()
                if len(parts) == 2:
                    law_lines[parts[1]] = _to_file_line(idx)
        l1 = law_lines.get(law1, start_line)
        l2 = law_lines.get(law2, start_line)
        return [_finding(
            "LAW_CONFLICT",
            "FAIL",
            f"Laws `{law1}` (line {l1}) and `{law2}` (line {l2}) disagree on `{field}` for {row_repr}.",
            f"Tighten a `where` guard so `{law1}` and `{law2}` cover disjoint inputs, or align their `expect {field}` values.",
            domain=domain_name,
            law=law2,
            line=l2,
        )]

    m_def = re.fullmatch(r"([a-z][a-z0-9_]*) changed the default for ([a-z][a-z0-9_]*)", msg)
    if m_def:
        law_name, field = m_def.groups()
        def_line = start_line
        in_target = False
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if re.fullmatch(rf"law +{re.escape(law_name)}", st):
                in_target = True
                def_line = _to_file_line(idx)
            elif in_target and st.startswith("law "):
                break
            elif in_target and re.match(rf"default +{re.escape(field)}\b", st):
                def_line = _to_file_line(idx)
                break
        return [_finding(
            "DEFAULT_CONFLICT",
            "FAIL",
            msg,
            f"Keep `default {field} = ...` identical across laws in `{domain_name}`, or remove the conflicting default in `{law_name}`.",
            domain=domain_name,
            law=law_name,
            line=def_line,
        )]

    # 2. Check law header errors (`expected law on line N`, `duplicate law X`)
    m_exp_law = re.search(r"expected law on line (\d+)", msg)
    if m_exp_law:
        local_ln = int(m_exp_law.group(1))
        file_ln = _to_file_line(local_ln)
        raw = lines[local_ln - 1].strip() if 1 <= local_ln <= len(lines) else ""
        code_part, had_comment = _strip_inline_comment(raw)
        if had_comment and re.fullmatch(r"law +[a-z][a-z0-9_]*", code_part):
            return [_finding(
                "SYNTAX_FIX",
                "FAIL",
                f"Inline `#` comment is not allowed on a `law` header (line {file_ln}).",
                f"Move the comment onto its own line above `{code_part}`.",
                domain=domain_name,
                line=file_ln,
            )]
        if raw.startswith("law "):
            parts = code_part.split()
            cand = _to_snake(parts[1]) if len(parts) >= 2 else "my_law"
            return [_finding(
                "SYNTAX_FIX",
                "FAIL",
                f"Invalid law name on line {file_ln}: `{raw}`.",
                f"Rename to lowercase snake_case: `law {cand}`.",
                domain=domain_name,
                line=file_ln,
            )]
        return [_finding(
            "SYNTAX_FIX",
            "FAIL",
            f"Expected `law <name>` on line {file_ln}, found `{raw}`.",
            "Declare a `law <snake_case_name>` header before `for`/`given`/`default`/`where`/`expect` clauses.",
            domain=domain_name,
            line=file_ln,
        )]

    m_dup_law = re.search(r"duplicate law ([a-z][a-z0-9_]*)", msg)
    if m_dup_law:
        lname = m_dup_law.group(1)
        hits = [idx for idx, raw in enumerate(lines, 1) if re.fullmatch(rf"law +{re.escape(lname)}", raw.strip())]
        fln = _to_file_line(hits[1] if len(hits) >= 2 else (hits[0] if hits else 1))
        return [_finding(
            "SYNTAX_FIX",
            "FAIL",
            f"Duplicate law `{lname}` in domain `{domain_name}` (line {fln}).",
            f"Rename the second `law {lname}` (e.g. `law {lname}_2`) or merge its clauses into the first.",
            domain=domain_name,
            law=lname,
            line=fln,
        )]

    # 3. Inspect a failing law block (`{domain}.{law} starting at line {start} — {reason}`)
    m_law = re.match(r"^[a-z][a-z0-9_]*\.([a-z][a-z0-9_]*) starting at line (\d+) — (.+)$", msg)
    law_name = m_law.group(1) if m_law else None
    law_local_start = int(m_law.group(2)) if m_law else 1
    reason = m_law.group(3) if m_law else msg

    # Collect body lines of this law
    body: list[tuple[int, str]] = []
    in_law = (m_law is None)
    for idx, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith("#"):
            continue
        if idx == 1 and st.startswith("domain "):
            continue
        if m_law is not None:
            if idx == law_local_start:
                in_law = True
                continue
            if in_law and st.startswith("law "):
                break
        if in_law:
            body.append((idx, st))

    # 3a. `invalid clause on line N` or `invalid binding on line N`
    m_clause_ln = re.search(r"invalid (clause|binding) on line (\d+)", reason)
    if m_clause_ln:
        local_ln = int(m_clause_ln.group(2))
        file_ln = _to_file_line(local_ln)
        raw = lines[local_ln - 1].strip() if 1 <= local_ln <= len(lines) else ""
        if raw.startswith("where") and not raw.startswith("where "):
            return [_finding(
                "SYNTAX_FIX",
                "FAIL",
                f"Empty `where` clause on line {file_ln}.",
                "Add a Boolean condition after `where`, e.g. `where x > 0`, or remove the empty `where` line.",
                domain=domain_name,
                law=law_name,
                line=file_ln,
            )]
        m_c = _CLAUSE_RE.match(raw)
        if m_c:
            op, key, sym, rhs = m_c.groups()
            safe_k = _safe_field_name(key)
            if op == "for" and sym == "=":
                return [_finding(
                    "SYNTAX_FIX",
                    "FAIL",
                    f"`for` clause on line {file_ln} uses `=` instead of `in`.",
                    f"Rewrite as `for {safe_k} in {rhs}`.",
                    domain=domain_name,
                    law=law_name,
                    line=file_ln,
                )]
            if op in ("given", "default", "expect") and sym == "in":
                return [_finding(
                    "SYNTAX_FIX",
                    "FAIL",
                    f"`{op}` clause on line {file_ln} uses `in` instead of `=`.",
                    f"Rewrite as `{op} {safe_k} = {rhs}` (or use `for` for a list of values).",
                    domain=domain_name,
                    law=law_name,
                    line=file_ln,
                )]
            if key in _CONSTANTS:
                return [_finding(
                    "SYNTAX_FIX",
                    "FAIL",
                    f"Field name `{key}` on line {file_ln} is a reserved `.ac` literal.",
                    f"Rename `{key}` to a non-reserved snake_case name (e.g. `is_{key}`).",
                    domain=domain_name,
                    law=law_name,
                    line=file_ln,
                )]
            if not _NAME_RE.fullmatch(key):
                return [_finding(
                    "SYNTAX_FIX",
                    "FAIL",
                    f"Invalid field identifier `{key}` on line {file_ln} (must match `[a-z][a-z0-9_]*`).",
                    f"Rename `{key}` to lowercase snake_case `{safe_k}`.",
                    domain=domain_name,
                    law=law_name,
                    line=file_ln,
                )]
        first_tok = raw.split()[0] if raw.split() else ""
        if first_tok in ("when", "if", "assert", "case", "return", "let"):
            return [_finding(
                "SYNTAX_FIX",
                "FAIL",
                f"Unknown clause keyword `{first_tok}` on line {file_ln}.",
                "Valid `.ac` clauses are `for <k> in [...]`, `given <k> = <v>`, `default <k> = <v>`, `where <bool>`, and `expect <out> = <expr>`.",
                domain=domain_name,
                law=law_name,
                line=file_ln,
            )]
        return [_finding(
            "SYNTAX_FIX",
            "FAIL",
            f"Invalid clause on line {file_ln}: `{raw}`.",
            "Use `for <k> in [...]`, `given <k> = <v>`, `default <k> = <v>`, `where <bool>`, or `expect <out> = <expr>` with lowercase snake_case names.",
            domain=domain_name,
            law=law_name,
            line=file_ln,
        )]

    # 3b. `too many combinations` — compute per-axis sizes safely without materializing Cartesian product
    if "too many combinations" in reason:
        axis_sizes: list[tuple[str, int]] = []
        for _, st in body:
            m_c = _CLAUSE_RE.match(st)
            if m_c and m_c.group(1) == "for":
                try:
                    n = ast.parse(m_c.group(4), mode="eval").body
                    if isinstance(n, ast.List):
                        axis_sizes.append((m_c.group(2), len(n.elts)))
                except SyntaxError:
                    pass
        prod = math.prod(sz for _, sz in axis_sizes) if axis_sizes else 0
        dims_s = " * ".join(f"{k}({sz})" for k, sz in axis_sizes)
        return [_finding(
            "SYNTAX_FIX",
            "FAIL",
            f"Law `{law_name}` Cartesian product exceeds MAX_CASES ({MAX_CASES}): {dims_s} = {prod}.",
            "Split independent axes into separate `domain` blocks or reduce `for` list cardinalities so each law stays <= 10,000 combinations.",
            domain=domain_name,
            law=law_name,
            line=_to_file_line(law_local_start),
        )]

    if "no applicable cases" in reason:
        wheres = [st for _, st in body if st.startswith("where ")]
        where_s = "; ".join(wheres[:3]) if wheres else "<where>"
        return [_finding(
            "SYNTAX_FIX",
            "FAIL",
            f"Law `{law_name}` produced 0 cases after applying `where` filters ({where_s}).",
            "Relax the `where` condition or include values in `for` lists that satisfy it.",
            domain=domain_name,
            law=law_name,
            line=_to_file_line(law_local_start),
        )]

    if "missing expect" in reason:
        return [_finding(
            "SYNTAX_FIX",
            "FAIL",
            f"Law `{law_name}` has no `expect` clause.",
            "Add at least one `expect <output_name> = <expr>` line to the law.",
            domain=domain_name,
            law=law_name,
            line=_to_file_line(law_local_start),
        )]

    if "defaults must name a field in this law" in reason:
        return [_finding(
            "SYNTAX_FIX",
            "FAIL",
            f"A `default` clause in `{law_name}` names a field not declared by `for` or `given` in the same law.",
            "Add a matching `for <field> in [...]` or `given <field> = ...` in this law, or move `default` to the law that defines the field.",
            domain=domain_name,
            law=law_name,
            line=_to_file_line(law_local_start),
        )]

    # 3c. Two-pass scan over the failing law so `where` before `for` still resolves all inputs.
    known_inputs: set[str] = set()
    string_inputs: set[str] = set()
    all_outputs: set[str] = set()
    deferred_checks: list[tuple[str, str | None, str, int]] = []

    for local_ln, st in body:
        if st.startswith("where "):
            deferred_checks.append(("where", None, st[6:], local_ln))
            continue
        m_c = _CLAUSE_RE.match(st)
        if not m_c:
            continue
        op, key, _, rhs = m_c.groups()
        if op == "for":
            known_inputs.add(key)
            issue = _inspect_expression_issue(rhs, set(), set())
            if issue:
                return [_finding(
                    "SYNTAX_FIX",
                    "FAIL",
                    issue[0],
                    issue[1],
                    domain=domain_name,
                    law=law_name,
                    line=_to_file_line(local_ln),
                )]
            try:
                node = ast.parse(rhs, mode="eval").body
                if not isinstance(node, ast.List) or not node.elts:
                    return [_finding(
                        "SYNTAX_FIX",
                        "FAIL",
                        f"`for {key} in ...` requires a nonempty bracketed list `[...]` (line {_to_file_line(local_ln)}).",
                        f"Wrap values in brackets, e.g. `for {key} in [false, true]`.",
                        domain=domain_name,
                        law=law_name,
                        line=_to_file_line(local_ln),
                    )]
                if any(isinstance(e, ast.Constant) and type(e.value) is str for e in node.elts):
                    string_inputs.add(key)
            except SyntaxError:
                pass
        elif op in ("given", "default"):
            known_inputs.add(key)
            issue = _inspect_expression_issue(rhs, set(), set())
            if issue:
                return [_finding(
                    "SYNTAX_FIX",
                    "FAIL",
                    issue[0],
                    issue[1],
                    domain=domain_name,
                    law=law_name,
                    line=_to_file_line(local_ln),
                )]
            try:
                node = ast.parse(rhs, mode="eval").body
                if isinstance(node, ast.Constant) and type(node.value) is str:
                    string_inputs.add(key)
            except SyntaxError:
                pass
        elif op == "expect":
            all_outputs.add(key)
            deferred_checks.append(("expect", key, rhs, local_ln))

    for op, key, rhs, local_ln in deferred_checks:
        issue = _inspect_expression_issue(rhs, known_inputs, all_outputs)
        if issue:
            return [_finding(
                "SYNTAX_FIX",
                "FAIL",
                issue[0],
                issue[1],
                domain=domain_name,
                law=law_name,
                line=_to_file_line(local_ln),
            )]

    # Fallback: preserve original error with accurate file line and general guidance
    has_any_law = any(raw.strip().startswith("law ") for raw in lines)
    if not has_any_law and "supply 1 to " in reason:
        return [_finding(
            "SYNTAX_FIX",
            "FAIL",
            f"Domain `{domain_name}` has no `law` blocks.",
            f"Add at least one `law <name>` block with `for`/`given` axes and an `expect <out> = <expr>` clause under `domain {domain_name}`.",
            domain=domain_name,
            line=start_line,
        )]
    fallback_line = _to_file_line(law_local_start)
    fallback_msg = reason
    fix = "Check `.ac` expression rules: lowercase `true`/`false`/`null`, exact integers/rationals, `==`/`!=`/`<`/`<=`/`>`/`>=`, `and`/`or`/`not`, and `a if cond else b`."
    is_zdiv = (
        isinstance(exc.__cause__, ZeroDivisionError)
        or "division by zero" in reason.lower()
        or "Fraction(" in reason
    )
    is_arith = "arithmetic needs numbers" in reason
    if "where needs a Boolean" in reason or is_zdiv or is_arith:
        dims: dict[str, list] = {}
        header_err: tuple[int, ast.AST] | None = None
        for ln, st in body:
            m_c = _CLAUSE_RE.match(st)
            if not m_c:
                continue
            op, key, _, rhs = m_c.groups()
            if op not in ("for", "given", "default"):
                continue
            try:
                n = ast.parse(rhs, mode="eval").body
            except SyntaxError:
                continue
            try:
                if op == "for" and isinstance(n, ast.List) and n.elts:
                    dims[key] = [_syntax_value(e, {}) for e in n.elts]
                elif op == "given":
                    dims[key] = [_syntax_value(n, {})]
                elif op == "default":
                    _syntax_value(n, {})
            except ZeroDivisionError:
                if is_zdiv and header_err is None:
                    header_err = (ln, n)
            except ValueError as ve:
                if is_arith and "arithmetic needs numbers" in str(ve) and header_err is None:
                    header_err = (ln, n)
            except (ArithmeticError, TypeError):
                pass
        sample_rows = (
            [dict(zip(dims, vals)) for vals in islice(product(*dims.values()), MAX_CASES)]
            if dims
            else [{}]
        )
        where_clauses = [(ln, st[6:]) for ln, st in body if st.startswith("where ")]
        parsed_wheres = []
        for w_ln, w_src in where_clauses:
            try:
                parsed_wheres.append((w_ln, ast.parse(w_src, mode="eval").body))
            except SyntaxError:
                pass
        parsed_expects = []
        for ln, st in body:
            m_c = _CLAUSE_RE.match(st)
            if not m_c or m_c.group(1) != "expect":
                continue
            try:
                parsed_expects.append((ln, ast.parse(m_c.group(4), mode="eval").body))
            except SyntaxError:
                pass
        if "where needs a Boolean" in reason:
            offending_ln = where_clauses[0][0] if where_clauses else None
            found = None
            for srow in sample_rows:
                for w_ln, w_node in parsed_wheres:
                    try:
                        val = _syntax_value(w_node, srow)
                    except (ValueError, ArithmeticError, TypeError):
                        continue
                    if type(val) is not bool:
                        found = w_ln
                        break
                if found is not None:
                    break
            if found is not None:
                offending_ln = found
            if offending_ln is not None:
                fallback_line = _to_file_line(offending_ln)
            fix = "Ensure every `where` clause evaluates to a Boolean (`true`/`false`), e.g. `where x > 0`."
        elif is_arith:
            arith_ln = header_err[0] if header_err else None
            arith_node = header_err[1] if header_err else None
            arith_row: dict = {}
            if arith_ln is None:
                for srow in sample_rows:
                    all_passed = True
                    for w_ln, w_node in parsed_wheres:
                        try:
                            val = _syntax_value(w_node, srow)
                        except ValueError as ve:
                            all_passed = False
                            if "arithmetic needs numbers" in str(ve):
                                arith_ln, arith_node, arith_row = w_ln, w_node, srow
                                break
                            continue
                        except (ArithmeticError, TypeError):
                            all_passed = False
                            continue
                        if val is not True:
                            all_passed = False
                    if arith_ln is not None:
                        break
                    if not all_passed:
                        continue
                    for e_ln, e_node in parsed_expects:
                        try:
                            _syntax_value(e_node, srow)
                        except ValueError as ve:
                            if "arithmetic needs numbers" in str(ve):
                                arith_ln, arith_node, arith_row = e_ln, e_node, srow
                                break
                            continue
                        except (ArithmeticError, TypeError):
                            continue
                    if arith_ln is not None:
                        break
            if arith_ln is not None:
                fallback_line = _to_file_line(arith_ln)
            if arith_node is not None and _is_runtime_str_add(arith_node, arith_row):
                fallback_msg = "String concatenation with `+` is unsupported (`+` is numeric-only in `.ac`)."
                fix = "Return explicit string literals using `\"label_a\" if cond else \"label_b\"`."
            else:
                fix = "Arithmetic (`+`, `-`, `*`, `/`, `//`, `%`) works on numbers only — for strings use explicit literals in `if ... else ...`."
        else:
            # Locate exact `for`/`given`/`default`, `where`, or `expect` clause triggering ZeroDivisionError
            zdiv_ln = header_err[0] if header_err else None
            zdiv_in_where = False
            if zdiv_ln is None:
                for srow in sample_rows:
                    all_passed = True
                    for w_ln, w_node in parsed_wheres:
                        try:
                            val = _syntax_value(w_node, srow)
                        except ZeroDivisionError:
                            zdiv_ln = w_ln
                            zdiv_in_where = True
                            all_passed = False
                            break
                        except (ValueError, ArithmeticError, TypeError):
                            all_passed = False
                            continue
                        if val is not True:
                            all_passed = False
                    if zdiv_ln is not None:
                        break
                    if not all_passed:
                        continue
                    for e_ln, e_node in parsed_expects:
                        try:
                            _syntax_value(e_node, srow)
                        except ZeroDivisionError:
                            zdiv_ln = e_ln
                            break
                        except (ValueError, ArithmeticError, TypeError):
                            continue
                    if zdiv_ln is not None:
                        break
            if zdiv_ln is not None:
                fallback_line = _to_file_line(zdiv_ln)
            if zdiv_in_where:
                fix = "Division by zero in `where` clause — `.ac` evaluates every `where` line on every Cartesian row; guard zero denominators inline (e.g. `where x != 0 and (1 / x) > 0`) or exclude `0` from the `for` list."
            else:
                fix = "Division by zero in expression; guard zero denominators with `if denom != 0 else ...` or exclude zero via `where denom != 0`."
    elif "Boolean and numeric values cannot be compared" in reason:
        fix = "Compare Booleans only with `true`/`false` (`==`/`!=`) and numbers only with numbers."
    return [_finding(
        "SYNTAX_FIX",
        "FAIL",
        fallback_msg,
        fix,
        domain=domain_name,
        law=law_name,
        line=fallback_line,
    )]


def axis_sensitivity(laws) -> dict[str, dict]:
    """Compute exact 1-hop counterfactual outcome-flip sensitivity for every input axis.

    Uses exact O(m) output-signature bucket counting per fixed-context slice (filtering
    to rows where *axis* is present) so partial-output and large (up to MAX_CASES)
    contracts evaluate deterministically in milliseconds with zero cross-keyset blind spots.
    """
    _, rows = combine(laws)
    all_keys = sorted({k for x, _ in rows for k in x})
    if not all_keys:
        return {}

    def _out_sig(y: dict) -> tuple:
        return tuple((k, type(v).__name__, v) for k, v in sorted(y.items()))

    # Check whether the entire domain is constant across all rows
    all_out_sigs = {_out_sig(y) for _, y in rows}
    domain_all_constant = len(all_out_sigs) <= 1

    result: dict[str, dict] = {}
    for axis in all_keys:
        present_rows = [(x, y) for x, y in rows if axis in x]
        distinct_vals = {
            (type(x[axis]).__name__, x[axis])
            for x, _ in present_rows
        }
        buckets: dict[tuple, list[dict]] = {}
        for x, y in present_rows:
            ctx = _identity({k: v for k, v in x.items() if k != axis})
            buckets.setdefault(ctx, []).append(y)

        pairs = 0
        flips = 0
        for ys in buckets.values():
            m = len(ys)
            if m < 2:
                continue
            by_ks: dict[frozenset, list[dict]] = {}
            for y in ys:
                by_ks.setdefault(frozenset(y.keys()), []).append(y)
            ks_items = list(by_ks.items())
            for i, (ks_i, rows_i) in enumerate(ks_items):
                if not ks_i:
                    continue
                m_i = len(rows_i)
                if m_i >= 2:
                    counts_i: dict[tuple, int] = {}
                    for y in rows_i:
                        s = _out_sig(y)
                        counts_i[s] = counts_i.get(s, 0) + 1
                    tot = m_i * (m_i - 1) // 2
                    same = sum(c * (c - 1) // 2 for c in counts_i.values())
                    pairs += tot
                    flips += tot - same
                for j in range(i + 1, len(ks_items)):
                    ks_j, rows_j = ks_items[j]
                    shared = sorted(ks_i & ks_j)
                    if not shared:
                        continue
                    proj_i: dict[tuple, int] = {}
                    for y in rows_i:
                        s = tuple((k, type(y[k]).__name__, y[k]) for k in shared)
                        proj_i[s] = proj_i.get(s, 0) + 1
                    proj_j: dict[tuple, int] = {}
                    for y in rows_j:
                        s = tuple((k, type(y[k]).__name__, y[k]) for k in shared)
                        proj_j[s] = proj_j.get(s, 0) + 1
                    tot = m_i * len(rows_j)
                    same = sum(c * proj_j.get(s, 0) for s, c in proj_i.items())
                    pairs += tot
                    flips += tot - same

        if pairs > 0:
            inert = (flips == 0)
        elif len(distinct_vals) >= 2 and domain_all_constant:
            inert = True
        else:
            inert = False

        result[axis] = {
            "values": len(distinct_vals),
            "pairs": pairs,
            "flips": flips,
            "flip_rate": round(flips / pairs, 4) if pairs > 0 else 0.0,
            "inert": inert,
        }
    return result


def _parse_domain_clauses(dsrc: str, start_line: int) -> list[dict]:
    """Lightweight AST scan of parsed domain text for headroom, arithmetic usage, and branch checks."""
    lines = split_source_lines(dsrc)
    law_blocks: list[dict] = []
    cur: dict | None = None
    for idx, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith("#") or (idx == 1 and st.startswith("domain ")):
            continue
        if st.startswith("law "):
            name = st.split()[1]
            cur = {
                "name": name,
                "line": start_line + idx - 1,
                "for_sizes": {},
                "clauses": [],
            }
            law_blocks.append(cur)
            continue
        if cur is None:
            continue
        fln = start_line + idx - 1
        if st.startswith("where "):
            expr_s = st[6:]
            cur["clauses"].append(("where", None, expr_s, fln))
        else:
            m = _CLAUSE_RE.match(st)
            if m:
                op, key, _, rhs = m.groups()
                cur["clauses"].append((op, key, rhs, fln))
                if op == "for":
                    try:
                        node = ast.parse(rhs, mode="eval").body
                        if isinstance(node, ast.List):
                            cur["for_sizes"][key] = len(node.elts)
                    except SyntaxError:
                        pass
    return law_blocks


def _collect_direct_value_names(expr: ast.AST, out: set[str]) -> None:
    """Collect field names contributing to a numeric/ordered value, skipping IfExp.test guards."""
    if isinstance(expr, ast.Name):
        if expr.id not in _CONSTANTS:
            out.add(expr.id)
    elif isinstance(expr, ast.IfExp):
        _collect_direct_value_names(expr.body, out)
        _collect_direct_value_names(expr.orelse, out)
    elif isinstance(expr, ast.BinOp):
        _collect_direct_value_names(expr.left, out)
        _collect_direct_value_names(expr.right, out)
    elif isinstance(expr, ast.UnaryOp):
        _collect_direct_value_names(expr.operand, out)


def _has_dead_ifexp_branch(expr: ast.AST, active_xs: list[dict]) -> bool:
    """Return True if any reachable IfExp branch never executes across *active_xs*."""
    if not active_xs:
        return False
    if isinstance(expr, ast.IfExp):
        if _has_dead_ifexp_branch(expr.test, active_xs):
            return True
        true_xs = []
        false_xs = []
        for x in active_xs:
            try:
                cond = _syntax_value(expr.test, x)
            except (ValueError, ArithmeticError, TypeError):
                return False
            if cond is True:
                true_xs.append(x)
            elif cond is False:
                false_xs.append(x)
        if not true_xs or not false_xs:
            return True
        return _has_dead_ifexp_branch(expr.body, true_xs) or _has_dead_ifexp_branch(expr.orelse, false_xs)
    for child in ast.iter_child_nodes(expr):
        if _has_dead_ifexp_branch(child, active_xs):
            return True
    return False


def _build_hole_stubs(
    domain_name: str,
    probes: list[dict],
    outputs: list[str],
    bindings: dict[str, list[str]] | None = None,
    existing_law_names: set[str] | frozenset[str] = frozenset(),
) -> list[dict]:
    stubs = []
    bindings = bindings or {}
    used_names = set(existing_law_names)
    next_idx = 1
    for pr in probes:
        while f"fill_{domain_name}_{next_idx}" in used_names:
            next_idx += 1
        law_name = f"fill_{domain_name}_{next_idx}"
        used_names.add(law_name)
        next_idx += 1
        tags = []
        if pr.get("unknown_holes"):
            tags.append("POLE:" + ",".join(pr["unknown_holes"]))
        if pr.get("sign_inversions"):
            tags.append("SIGN_FLIP:" + ",".join(pr["sign_inversions"]))
        if pr.get("rank_raisers"):
            tags.append("RANK+:" + ",".join(pr["rank_raisers"]))
        tag_s = f" [{' | '.join(tags)}]" if tags else ""
        probe_inputs = pr.get("inputs") or {}
        lines = [
            f"law {law_name}",
            f"    # empty-space probe kind={pr.get('kind', 'probe')}{tag_s}",
        ]
        for k, v in sorted(probe_inputs.items()):
            lines.append(f"    given {k} = {_ac_literal(v)}")
        predicted = pr.get("predicted") or {}
        poles = set(pr.get("unknown_holes") or ())
        relevant = sorted(set(predicted.keys()) | poles)
        if not relevant:
            inp_keys = set(probe_inputs.keys())
            relevant = sorted(
                out_k for out_k in outputs
                if bindings.get(out_k) and set(bindings[out_k]).issubset(inp_keys)
            ) or sorted(outputs)
        for out_k in relevant:
            if out_k in predicted:
                lines.append(f"    # verify predicted value for {out_k}")
                lines.append(f"    expect {out_k} = {_ac_literal(predicted[out_k])}")
            else:
                lines.append(f"    # TODO: fill expected value at pole/hole for {out_k}")
                lines.append(f"    expect {out_k} = null")
        stubs.append({
            "domain": domain_name,
            "law_name": law_name,
            "kind": pr.get("kind", "probe"),
            "inputs": _json_safe_value(probe_inputs),
            "stub": "\n".join(lines) + "\n",
        })
    return stubs


def _lint_domain(
    domain_name: str,
    dsrc: str,
    start_line: int,
    *,
    probe_limit: int,
) -> tuple[dict, list[dict]]:
    """Compile and run all semantic/structural lints for one parsed domain block."""
    findings: list[dict] = []
    try:
        dom, laws = parse(dsrc)
        domain_defaults, rows = combine(laws)
        program = compile_release(laws)
    except (ValueError, ArithmeticError, SyntaxError, TypeError) as exc:
        findings.extend(_diagnose_domain_error(domain_name, dsrc, start_line, exc))
        return (
            {
                "domain": domain_name,
                "start_line": start_line,
                "ok": False,
                "laws": 0,
                "records": 0,
                "inputs": [],
                "outputs": {},
                "axis_sensitivity": {},
                "invariants": [],
                "probes": [],
                "probe_kinds_all": [],
                "hole_stubs": [],
            },
            findings,
        )

    comp = rule_compression(program, laws)
    invs = output_invariants(program, laws)
    all_probes = probe_empty_space(program, laws, limit=max(256, probe_limit))
    probes = all_probes[:probe_limit]
    probe_kinds_all = sorted({str(pr.get("kind") or "") for pr in all_probes if pr.get("kind")})
    sens = axis_sensitivity(laws)
    law_blocks = _parse_domain_clauses(dsrc, start_line)
    law_by_name = {b["name"]: b for b in law_blocks}

    # Collect per-axis AST usage (arithmetic / ordering comparisons) and headroom metrics
    numeric_or_ordered_axes: set[str] = set()
    for blk in law_blocks:
        # Headroom on Cartesian combinations
        if blk["for_sizes"]:
            comb_n = math.prod(blk["for_sizes"].values())
            if comb_n > _HEADROOM_CASES_WARN:
                findings.append(_finding(
                    "HEADROOM_WARNING",
                    "WARN",
                    f"Law `{blk['name']}` expands {comb_n} Cartesian combinations (> {_HEADROOM_CASES_WARN}, 50% of MAX_CASES={MAX_CASES}).",
                    "Split independent axes into sibling domains or tighten `for` ranges before hitting MAX_CASES.",
                    domain=dom,
                    law=blk["name"],
                    line=blk["line"],
                ))
        for op, key, expr_s, fln in blk["clauses"]:
            if len(expr_s) > _HEADROOM_CHARS_WARN:
                findings.append(_finding(
                    "HEADROOM_WARNING",
                    "WARN",
                    f"Expression on line {fln} is {len(expr_s)} chars (> {_HEADROOM_CHARS_WARN}, 75% of {_HEADROOM_CHARS_LIMIT}-char limit).",
                    "Factor nested branches into sibling laws with `where` filters for readability and headroom.",
                    domain=dom,
                    law=blk["name"],
                    line=fln,
                ))
            try:
                node = ast.parse(expr_s, mode="eval").body
            except SyntaxError:
                continue
            nodes_n = sum(1 for _ in ast.walk(node))
            if nodes_n > _HEADROOM_NODES_WARN:
                findings.append(_finding(
                    "HEADROOM_WARNING",
                    "WARN",
                    f"Expression on line {fln} has {nodes_n} AST nodes (> {_HEADROOM_NODES_WARN}, 75% of {_HEADROOM_NODES_LIMIT}-node limit).",
                    "Split deeply nested `if ... else ...` logic into separate `law` blocks.",
                    domain=dom,
                    law=blk["name"],
                    line=fln,
                ))
            if op in ("expect", "where"):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.BinOp):
                        _collect_direct_value_names(sub.left, numeric_or_ordered_axes)
                        _collect_direct_value_names(sub.right, numeric_or_ordered_axes)
                    elif isinstance(sub, ast.UnaryOp) and isinstance(sub.op, (ast.USub, ast.UAdd)):
                        _collect_direct_value_names(sub.operand, numeric_or_ordered_axes)
                    elif isinstance(sub, ast.Compare) and any(
                        isinstance(cmp_op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for cmp_op in sub.ops
                    ):
                        _collect_direct_value_names(sub.left, numeric_or_ordered_axes)
                        for comp_arg in sub.comparators:
                            _collect_direct_value_names(comp_arg, numeric_or_ordered_axes)

    if len(rows) > _HEADROOM_CASES_WARN:
        findings.append(_finding(
            "HEADROOM_WARNING",
            "WARN",
            f"Domain `{dom}` has {len(rows)} combined records (> {_HEADROOM_CASES_WARN}, 50% of MAX_CASES={MAX_CASES}).",
            "Decompose into orthogonal domains to stay comfortably below the 10,000-record ceiling.",
            domain=dom,
            line=start_line,
        ))

    # Gather input values & types across the combined domain
    axis_vals: dict[str, set] = {}
    axis_types: dict[str, set[str]] = {}
    for x, _ in rows:
        for k, v in x.items():
            axis_vals.setdefault(k, set()).add(v)
            axis_types.setdefault(k, set()).add(type(v).__name__)

    program_inputs = set(program.get("inputs") or ())
    output_forms = {k: r.get("form") for k, r in (program.get("outputs") or {}).items()}
    has_numeric_law = any(f in _NUMERIC_LAW_FORMS for f in output_forms.values())

    # 1. INERT_AXIS (WARN)
    inert_axes: set[str] = set()
    for axis, st in sorted(sens.items()):
        is_inert = st["inert"] or (st["values"] >= 2 and axis not in program_inputs)
        if is_inert:
            inert_axes.add(axis)
            st["inert"] = True
            if st["pairs"] > 0:
                msg = f"Axis `{axis}` has 0 outcome flips across {st['pairs']} 1-hop counterfactual pairs (inert)."
            else:
                msg = f"Axis `{axis}` varies across {st['values']} values but is unused by any compiled output rule (inert/redundant)."
            findings.append(_finding(
                "INERT_AXIS",
                "WARN",
                msg,
                f"Remove `{axis}` or add an `expect` branch/law where changing `{axis}` flips an outcome.",
                domain=dom,
                line=start_line,
            ))

    # 1b. DISJOINT_GRAB_BAG_DOMAIN (WARN)
    if len(laws) >= 2:
        law_key_sets: list[set[str]] = []
        for law in laws:
            ks: set[str] = set(law.defaults.keys())
            for x, y in law.cases:
                ks.update(x.keys())
                ks.update(y.keys())
            law_key_sets.append(ks)
        key_to_laws: dict[str, list[int]] = {}
        for idx, ks in enumerate(law_key_sets):
            for k in ks:
                key_to_laws.setdefault(k, []).append(idx)
        visited: set[int] = set()
        law_groups: list[list[int]] = []
        for start in range(len(laws)):
            if start in visited:
                continue
            group: list[int] = []
            queue = [start]
            visited.add(start)
            q_idx = 0
            while q_idx < len(queue):
                cur = queue[q_idx]
                q_idx += 1
                group.append(cur)
                for k in law_key_sets[cur]:
                    for nxt in key_to_laws[k]:
                        if nxt not in visited:
                            visited.add(nxt)
                            queue.append(nxt)
            group.sort()
            law_groups.append(group)
        if len(law_groups) >= 2:
            group_strs = [
                "[" + ", ".join(laws[i].name for i in grp[:4]) + ("..." if len(grp) > 4 else "") + "]"
                for grp in law_groups[:6]
            ]
            extra = f" (+{len(law_groups) - 6} more)" if len(law_groups) > 6 else ""
            findings.append(_finding(
                "DISJOINT_GRAB_BAG_DOMAIN",
                "WARN",
                f"Domain `{dom}` packs {len(law_groups)} disconnected law groups sharing zero input/output keys: {', '.join(group_strs)}{extra}.",
                "Split disconnected law groups into separate 'domain <name>' blocks (one domain = one shared input/output schema).",
                domain=dom,
                line=start_line,
            ))

    # 2. PER_LAW_1D_CHECKLIST (WARN)
    law_profiles: list[
        tuple[frozenset[str], dict[str, set[tuple[str, Any]]], list[tuple[str, set[tuple[str, Any]]]]]
    ] = []
    schema_union_vals: dict[frozenset[str], dict[str, set[tuple[str, Any]]]] = {}
    for law in laws:
        law_axis_vals: dict[str, set[tuple[str, Any]]] = {}
        for x, _ in law.cases:
            for k, v in x.items():
                law_axis_vals.setdefault(k, set()).add((type(v).__name__, v))
        axis_set = frozenset(law_axis_vals.keys())
        varying = [(k, uniq) for k, uniq in sorted(law_axis_vals.items()) if len(uniq) >= 2]
        law_profiles.append((axis_set, law_axis_vals, varying))
        union_map = schema_union_vals.setdefault(axis_set, {})
        for k, uniq in law_axis_vals.items():
            union_map.setdefault(k, set()).update(uniq)

    flagged_domain_1d = False
    for idx, (law, (axis_set, _law_axis_vals, varying)) in enumerate(zip(laws, law_profiles)):
        law_file_line = start_line + law.line - 1
        if len(varying) == 1:
            ax_name, uniq = varying[0]
            if all(t == "str" for t, _ in uniq):
                has_2d_sibling = len(axis_set) >= 2 and any(
                    j != idx
                    and sib_axes == axis_set
                    and sum(1 for k, _ in sib_varying if k not in inert_axes) >= 2
                    for j, (sib_axes, _, sib_varying) in enumerate(law_profiles)
                )
                union_map = schema_union_vals[axis_set]
                has_active_pinned = any(
                    k != ax_name
                    and k not in inert_axes
                    and len(union_map.get(k, ())) >= 2
                    for k in axis_set
                )
                if not (ax_name not in inert_axes and has_2d_sibling and has_active_pinned):
                    findings.append(_finding(
                        "PER_LAW_1D_CHECKLIST",
                        "WARN",
                        f"Law `{law.name}` varies only 1 string axis (`{ax_name}` with {len(uniq)} values) — flat 1D checklist tests zero cross-axis interactions.",
                        f"Vary >=2 orthogonal axes inside `law {law.name}` (e.g. merge sibling singleton splits into a 2D/3D Cartesian law).",
                        domain=dom,
                        law=law.name,
                        line=law_file_line,
                    ))
                    flagged_domain_1d = True

    domain_varying = [k for k, st in sens.items() if st["values"] >= 2]
    is_single_numeric_axis = (
        len(domain_varying) == 1
        and axis_types.get(domain_varying[0]) == {"Fraction"}
        and domain_varying[0] in numeric_or_ordered_axes
    )
    if not flagged_domain_1d and len(domain_varying) <= 1 and not has_numeric_law and not is_single_numeric_axis:
        ax_desc = f"`{domain_varying[0]}`" if domain_varying else "0 varying axes"
        findings.append(_finding(
            "PER_LAW_1D_CHECKLIST",
            "WARN",
            f"Domain `{dom}` has only {len(domain_varying)} varying non-numeric axis ({ax_desc}) — degenerate 1D checklist.",
            f"Add a second orthogonal axis to `{dom}` or fold this gate into a multi-dimensional companion domain.",
            domain=dom,
            line=start_line,
        ))

    # 3. CONSTANT_LAW (WARN when no co-occurring sibling output varies; INFO for companion universal safety invariant)
    # 3a. Domain-level tautology: output observed >=2 times yet never varies
    const_outputs: set[str] = set()
    if len(rows) >= 2:
        combined_by_x = {_identity(x): y for x, y in rows}
        per_out_obs = {
            out_k: [
                (type(y[out_k]).__name__, y[out_k])
                for _, y in rows
                if out_k in y
            ]
            for out_k in sorted(program.get("outputs") or ())
        }
        for out_k, obs in per_out_obs.items():
            if len(obs) >= 2 and len(set(obs)) == 1:
                only_val = obs[0][1]
                const_outputs.add(out_k)
                out_laws = [law for law in laws if any(out_k in y for _, y in law.cases)]
                has_varying_sibling = bool(out_laws)
                for law in out_laws:
                    law_co_map: dict[tuple, dict] = {}
                    for x, y in law.cases:
                        if out_k in y:
                            xkey = _identity({**domain_defaults, **x})
                            law_co_map[xkey] = combined_by_x.get(xkey, y)
                    law_co_ys = list(law_co_map.values())
                    law_sibs = {sib for y in law_co_ys for sib in y if sib != out_k}
                    law_has_var = len(law_co_ys) >= 2 and any(
                        len({(type(y[sib]).__name__, y[sib]) for y in law_co_ys if sib in y}) >= 2
                        for sib in law_sibs
                    )
                    if not law_has_var:
                        has_varying_sibling = False
                        break
                if has_varying_sibling:
                    findings.append(_finding(
                        "CONSTANT_LAW",
                        "INFO",
                        f"Companion output `{out_k}` stays constant ({_ac_literal(only_val)}) across all {len(obs)} observations in `{dom}` while co-occurring sibling output(s) vary (universal safety invariant).",
                        f"If `{out_k}` models a bug-vs-fix invariant, consider adding a `patch_applied in [false, true]` contrast axis; otherwise this INFO note can be left as-is.",
                        domain=dom,
                        line=start_line,
                    ))
                else:
                    findings.append(_finding(
                        "CONSTANT_LAW",
                        "WARN",
                        f"Output `{out_k}` is constant ({_ac_literal(only_val)}) across all {len(obs)} observations in `{dom}` (tautological contract).",
                        f"Add counterexample / failure-mode cases where `{out_k}` takes a contrasting outcome.",
                        domain=dom,
                        line=start_line,
                    ))

    # 3b. Per-law dead-branch conditional: IfExp leaves a branch unevaluated, or BoolOp/Compare collapses to 1 constant
    for law in laws:
        if len(law.cases) < 2:
            continue
        blk = law_by_name.get(law.name)
        if not blk:
            continue
        law_xs = [x for x, _ in law.cases]
        for op, key, expr_s, fln in blk["clauses"]:
            if op != "expect" or key in const_outputs:
                continue
            try:
                node = ast.parse(expr_s, mode="eval").body
            except SyntaxError:
                continue
            has_ifexp = any(isinstance(sub, ast.IfExp) for sub in ast.walk(node))
            has_bool_branch = any(isinstance(sub, (ast.BoolOp, ast.Compare)) for sub in ast.walk(node))
            if not has_ifexp and not has_bool_branch:
                continue
            law_out_vals = {
                (type(y[key]).__name__, y[key])
                for _, y in law.cases
                if key in y
            }
            if len(law_out_vals) != 1:
                continue
            if has_ifexp and not _has_dead_ifexp_branch(node, law_xs):
                continue
            only_val = next(iter(law_out_vals))[1]
            findings.append(_finding(
                "CONSTANT_LAW",
                "WARN",
                f"Conditional expression for `{key}` in law `{law.name}` collapses to constant {_ac_literal(only_val)} across all {len(law.cases)} rows (dead branch).",
                f"Broaden the `for` axes or remove the unreachable conditional branch in `expect {key}`.",
                domain=dom,
                law=law.name,
                line=fln,
            ))

    # 4. COMPOUND_AXIS_NAME (WARN)
    for axis in sorted(sens):
        if re.search(r"_(?:or|and)_", axis):
            findings.append(_finding(
                "COMPOUND_AXIS_NAME",
                "WARN",
                f"Axis `{axis}` contains compound `_or_`/`_and_` — may conflate two independent mechanisms.",
                f"Split `{axis}` into two orthogonal axes unless both conditions are strictly inseparable.",
                domain=dom,
                line=start_line,
            ))

    # 5. DISCRETE_INT_TRAP (WARN)
    bindings = program.get("bindings") or {}
    for axis in sorted(sens):
        if axis_types.get(axis) != {"Fraction"}:
            continue
        vals = axis_vals[axis]
        if not all(v.denominator == 1 for v in vals):
            continue
        ints = sorted(int(v) for v in vals)
        is_small_discrete = (
            len(ints) >= 2
            and len(ints) <= 5
            and ints[0] in (0, 1)
            and ints == list(range(ints[0], ints[0] + len(ints)))
        )
        if not is_small_discrete:
            continue
        if axis in numeric_or_ordered_axes:
            continue
        # Only skip when a numeric algebraic output directly depends on this axis
        if any(
            axis in (bindings.get(out_k) or ()) and output_forms.get(out_k) in _NUMERIC_LAW_FORMS
            for out_k in output_forms
        ):
            continue
        if ints == [0, 1]:
            suggestion = (
                f"Rewrite `for {axis} in [0, 1]` as `for {axis} in [false, true]` "
                f"(and update `{axis} == 1`/`{axis} != 0` to `{axis}` and `{axis} == 0`/`{axis} != 1` to `not {axis}`) "
                "to prevent phantom rational midpoint probes (`1/2`, `-1`, `2`)."
            )
        else:
            suggestion = f"Rewrite `for {axis} in {ints}` as descriptive string enum values (e.g. `[\"mode_0\", ...]`) so `probe_empty_space` does not emit rational midpoints."
        findings.append(_finding(
            "DISCRETE_INT_TRAP",
            "WARN",
            f"Numeric axis `{axis}` over {ints} is never used arithmetically or ordered — small discrete integers spawn phantom rational probes.",
            suggestion,
            domain=dom,
            line=start_line,
        ))

    # 6. TRIVIAL_CONJUNCTION_THEATER (INFO)
    if len(laws) == 1 and len(program.get("outputs") or ()) == 1:
        only_out, only_rule = next(iter(program["outputs"].items()))
        if (
            only_rule.get("form") == "predicate"
            and only_rule.get("op") == "bool_and"
            and len(only_rule.get("literals") or ()) >= 2
            and all(axis_types.get(k) == {"bool"} for k in sens)
        ):
            findings.append(_finding(
                "TRIVIAL_CONJUNCTION_THEATER",
                "INFO",
                f"Single-law pure Boolean conjunction (`{only_out}` over {len(only_rule['literals'])} Boolean inputs) collapses all failure modes into one `and` gate.",
                "Consider emitting distinct failure-mode strings or splitting orthogonal mechanisms into separate domains/laws so invariants do not live only in comments.",
                domain=dom,
                law=laws[0].name,
                line=start_line + laws[0].line - 1,
            ))

    # 7. EMPTY_SPACE_HOLES (WARN) + copy-pasteable stubs
    hole_stubs = _build_hole_stubs(
        dom,
        probes,
        list((program.get("outputs") or {}).keys()),
        bindings=bindings,
        existing_law_names={law.name for law in laws},
    )
    if probes:
        poles = sum(1 for pr in probes if pr.get("unknown_holes"))
        flips = sum(1 for pr in probes if pr.get("sign_inversions"))
        ranks = sum(1 for pr in probes if pr.get("rank_raisers"))
        first_inp = ", ".join(f"{k}={_ac_literal(v)}" for k, v in sorted((probes[0].get("inputs") or {}).items()))
        extras = []
        if poles:
            extras.append(f"{poles} pole(s)")
        if flips:
            extras.append(f"{flips} sign flip(s)")
        if ranks:
            extras.append(f"{ranks} rank raiser(s)")
        extra_s = f" ({', '.join(extras)})" if extras else ""
        findings.append(_finding(
            "EMPTY_SPACE_HOLES",
            "WARN",
            f"Domain `{dom}` has {len(probes)} empty-space probe(s){extra_s}; first unobserved input: {{{first_inp}}}.",
            "Run `prism ac doctor --emit-stubs` to get copy-pasteable `law fill_...` clauses, or close the domain's discrete axes.",
            domain=dom,
            line=start_line,
        ))

    # 8. POSTURE_CALIBRATION (INFO) — calibrate healthy closed finite cubes without altering evidence.rule_compression
    all_finite_categorical = bool(sens) and all(
        axis_types.get(k, set()).issubset({"bool", "str"}) for k in sens
    )
    cartesian_size = math.prod(st["values"] for st in sens.values()) if sens else 0
    is_closed_healthy_cube = (
        all_finite_categorical
        and len(probes) == 0
        and len(inert_axes) == 0
        and len(rows) == cartesian_size
    )

    outputs_summary: dict[str, dict] = {}
    calibrated_outs: list[str] = []
    for out_k, rule in sorted((program.get("outputs") or {}).items()):
        st = comp["outputs"][out_k]
        raw_posture = st["posture"]
        calibrated = (
            "CLOSED_FINITE_TABLE"
            if (raw_posture == "MEMORIZING_CHAIN" and is_closed_healthy_cube and st["records"] == cartesian_size)
            else raw_posture
        )
        if calibrated != raw_posture:
            calibrated_outs.append(out_k)
        outputs_summary[out_k] = {
            "form": st["form"],
            "formula": formula(rule),
            "raw_posture": raw_posture,
            "posture": calibrated,
            "compression_ratio": st["compression_ratio"],
            "records": st["records"],
            "nodes": st["nodes"],
        }

    if calibrated_outs:
        findings.append(_finding(
            "POSTURE_CALIBRATION",
            "INFO",
            f"Calibrated {', '.join(calibrated_outs)} from `MEMORIZING_CHAIN` to `CLOSED_FINITE_TABLE` (exhaustive {len(rows)}-row finite cube, 0 holes, 0 inert axes).",
            "No action needed — finite multi-axis categorical tables are healthy even when represented as decision trees.",
            domain=dom,
            line=start_line,
        ))

    return (
        {
            "domain": dom,
            "start_line": start_line,
            "ok": True,
            "laws": len(laws),
            "records": len(rows),
            "inputs": list(program.get("inputs") or ()),
            "outputs": outputs_summary,
            "axis_sensitivity": sens,
            "invariants": _json_safe_value(invs),
            "probes": _json_safe_value(probes),
            "probe_kinds_all": probe_kinds_all,
            "hole_stubs": hole_stubs,
        },
        findings,
    )


def diagnose_ac(text: str, *, domain: str | None = None, probe_limit: int = 6) -> dict:
    """Diagnose a single- or multi-domain `.ac` contract with actionable fixes.

    Returns a deterministic, JSON-serializable report containing ``verdict``
    (``PASS`` | ``WARN`` | ``FAIL``), per-domain ``axis_sensitivity``, calibrated
    postures, structured ``findings[]``, and ``hole_stubs[]``.
    """
    if not isinstance(text, str):
        raise ValueError("expected .ac source text")
    if type(probe_limit) is not int or probe_limit < 1:
        raise ValueError("probe_limit must be a positive integer")

    clean_text = text.removeprefix("\ufeff")
    sha16 = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()[:16]

    try:
        dom_map = parse_domains(clean_text)
    except ValueError as exc:
        findings = _diagnose_parse_domains_error(clean_text, exc)
        return {
            "format": "prism-ac-doctor-1",
            "verdict": "FAIL",
            "source_sha256": sha16,
            "multi_domain": False,
            "summary": {
                "domains": 0,
                "domains_ok": 0,
                "domains_failed": 1,
                "laws": 0,
                "records": 0,
                "holes": 0,
                "fail_count": len(findings),
                "warn_count": 0,
                "info_count": 0,
            },
            "domains": {},
            "findings": findings,
            "hole_stubs": [],
        }

    starts = _domain_start_lines(clean_text)
    multi_domain = len(dom_map) > 1

    if domain is not None:
        if domain not in dom_map:
            avail = ", ".join(dom_map.keys())
            findings = [_finding(
                "UNKNOWN_DOMAIN",
                "FAIL",
                f"Domain `{domain}` not found in contract.",
                f"Pass one of the available domains via `--domain`: {avail}.",
                domain=domain,
                line=1,
            )]
            return {
                "format": "prism-ac-doctor-1",
                "verdict": "FAIL",
                "source_sha256": sha16,
                "multi_domain": multi_domain,
                "summary": {
                    "domains": 0,
                    "domains_ok": 0,
                    "domains_failed": 1,
                    "laws": 0,
                    "records": 0,
                    "holes": 0,
                    "fail_count": 1,
                    "warn_count": 0,
                    "info_count": 0,
                },
                "domains": {},
                "findings": findings,
                "hole_stubs": [],
            }
        selected = {domain: dom_map[domain]}
    else:
        selected = dom_map

    domains_out: dict[str, dict] = {}
    all_findings: list[dict] = []
    all_stubs: list[dict] = []
    domains_ok = 0
    domains_failed = 0
    total_laws = 0
    total_records = 0
    total_holes = 0

    for dname, dsrc in selected.items():
        d_report, d_findings = _lint_domain(
            dname,
            dsrc,
            starts.get(dname, 1),
            probe_limit=probe_limit,
        )
        domains_out[dname] = d_report
        all_findings.extend(d_findings)
        all_stubs.extend(d_report["hole_stubs"])
        if d_report["ok"]:
            domains_ok += 1
            total_laws += d_report["laws"]
            total_records += d_report["records"]
            total_holes += len(d_report["probes"])
        else:
            domains_failed += 1

    fail_count = sum(1 for f in all_findings if f["severity"] == "FAIL")
    warn_count = sum(1 for f in all_findings if f["severity"] == "WARN")
    info_count = sum(1 for f in all_findings if f["severity"] == "INFO")

    if fail_count > 0 or domains_failed > 0:
        verdict = "FAIL"
    elif warn_count > 0:
        verdict = "WARN"
    else:
        verdict = "PASS"

    return {
        "format": "prism-ac-doctor-1",
        "verdict": verdict,
        "source_sha256": sha16,
        "multi_domain": multi_domain,
        "summary": {
            "domains": len(selected),
            "domains_ok": domains_ok,
            "domains_failed": domains_failed,
            "laws": total_laws,
            "records": total_records,
            "holes": total_holes,
            "fail_count": fail_count,
            "warn_count": warn_count,
            "info_count": info_count,
        },
        "domains": domains_out,
        "findings": all_findings,
        "hole_stubs": all_stubs,
    }


def format_doctor_report(report: dict, *, emit_stubs: bool = False) -> str:
    """Render a compact, agent-friendly plain-text doctor summary."""
    sm = report["summary"]
    lines = [
        f"PRISM AC DOCTOR | verdict={report['verdict']} | domains={sm['domains']} "
        f"(ok={sm['domains_ok']}, fail={sm['domains_failed']}) | laws={sm['laws']} | "
        f"records={sm['records']} | holes={sm['holes']} | "
        f"findings=F:{sm['fail_count']}/W:{sm['warn_count']}/I:{sm['info_count']} | "
        f"sha256={report['source_sha256']}"
    ]

    for dname, drep in report["domains"].items():
        if not drep["ok"]:
            lines.append(f"  domain {dname} (line {drep['start_line']}): FAILED")
            continue
        postures = ", ".join(
            f"{k}={st['posture']}({st['compression_ratio']}x)"
            for k, st in sorted(drep["outputs"].items())
        )
        lines.append(
            f"  domain {dname} (line {drep['start_line']}, laws={drep['laws']}, "
            f"records={drep['records']}, holes={len(drep['probes'])}): {postures}"
        )
        sens = drep.get("axis_sensitivity") or {}
        if sens:
            ax_parts = []
            for ax, st in sorted(sens.items()):
                flag = " INERT!" if st["inert"] else ""
                ax_parts.append(f"{ax}({st['flips']}/{st['pairs']} flips{flag})")
            lines.append("    axes: " + ", ".join(ax_parts))

    if report["findings"]:
        lines.append("Findings:")
        for f in report["findings"]:
            loc_parts = [p for p in (f.get("domain"), f.get("law")) if p]
            loc = ".".join(loc_parts)
            if f.get("line") is not None:
                loc = f"{loc}:{f['line']}" if loc else f"line {f['line']}"
            loc_s = f" ({loc})" if loc else ""
            lines.append(f"  [{f['severity']:4s}] {f['code']}{loc_s}: {f['message']}")
            lines.append(f"         -> Fix: {f['fix']}")

    if emit_stubs and report.get("hole_stubs"):
        lines.append(f"Hole Stubs ({len(report['hole_stubs'])}):")
        for item in report["hole_stubs"]:
            lines.append(f"# domain {item['domain']}")
            lines.append(item["stub"].rstrip("\n"))

    return "\n".join(lines) + "\n"
