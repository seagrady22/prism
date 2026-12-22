"""Generate small record-oriented programs from grouped input/expected pairs.

The learner knows neither application declarations nor executable targets.
Missing, null and false are distinct. Each decision asks for one or two
fields. A return copies a value, parses a number or emits a literal.
"""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from itertools import permutations
import json
import math
import re

_RATIONAL_RE = re.compile(r"-?[0-9]+(?:/[1-9][0-9]*)?")
_MAX_RATIONAL_BITS = 1024
_MAX_RATIONAL_CHARS = 620


def serial(value):
    if type(value) is Fraction:
        return {"$rational": str(value)}
    raise TypeError(type(value))


def decode(data):
    def _hook(d):
        if list(d) == ["$rational"]:
            raw = d["$rational"]
            if (
                not isinstance(raw, str)
                or len(raw) > _MAX_RATIONAL_CHARS
                or not _RATIONAL_RE.fullmatch(raw)
            ):
                raise ValueError(f"invalid $rational payload: {raw!r}")
            val = Fraction(raw)
            if max(val.numerator.bit_length(), val.denominator.bit_length()) > _MAX_RATIONAL_BITS:
                raise ValueError(f"$rational exceeds {_MAX_RATIONAL_BITS}-bit limit")
            return val
        return d

    def _finite_float(raw):
        val = float(raw)
        if not math.isfinite(val):
            raise ValueError(f"non-finite JSON number: {raw!r}")
        return val

    def _reject_const(raw):
        raise ValueError(f"non-finite JSON constant: {raw!r}")

    return json.loads(data, object_hook=_hook, parse_float=_finite_float, parse_constant=_reject_const)


