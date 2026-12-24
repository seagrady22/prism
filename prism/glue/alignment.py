"""Finite event alignment from common keys or a declared binary coverage design."""
from __future__ import annotations

from itertools import combinations

from .bridge import _digest
from .planner import _fields, _label
from .recursive import _read


def _markers(panel, names, markers):
    if not isinstance(markers, dict) or not 1 <= len(markers) <= 4:
        raise ValueError("expected one to four marker fields")
    size = len(panel["events"])
    for field, streams in markers.items():
        _label(field)
        _fields(streams, names)
        for values in streams.values():
            if not isinstance(values, list) or len(values) != size:
                raise ValueError("expected one marker value per local reading")
            for value in values:
                _label(value)

    def keys(name, fields):
        return list(zip(*(markers[f][name] for f in fields)))

    # The first stream defines event order. Supersets of a bijective key
    # can only agree with its matching or have no matching at all.
    options = {name: {} for name in names[1:]}
    found = {name: [] for name in options}
    for width in range(1, len(markers)+1):
        for fields in combinations(sorted(markers), width):
            reference = keys(names[0], fields)
            if len(set(reference)) != size:
                continue
            for name in options:
                if any(key.issubset(fields) for key in found[name]):
                    continue
                positions = {k: i for i, k in enumerate(keys(name, fields))}
                if len(positions) != size or not positions.keys() == set(reference):
                    continue
                order = tuple(positions[k] for k in reference)
                options[name].setdefault(order, list(fields))
                found[name].append(set(fields))

    choices = {name: list(perms.values()) for name, perms in options.items()}
    if any(not perms for perms in options.values()):
        return dict(status="unmatched", keys=choices, panel=None)
    if any(len(perms) != 1 for perms in options.values()):
        return dict(status="ambiguous", keys=choices, panel=None)
    leaves = [panel["leaves"][0].copy()]
    for leaf in panel["leaves"][1:]:
        order = next(iter(options[leaf["name"]]))
        leaves.append(dict(name=leaf["name"], **{
            k: "".join(leaf[k][i] for i in order) for k in ("observed", "predicted")}))
    return dict(status="resolved", keys=choices,
                panel=dict(panel, events=panel["events"].copy(), leaves=leaves))


def _design(columns):
    """Enumerate value tables, collapsing equivalent permutations of equal bits."""
    size = len(columns[0])
    if size != 1 << (len(columns)-1):
        return
    # Every edge in the remaining cube must change the missing bit.
    # Assign one vertex, then propagate along edges to smaller indices.
    colors = [0]
    for vertex in range(1, size):
        colors.append(1-colors[vertex & (vertex-1)])
    for i, original in enumerate(columns):
        rest = columns[:i] + columns[i+1:]
        vertices = [int("".join(bits), 2) for bits in zip(*rest)]
        if len(set(vertices)) != size:
            continue
        for start in (0, 1):
            restored = "".join(str(colors[v] ^ start) for v in vertices)
            if restored.count("1") == original.count("1"):
                yield columns[:i] + (restored,) + columns[i+1:]


def _question(tables, names, events):
    best = 0
    for j, name in enumerate(names):
        for i, event in enumerate(events):
            ones = sum(t[j][i] == "1" for t in tables)
            score = min(ones, len(tables)-ones)
            if score > best:
                best, result = score, (name, event)
    return result  # Two distinct surviving tables differ in at least one cell.


def _coverage(panel, names, events, authority, evidence):
    scope = _digest(["coverage-v1", authority, panel])
    if not isinstance(evidence, list) or len(evidence) > len(names)*len(events):
        raise ValueError("expected at most one evidence record per cell in total")
    ids = {event: i for i, event in enumerate(events)}
    constraints = []
    for row in evidence:
        _fields(row, ("scope", "source", "event", "leaf", "answer"))
        for field in ("scope", "source", "event", "leaf"):
            _label(row[field])
        if type(row["answer"]) is not int or row["answer"] not in (0, 1):
            raise ValueError("expected a binary integer answer")
        if row["scope"] != scope or row["source"] != authority:
            continue
        if row["event"] not in ids or row["leaf"] not in names:
            raise ValueError("unknown event or leaf")
        constraints.append((names.index(row["leaf"]), ids[row["event"]], str(row["answer"])))

    columns = tuple(leaf["observed"] for leaf in panel["leaves"])
    possible = dict.fromkeys(_design(columns))
    tables = [t for t in possible if all(t[j][i] == b for j, i, b in constraints)]
    result = dict(scope=scope, ignored=len(evidence)-len(constraints),
                  hypotheses=[], next=None, panel=None)
    for t in tables:
        changed = next((j for j in range(len(names)) if t[j] != columns[j]), None)
        if changed is None:
            result["hypotheses"].append(dict(leaf=None, edits=0, values=None))
        else:
            edits = sum(a != b for a, b in zip(columns[changed], t[changed]))
            result["hypotheses"].append(dict(leaf=names[changed], edits=edits, values=t[changed]))
    if not tables:
        return dict(result, status="conflict" if possible else "incompatible")
    if len(tables) > 1:
        leaf, event = _question(tables, names, events)
        result["next"] = dict(leaf=leaf, event=event, scope=scope, source=authority)
        return dict(result, status="ask")
    leaves = [dict(name=name, observed=bits, predicted=bits)
              for name, bits in zip(names, tables[0])]
    return dict(result, status="resolved",
                panel=dict(panel, events=panel["events"].copy(), leaves=leaves))


def align(request: dict) -> dict:
    """Return a panel only if the supplied assumptions yield one alignment."""
    if not isinstance(request, dict) or request.get("mode") not in ("coverage", "markers"):
        raise ValueError("expected mode coverage or markers")
    if request["mode"] == "markers":
        _fields(request, ("mode", "panel", "markers"))
        scope, _, _, _ = _read(request["panel"])
        return _markers(request["panel"], scope[2], request["markers"])
    fields = ("mode", "panel", "authority")
    _fields(request, fields + ("evidence",) if "evidence" in request else fields)
    scope, events, _, errors = _read(request["panel"])
    if any(errors.values()):
        raise ValueError("coverage requires matching predictions and observations")
    return _coverage(request["panel"], scope[2], events, _label(request["authority"]),
                     request.get("evidence", []))
