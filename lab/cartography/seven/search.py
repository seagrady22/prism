"""Bounded expression search over positional records, with no task-specific vocabulary.

Each experiment uses dense scalar records. A candidate must agree on an entire
column. The finite grammar is deliberately small and can abstain.
"""
from collections import defaultdict
from fractions import Fraction
from itertools import combinations, permutations
import operator
import re


OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul,
       "/": operator.truediv, "//": operator.floordiv, "%": operator.mod}


def terms(columns, depth):
    """Keep a shortest representative for each value vector."""
    size = len(next(iter(columns.values())))
    first = [(name, values) for name, values in columns.items()]
    first.extend((str(i), (Fraction(i), )*size) for i in (0, 1))
    seen = {v for _, v in first}
    levels = [first]
    yield first
    for cost in range(1, depth+1):
        fresh = []
        for left in range(cost):
            for a, av in levels[left]:
                for b, bv in levels[cost-1-left]:
                    for symbol, op in OPS.items():
                        if symbol in {"+", "*"} and a > b:
                            continue
                        try:
                            values = tuple(map(op, av, bv))
                        except ZeroDivisionError:
                            continue
                        if values not in seen:
                            fresh.append((f"({a} {symbol} {b})", values))
                            seen.add(values)
        levels.append(fresh)
        yield fresh


def numeric(columns, goal):
    # A proportional relationship can have a constant absent from the inputs.
    for name, values in columns.items():
        if values == goal:
            return name
        if any(values):
            k = next(y/x for x, y in zip(values, goal) if x)
            if all(x*k == y for x, y in zip(values, goal)):
                return f"({name} * ({k}))"
    for level in terms(columns, 2):
        for name, values in level:
            if values == goal:
                return name
    return None


def boolean(columns, goal):
    """Find an exact comparison or the conjunction of two comparisons."""
    pool = [item for level in terms(columns, 1) for item in level]
    pool.sort(key=lambda item: (len(item[0]), item[0]))
    useful = {}
    for (a, av), (b, bv) in permutations(pool, 2):
        for symbol, op in (("==", operator.eq), ("<", operator.lt), ("<=", operator.le)):
            mask = tuple(map(op, av, bv))
            if mask == goal:
                return f"({a} {symbol} {b})"
            if not all(mask) and all(m or not y for m, y in zip(mask, goal)):
                useful.setdefault(mask, f"({a} {symbol} {b})")
    ordered = sorted(useful, key=lambda m: (len(useful[m]), useful[m]))
    for left, right in combinations(ordered, 2):
        if tuple(a and b for a, b in zip(left, right)) == goal:
            return f"({useful[left]} and {useful[right]})"
    return None


def rule(columns, goal):
    if all(v is None for v in goal):
        return "null"
    if all(type(v) is bool for v in goal):
        if len(set(goal)) == 1:
            return str(goal[0]).lower()
        return boolean(columns, goal)
    if all(type(v) is Fraction for v in goal):
        if len(set(goal)) == 1:
            return str(goal[0])
        return numeric(columns, goal)
    return None


def compositions(rows, inputs, outputs):
    """Look for output-to-input substitutions witnessed everywhere in the table."""
    def key(row):
        return tuple((type(row[k]), row[k]) for k in inputs)
    table = {key(r["inputs"]): r["expected"] for r in rows}
    links = []
    for first, second in permutations(outputs, 2):
        if len({r["expected"][second] for r in rows}) < 2:
            continue
        for slot in inputs:
            for row in rows:
                x, y = row["inputs"], row["expected"]
                changed = table.get(key({**x, slot: y[first]}))
                if (not changed or type(changed[first]) is not type(y[second])
                        or changed[first] != y[second]):
                    break
            else:
                if any(r["expected"][first] != r["expected"][second] for r in rows):
                    links.append(dict(output=first, input=slot, predicts=second, rows=len(rows)))
    return links


def partitions(rows, tags):
    """Group categorical values by where they admit non-null observations."""
    groups = {}
    for field in tags:
        support = defaultdict(set)
        for row in rows:
            other = tuple((k, v) for k, v in sorted(row["inputs"].items()) if k != field)
            present = tuple(sorted(k for k, v in row["expected"].items() if v is not None))
            support[row["inputs"][field]].add((other, present))
        classes = defaultdict(list)
        for value, signature in support.items():
            classes[frozenset(signature)].append(value)
        groups[field] = sorted(sorted(v) for v in classes.values())
    return groups


def constants(rows, outputs):
    """Look for quantities preserved when several observables vary together."""
    columns = {k: [r["expected"][k] for r in rows] for k in outputs}
    found = {}
    for left, right in combinations(outputs, 2):
        a, b = columns[left], columns[right]
        if not all(type(v) is Fraction for v in a+b) or min(len(set(a)), len(set(b))) < 2:
            continue
        for symbol, op in OPS.items():
            try:
                values = set(map(op, a, b))
            except ZeroDivisionError:
                continue
            if len(values) == 1:
                found[f"{left} {symbol} {right}"] = str(values.pop())
    return found


def fit(rows):
    """Only opaque input/output slots and typed values enter this function."""
    inputs = sorted(rows[0]["inputs"])
    outputs = sorted(rows[0]["expected"])
    if any(sorted(r["inputs"]) != inputs or sorted(r["expected"]) != outputs for r in rows):
        raise ValueError("this experiment requires complete records")
    tags = [k for k in inputs if all(isinstance(r["inputs"][k], str) for r in rows)]
    numbers = [k for k in inputs if all(type(r["inputs"][k]) is Fraction for r in rows)]
    if not numbers or len(numbers) > 4 or len(numbers)+len(tags) != len(inputs):
        raise ValueError("expected one to four numeric columns and optional categorical labels")
    groups = defaultdict(list)
    for r in rows:
        groups[tuple(r["inputs"][k] for k in tags)].append(r)
    models = []
    links = compositions(rows, inputs, outputs)
    for identity, cases in sorted(groups.items()):
        columns = {k: tuple(r["inputs"][k] for r in cases) for k in numbers}
        rules = {k: rule(columns, tuple(r["expected"][k] for r in cases)) for k in outputs}
        for link in links:
            # Inline only within a single group. Other cases would need dynamic dispatch.
            expr, target = rules[link["output"]], link["predicts"]
            if not tags and expr and rules[target] is None:
                rules[target] = re.sub(r"\b" + link["input"] + r"\b", f"({expr})", expr)
        models.append(dict(when=dict(zip(tags, identity)), rules=rules))
    return dict(groups=models, classes=partitions(rows, tags),
                links=links, constants=constants(rows, outputs))
