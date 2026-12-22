"""Find missing input dimensions by changing one scalar at a time.

The planner only sees anonymous, flat input records. The caller owns the domain
and execution. A reproducible difference is evidence, never a policy decision.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import math
import sys


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def token(value):
    return hashlib.sha256(wire(value).encode()).hexdigest()[:20]


def alternatives(value, observed):
    """Recombine existing scalar values. Only extrapolate fixed bools and numbers."""
    if type(value) is bool:
        return [not value]
    if len(observed) > 1:
        return [x for x in observed if wire(x) != wire(value)]
    if type(value) in (int, float):
        half = value // 2 if type(value) is int else value / 2
        return [x for x in (half, value + 1, 2 * value) if x != value and math.isfinite(x)]
    return []


def plan(records, *, limit=50000):
    """Return distinct directed contrasts and the minimal call list, without labels."""
    if not records:
        raise ValueError("Empty population")
    values = defaultdict(dict)
    originals = {}
    for record in records:
        if not isinstance(record, dict) or not record:
            raise ValueError("Expected a flat object")
        for key, value in record.items():
            if not isinstance(key, str) or type(value) not in (int, float, bool, str, type(None)):
                raise ValueError("Only named scalar inputs are supported")
            values[key][wire(value)] = value
        originals[token(record)] = dict(record)
    calls = dict(originals)
    fields, contrasts = {}, []
    for field in sorted(values):
        seen = [values[field][k] for k in sorted(values[field])]
        present = sum(field in r for r in originals.values())
        fixed = len(seen) == 1 and present == len(originals)
        fields[field] = {"fixed": fixed, "distinct": len(seen), "present": present,
                         "paired": 0, "new": 0}
        used = set()
        for left, source in originals.items():
            if field not in source:
                continue
            for value in alternatives(source[field], seen):
                changed = source | {field: value}
                right = token(changed)
                pair = tuple(sorted((left, right)))
                if pair in used:
                    continue
                used.add(pair)
                if len(contrasts) >= limit:
                    raise ValueError("Probe budget exceeded. Narrow the input population.")
                if right in calls and wire(calls[right]) != wire(changed):
                    raise ValueError("Ambiguous call identifier")
                calls[right] = changed
                kind = "paired" if right in originals else "new"
                fields[field][kind] += 1
                contrasts.append({"field": field, "left": left, "right": right, "kind": kind})
    return {"fields": fields, "originals": list(originals), "calls": calls, "contrasts": contrasts}


def changes(before, after):
    """Retain type-only changes separately from changed numeric values."""
    if not isinstance(before, list) or not isinstance(after, list) or len(before) != len(after):
        before, after = [before], [after]
    values, types = [], []
    for pos, (a, b) in enumerate(zip(before, after, strict=True)):
        if wire(a) == wire(b):
            continue
        equal_number = type(a) in (int, float) and type(b) in (int, float) and a == b
        (types if equal_number else values).append(pos)
    return {"values": values, "representation": types}


def analyze(design, first, repeat):
    """Require matching observations in two runs. Unsupported calls provide no label."""
    for result in (first, repeat):
        if result.keys() != design["calls"].keys():
            raise ValueError("Incomplete or unknown call")
    rows = []
    for pair in design["contrasts"]:
        field, a, b = (pair[k] for k in ("field", "left", "right"))
        left, right = design["calls"][a], design["calls"][b]
        if (left.keys() != right.keys() or
                [k for k in left if wire(left[k]) != wire(right[k])] != [field]):
            raise ValueError("Contrast must change exactly the named input")
        if any(wire(first[k]) != wire(repeat[k]) for k in (a, b)):
            rows.append(pair | {"status": "unstable"})
        elif any(first[k].get("status") != "observed" for k in (a, b)):
            rows.append(pair | {"status": "unobserved"})
        else:
            diff = changes(first[a]["result"], first[b]["result"])
            status = "changed" if diff["values"] else "representation" if diff["representation"] else "same"
            rows.append(pair | {"status": status, **diff})
    return rows


def omitted(design, contrasts, projection):
    """A binding loses information if it maps differing outcomes to the same model input."""
    return sorted({c["field"] for c in contrasts if c["status"] == "changed"
                   and wire(projection(design["calls"][c["left"]])) ==
                       wire(projection(design["calls"][c["right"]]))})


def criterion(entry, field, before, after, expected, changed):
    """Create two linked, explicitly provisional cases in Prism's snapshot format."""
    if before.keys() != after.keys() or [k for k in before if wire(before[k]) != wire(after[k])] != [field]:
        raise ValueError("Invalid binding pair")
    delta = changes(expected, changed)
    if not delta["values"]:
        raise ValueError("No change in observed value")
    pair = token([entry, field, before, after, expected, changed])
    return {"id": pair, "status": "proposed", "field": field, "delta": delta,
            "cases": [{"goal": f"proposed-{pair}-{side}", "entry": entry, "kwargs": kw, "expect": result}
                      for side, kw, result in (("before", before, expected), ("after", after, changed))]}


if __name__ == "__main__":
    # Separate process to make the name-free planning boundary reproducible.
    print(wire(plan(json.load(sys.stdin))))