def freeze(value):
    return json.dumps(value, default=serial, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def number(v):
    """Parse a finite numeric scalar exactly as int or Fraction without float drift."""
    if type(v) in (int, Fraction):
        return v
    if type(v) is float:
        return v if math.isfinite(v) else None
    if type(v) is not str or not v or len(v) > 64 or v != v.strip() or "_" in v:
        return None
    try:
        exact = Decimal(v)
        if not exact.is_finite():
            return None
        if exact == 0:
            return 0
        if abs(exact.adjusted()) > 300:
            return None
        if exact == exact.to_integral_value():
            return int(exact)
        parsed = Fraction(exact)
        if max(parsed.numerator.bit_length(), parsed.denominator.bit_length()) > _MAX_RATIONAL_BITS:
            return None
        return parsed
    except (InvalidOperation, OverflowError, ValueError):
        return None


def same(a, b):
    if type(a) in (float, int, Fraction) and type(b) in (float, int, Fraction):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(u, v) for u, v in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def check(test, row):
    op, key, arg = test
    if op == "given":
        return key in row
    if op == "present":
        return row.get(key) is not None
    if op == "numeric":
        return number(row.get(key)) is not None
    if op == "equals":
        return key in row and same(row[key], arg)
    if op == "greater":
        a, b = number(row.get(key)), number(row.get(arg))
        return a is not None and b is not None and a > b
    raise ValueError(op)


def _tests(rows, keys):
    numeric = []
    for k in keys:
        yield ["given", k, None]
        yield ["present", k, None]
        yield ["numeric", k, None]
        values = {freeze(x[k]): x[k] for x in rows if k in x}
        if any(number(v) is not None for v in values.values()):
            numeric.append(k)
        for value in values.values():
            if type(value) is bool:
                yield ["equals", k, value]
    for a, b in permutations(numeric, 2):
        yield ["greater", a, b]
    for k in keys:
        values = {freeze(x[k]): x[k] for x in rows if k in x}
        for v in sorted(values):
            yield ["equals", k, values[v]]


def _terms(row, y):
    result = []
    for k in sorted(row):
        if same(y, row[k]):
            result.append(["copy", k])
    if type(y) in (int, float, Fraction):
        for k in sorted(row):
            if (parsed := number(row[k])) is not None and same(parsed, y):
                result.append(["parse", k])
    result.append(["literal", y])
    return result


def _pack(value):
    return value if type(value) is list else [value]


def _emit(cases):
    x, y = cases[0]
    if not all(type(o) is type(y) or (type(o) in (int, float, Fraction) and type(y) in (int, float, Fraction))
               for _, o in cases):
        return None
    if not all(len(_pack(o)) == len(_pack(y)) for _, o in cases):
        return None
    fields = []
    for j, v in enumerate(_pack(y)):
        values = [_pack(o)[j] for _, o in cases]
        if all(same(a, v) for a in values):
            fields.append(["literal", v])
            continue
        for op, key in _terms(x, v)[:-1]:
            if op == "copy":
                if all(key in row and same(val, row[key]) for (row, _), val in zip(cases, values)):
                    fields.append([op, key])
                    break
            else:
                if all(
                    key in row and (parsed := number(row[key])) is not None and same(val, parsed)
                    for (row, _), val in zip(cases, values)
                ):
                    fields.append([op, key])
                    break
        else:
            return None
    return {"emit": fields, "vector": isinstance(y, list)}


def _impurity(counts):
    n = sum(counts.values())
    return n - sum(c*c for c in counts.values()) / n


def _build(cases):
    leaf = _emit(cases)
    if leaf is not None:
        return leaf
    rows = [x for x, _ in cases]
    keys = sorted(set().union(*(row.keys() for row in rows)))
    # Favor splits that separate different output templates. A higher
    # priority predicate breaks an exact tie, in the order in _tests.
    labels = [freeze([_terms(x, y)[0] for y in _pack(out)]) for x, out in cases]
    best, score, masks = None, math.inf, set()
    for test in _tests(rows, keys):
        mask = tuple(check(test, row) for row in rows)
        if not any(mask) or all(mask) or mask in masks:
            continue
        masks.add(mask)
        sides = [Counter(), Counter()]
        for branch, label in zip(mask, labels):
            sides[branch][label] += 1
        loss = sum(map(_impurity, sides))
        if loss < score:
            best, score = (test, mask), loss
    if best is None:
        return {"unknown": "indistinguishable"}
    test, mask = best
    return {"test": test, "branches": [
        _build([case for case, flag in zip(cases, mask) if flag == branch])
        for branch in (False, True)]}


def interface(tree):
    if "emit" in tree:
        return {v for op, v in tree["emit"] if op != "literal"}
    if "test" not in tree:
        return set()
    op, k, v = tree["test"]
    keys = {k, v} if op == "greater" else {k}
    return keys.union(*(interface(b) for b in tree["branches"]))


def synthesize(cases):
    """Keep contradictions unresolved. No last-write-wins semantics."""
    groups = defaultdict(list)
    for row, target in cases:
        groups[freeze(row)].append(target)
    conflicts = []
    unique = []
    for encoded in sorted(groups):
        first, *others = groups[encoded]
        if any(not same(first, v) for v in others):
            conflicts.append(encoded)
        else:
            unique.append((decode(encoded), first))
    tree = _build(unique) if unique else {"unknown": "no examples"}
    fields = sorted(interface(tree))
    if conflicts or len(unique) == 1:
        # The coverage guard inspects the full record, even for a constant.
        fields = sorted({k for encoded in groups for k in json.loads(encoded)})
    required = sorted(k for k in fields if unique and all(k in row for row, _ in unique))
    return {"tree": tree, "fields": fields, "required": required, "conflicts": conflicts,
            "single": freeze(unique[0][0]) if len(unique) == 1 else None}


def bind_fields(program, names):
    """Bind column slots on a new decision tree, including its exact-record guards."""
    def bind_record(encoded):
        return freeze({names[k]: v for k, v in decode(encoded).items()})

    program["fields"] = sorted(names[k] for k in program["fields"])
    if "required" in program:
        program["required"] = sorted(names[k] for k in program["required"])
    if program["single"] is not None:
        program["single"] = bind_record(program["single"])
    program["conflicts"] = [bind_record(row) for row in program["conflicts"]]
    pending = [program["tree"]]
    while pending:
        node = pending.pop()
        if "test" in node:
            test = node["test"]
            test[1] = names[test[1]]
            if test[0] == "greater":
                test[2] = names[test[2]]
            pending.extend(node["branches"])
        for field in node.get("emit", ()):
            if field[0] in {"copy", "parse"}:
                field[1] = names[field[1]]


def execute(program, row):
    """Return a tagged outcome so missing predictions differ from null."""
    fields = program.get("fields") or ()
    scoped = {k: row[k] for k in fields if k in row} if fields else None
    if program["conflicts"]:
        if freeze(row) in program["conflicts"] or (scoped is not None and freeze(scoped) in program["conflicts"]):
            return {"unknown": "conflicting requirements"}
    if program["single"] is not None:
        if freeze(row) != program["single"] and (scoped is None or freeze(scoped) != program["single"]):
            return {"unknown": "one example"}
    required = program.get("required") or ()
    if any(k not in row for k in required):
        return {"unknown": "missing required field"}
    node = program["tree"]
    while "test" in node:
        node = node["branches"][check(node["test"], row)]
    if "unknown" in node:
        return node
    values = []
    for op, v in node["emit"]:
        if op == "literal":
            values.append(v)
        elif v not in row:
            return {"unknown": "missing field"}
        elif op == "parse":
            value = number(row[v])
            if value is None:
                return {"unknown": "cannot parse number exactly"}
            values.append(value)
        else:
            values.append(row[v])
    return {"result": values if node["vector"] else values[0]}
