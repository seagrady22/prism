"""Read a small, finite language of acceptance criteria. No executable imports.

A law expands to records of inputs and partial expected observations. Names
are domain vocabulary. There are no function names, signatures or adapters.
"""
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
import ast
import math
import operator
import re
from prism.skeleton_types import split_source_lines

_NAME = r"[a-z][a-z0-9_]*"
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}
_TEST = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Gt: operator.gt,
         ast.GtE: operator.ge, ast.Lt: operator.lt, ast.LtE: operator.le}
_CONSTANTS = {"true": True, "false": False, "null": None}
MAX_CASES = 10000


@dataclass(frozen=True)
class Law:
    name: str
    defaults: dict
    cases: list
    line: int


def _numeric(v):
    if type(v) not in (int, Fraction):
        raise ValueError("arithmetic needs numbers")
    if max(v.numerator.bit_length(), v.denominator.bit_length()) > 512:
        raise ValueError("number too large")
    return Fraction(v)


def _value(node, row):
    if isinstance(node, ast.Name):
        if node.id in _CONSTANTS:
            return _CONSTANTS[node.id]
        if node.id not in row:
            raise ValueError(f"unknown field {node.id}")
        return row[node.id]
    if isinstance(node, ast.Constant):
        if type(node.value) is str:
            return node.value
        if type(node.value) is int:
            return _numeric(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _numeric(_value(node.operand, row))
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        v = _value(node.operand, row)
        if type(v) is not bool:
            raise ValueError("not needs a Boolean")
        return not v
    if isinstance(node, ast.BoolOp):
        for part in node.values:
            value = _value(part, row)
            if type(value) is not bool:
                raise ValueError("and/or need Booleans")
            if value == isinstance(node.op, ast.Or):
                return value
        return value
    if isinstance(node, ast.IfExp):
        condition = _value(node.test, row)
        if type(condition) is not bool:
            raise ValueError("if needs a Boolean")
        return _value(node.body if condition else node.orelse, row)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _numeric(_value(node.left, row)), _numeric(_value(node.right, row))
        return _numeric(_OPS[type(node.op)](a, b))
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _TEST:
        x, y = _value(node.left, row), _value(node.comparators[0], row)
        if (type(x) is bool) != (type(y) is bool):
            raise ValueError("Boolean and numeric values cannot be compared")
        if type(x) is bool and not isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
            raise ValueError("Booleans only support == and !=")
        return _TEST[type(node.ops[0])](x, y)
    raise ValueError("use fields, integers, quoted text, true/false/null, arithmetic or a comparison")


def _expr(text):
    if len(text) > 1024:
        raise ValueError("expression too long")
    node = ast.parse(text, mode="eval").body
    if sum(1 for _ in ast.walk(node)) > 150:
        raise ValueError("expression too large")
    allowed = (ast.List, ast.Load, ast.Name, ast.IfExp, ast.UnaryOp, ast.UAdd, ast.USub,
               ast.BoolOp, ast.And, ast.Or, ast.Not,
               ast.Constant, ast.BinOp, ast.Compare, *_OPS, *_TEST)
    if any(type(part) not in allowed for part in ast.walk(node)):
        raise ValueError("unsupported expression")
    return node


def _expand(name, start, body):
    dimensions, defaults, observations, guards = {}, {}, {}, []
    for line, stmt in body:
        if stmt.startswith("where "):
            guards.append(_expr(stmt[6:]))
            continue
        match = re.fullmatch(rf"(for|given|default|expect) +({_NAME}) +(in|=) +(.+)", stmt)
        if not match:
            raise ValueError(f"invalid clause on line {line}")
        op, key, symbol, source = match.groups()
        if key in _CONSTANTS or (op == "for") != (symbol == "in"):
            raise ValueError(f"invalid binding on line {line}")
        store = defaults if op == "default" else observations if op == "expect" else dimensions
        if key in store:
            raise ValueError(f"duplicate {key} on line {line}")
        expr = _expr(source)
        if op == "for":
            if not isinstance(expr, ast.List) or not expr.elts:
                raise ValueError("for needs a nonempty list")
            store[key] = [_value(v, {}) for v in expr.elts]
        elif op == "given":
            store[key] = [_value(expr, {})]
        elif op == "default":
            store[key] = _value(expr, {})
        else:
            store[key] = expr
    if defaults.keys() - dimensions.keys():
        raise ValueError("defaults must name a field in this law")
    if not observations:
        raise ValueError("missing expect")
    if math.prod(map(len, dimensions.values())) > MAX_CASES:
        raise ValueError("too many combinations")
    cases = []
    for values in product(*dimensions.values()):
        x = dict(zip(dimensions, values))
        conditions = [_value(test, x) for test in guards]
        if any(type(v) is not bool for v in conditions):
            raise ValueError("where needs a Boolean")
        if all(conditions):
            cases.append((x, {k: _value(expr, x) for k, expr in observations.items()}))
    if not cases:
        raise ValueError("no applicable cases")
    return Law(name, defaults, cases, start)


def parse(text):
    """Return domain and ordered laws. Each law introduces a new release."""
    rows = [(n, s.strip()) for n, s in enumerate(split_source_lines(text.removeprefix("\ufeff")), 1)
            if s.strip() and not s.lstrip().startswith("#")]
    if not rows or not re.fullmatch(rf"domain +{_NAME}", rows[0][1]):
        raise ValueError("expected domain name")
    for ln, txt in rows[1:]:
        if re.fullmatch(rf"domain +{_NAME}", txt):
            raise ValueError(
                f"multiple domain blocks found on line {ln}; "
                "use prism.ac.parse_domains() for multi-domain .ac files"
            )
    domain = rows[0][1].split()[1]
    laws, seen = [], set()
    total = 0
    i = 1
    while i < len(rows):
        start, header = rows[i]
        if not re.fullmatch(rf"law +{_NAME}", header):
            raise ValueError(f"expected law on line {start}")
        name = header.split()[1]
        if name in seen:
            raise ValueError(f"duplicate law {name}")
        seen.add(name)
        j = i + 1
        while j < len(rows) and not rows[j][1].startswith("law "):
            j += 1
        try:
            laws.append(_expand(name, start, rows[i+1:j]))
        except (ArithmeticError, SyntaxError, TypeError, ValueError) as e:
            raise ValueError(f"{domain}.{name} starting at line {start} — {e}") from e
        total += len(laws[-1].cases)
        if total > MAX_CASES:
            raise ValueError(f"supply 1 to {MAX_CASES} cases")
        i = j
    if not laws:
        raise ValueError(f"supply 1 to {MAX_CASES} cases")
    return domain, laws


def parse_domains(text):
    """Split a single- or multi-domain `.ac` text into `{domain_name: domain_source}`.

    Preserves exact single-domain `.ac` compatibility while removing manual string-splitting
    ceremony when a file declares multiple `domain <name>` blocks.
    """
    if not isinstance(text, str):
        raise ValueError("expected .ac source text")
    raw_lines = split_source_lines(text.removeprefix("\ufeff"))
    domains = {}
    cur_name = None
    cur_lines = []
    for lineno, line in enumerate(raw_lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            if cur_name is not None:
                cur_lines.append(line)
            continue
        if stripped.startswith("domain "):
            if not re.fullmatch(rf"domain +{_NAME}", stripped):
                raise ValueError(f"invalid domain header on line {lineno}: {stripped!r} (expected 'domain <lowercase_name>')")
            if cur_name is not None:
                domains[cur_name] = "\n".join(cur_lines).strip() + "\n"
            cur_name = stripped.split()[1]
            if cur_name in domains:
                raise ValueError(f"duplicate domain {cur_name!r} on line {lineno}")
            cur_lines = [line]
        else:
            if cur_name is None:
                raise ValueError(f"expected 'domain <name>' before statement on line {lineno}")
            cur_lines.append(line)
    if cur_name is not None:
        domains[cur_name] = "\n".join(cur_lines).strip() + "\n"
    if not domains:
        raise ValueError("expected at least one domain block")
    return domains


def _identity(x):
    return tuple((name, type(v).__name__, v) for name, v in sorted(x.items()))


def combine(laws):
    """Combine partial observations. A new default also expands older records."""
    defaults, rows, evidence = {}, {}, {}
    for law in laws:
        for k, v in law.defaults.items():
            if k in defaults and (type(defaults[k]) != type(v) or defaults[k] != v):
                raise ValueError(f"{law.name} changed the default for {k}")
            defaults[k] = v
    for law in laws:
        for raw, y in law.cases:
            x = {**defaults, **raw}
            key = _identity(x)
            _, result = rows.setdefault(key, (x, {}))
            for k, value in y.items():
                if k in result and (type(value) != type(result[k]) or value != result[k]):
                    raise ValueError(f"{evidence[key,k]} and {law.name} disagree on {k} for {x}")
                result[k] = value
                evidence[key, k] = law.name
    return defaults, list(rows.values())
