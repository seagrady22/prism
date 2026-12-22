"""Infer a finite domain contract from aligned, structured examples.

No callable identities, source, aliases or observations are needed here.
Cases are (input record, expected vector). A missing field differs from a
present null. Search only small input vocabularies, with explicit abstention.
"""
from collections import defaultdict
from itertools import combinations, permutations
import json


def kind(value):
    if value is None:
        return "null"
    if type(value) in (float, int):
        return "number"
    return type(value).__name__


def _value(value):
    # Preserve Boolean vs numeric distinctions and normalize equal 1 and 1.0.
    if kind(value) == "number":
        return ("number", value)
    return (kind(value), json.dumps(value, sort_keys=True, allow_nan=False))


def _group(cases, names):
    groups = defaultdict(dict)
    for index, (row, expected) in enumerate(cases):
        key = tuple(_value(row[k]) if k in row else () for k in names)
        groups[key].setdefault(tuple(map(_value, expected)), index)
    return groups


def contract(cases):
    """Report visible fields, contradictions and all inclusion-minimal keys.

    A key determines the expected vector on these cases only. Dropping a
    field and observing a collision is stronger evidence than its presence.
    """
    if not cases or len({len(y) for _, y in cases}) != 1:
        raise ValueError("Need cases with one consistent result width")
    names = sorted(set().union(*(x for x, _ in cases)))
    if len(names) > 12:
        raise ValueError("Exhaustive search is limited to 12 input fields")
    inputs = {k: sorted({kind(x[k]) if k in x else "absent" for x, _ in cases})
              for k in names}
    outputs = [sorted({kind(v) for v in col}) for col in zip(*(y for _, y in cases))]
    groups = _group(cases, names)
    conflicts = [list(group.values()) for group in groups.values() if len(group) > 1]
    result = dict(inputs=inputs, outputs=outputs, conflicts=conflicts,
                  min_states=max(map(len, groups.values())), witnesses={}, keys=[])
    if conflicts:
        return result
    for k in names:
        reduced = _group(cases, [n for n in names if n != k])
        pair = next((list(g.values())[:2] for g in reduced.values() if len(g) > 1), None)
        if pair:
            result["witnesses"][k] = pair
    must = sorted(result["witnesses"])
    rest = sorted(set(names) - set(must))
    for width in range(len(rest) + 1):
        for extra in combinations(rest, width):
            subset = sorted([*must, *extra])
            if any(set(k).issubset(subset) for k in result["keys"]):
                continue
            if all(len(g) == 1 for g in _group(cases, subset).values()):
                result["keys"].append(subset)
    return result


def _shape(row):
    return tuple((k, ("number",) if kind(v) == "number" else _value(v))
                 for k, v in sorted(row.items()))


def _leaves(cases, numbers):
    """Consider copying any numeric field or returning a constant per output."""
    leaves = []
    for j, column in enumerate(zip(*(y for _, y in cases))):
        options = []
        if len({_value(v) for v in column}) == 1:
            options.append(("constant", column[0]))
        for k in numbers:
            if all(_value(x[k]) == _value(y[j]) for x, y in cases):
                options.append(("copy", k))
        if not options:
            return None
        leaves.append(options)
    return leaves


def fit(cases):
    """Fit per-category rules with at most one comparison of numeric inputs."""
    groups = defaultdict(list)
    for x, y in cases:
        groups[_shape(x)].append((x, y))
    model = {}
    for key, group in groups.items():
        numbers = [k for k, t in key if t == ("number",)]
        leaf = _leaves(group, numbers)
        if leaf is not None:
            model[key] = [(None, [leaf])]
            continue
        choices = []
        for a, b in permutations(numbers, 2):
            sides = [[], []]
            for x, y in group:
                sides[int(x[a] > x[b])].append((x, y))
            if all(sides):
                leaves = [_leaves(part, numbers) for part in sides]
                if all(leaves):
                    choices.append(((a, b), leaves))
        model[key] = choices
    return model


def predict(model, row):
    """Use only unanimous predictions. None means abstain, [None] means null."""
    answers = []
    for comparison, leaves in model.get(_shape(row), ()):
        side = 0 if comparison is None else int(row[comparison[0]] > row[comparison[1]])
        result = []
        for options in leaves[side]:
            values = [row[v] if op == "copy" else v for op, v in options]
            if len({_value(v) for v in values}) != 1:
                return None
            result.append(values[0])
        answers.append(result)
    if answers and len({tuple(map(_value, ans)) for ans in answers}) == 1:
        return answers[0]
    return None


def forecast(cases, challenge):
    model = fit(cases)
    return [predict(model, row) for row in challenge]


if __name__ == "__main__":
    import sys
    batches = json.load(sys.stdin)
    json.dump({key: {"contract": contract(data["cases"]),
                     "predictions": forecast(data["cases"], data.get("challenge", []))}
               for key, data in batches.items()}, sys.stdout, allow_nan=False)
