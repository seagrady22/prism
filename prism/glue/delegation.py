"""Bounded two-field measurement discovery. No transport or executable replies."""
from __future__ import annotations

from itertools import permutations

from .bridge import _digest
from .planner import _fields, _label


_GRID = tuple(range(8))


def _integer(x):
    return type(x) is int and -(1 << 63) <= x < (1 << 63)


def _fit(samples):
    """Return a separating cut or None. A one-class subsample is compatible."""
    low, high = [None, None], [None, None]
    for x, y in samples:
        if low[y] is None or x < low[y]:
            low[y] = x
        if high[y] is None or x > high[y]:
            high[y] = x
        if None not in low and high[0] >= low[1] and high[1] >= low[0]:
            return None
    if None in low:
        return {}
    if high[1] < low[0]:
        return dict(operator="<", threshold=low[0])
    return dict(operator=">=", threshold=low[1])


def _validate(request, peers):
    if not isinstance(request, dict):
        raise ValueError("expected a delegation request")
    req = {"budget": 248, **request}
    _fields(req, ("family", "authority", "revision", "fields", "rows", "labels", "budget"))
    for k in ("family", "authority", "revision"):
        _label(req[k])
    fields, rows, labels = req["fields"], req["rows"], req["labels"]
    if not isinstance(fields, list) or not 1 <= len(fields) <= 6 or len(
            {_label(f) for f in fields}) != len(fields):
        raise ValueError("expected 1 to 6 distinct fields")
    if (not isinstance(rows, list) or not 1 <= len(rows) <= 8192
            or any(not isinstance(r, list) or len(r) != len(fields)
                   or not all(map(_integer, r)) for r in rows)):
        raise ValueError("expected 1 to 8192 rectangular signed 64-bit integer rows")
    if (not isinstance(labels, list) or len(labels) != len(rows)
            or any(type(y) is not bool for y in labels)):
        raise ValueError("expected a Boolean label for each row")
    if type(req["budget"]) is not int or not 0 <= req["budget"] <= 248:
        raise ValueError("expected a call budget from 0 to 248")
    if not isinstance(peers, dict) or len(peers) > 8:
        raise ValueError("expected at most eight peer adapters")
    for name, callback in peers.items():
        if _label(name) in (req["authority"], req["family"]) or not callable(callback):
            raise ValueError("use named external measurement callbacks")
    return req


def delegate(request: dict, *, peers=None, strategy="probe") -> dict:
    """Fit a local cutoff, then delegate only candidate measurements by reference.

    A peer represents a deterministic integer function of two fields. All peers
    must already have authorized access to the same immutable row revision.
    Adapters receive a profile or measurement packet. They return a matching
    ticket and a list of integer values. The caller authenticates and limits
    each adapter. Results are hypotheses, never new evidence.
    """
    if strategy not in ("probe", "serial", "all"):
        raise ValueError("expected probe, serial or all")
    peers = {} if peers is None else peers
    req = _validate(request, peers)
    fields, rows, labels = req["fields"], req["rows"], req["labels"]
    report = dict(status="unknown", rule=None, local_rejected=[], calls=0,
                  profiles=0, measurements=0, eliminated=0, failed=0, remaining=req["budget"])
    if len(set(labels)) < 2:
        report["status"] = "insufficient"
        return report
    for i, field in enumerate(fields):
        cut = _fit((row[i], y) for row, y in zip(rows, labels))
        if cut is not None:
            report.update(status="local", rule=dict(source=req["family"], fields=[field], **cut))
            return report
        report["local_rejected"].append(field)
    if not peers or len(fields) < 2:
        return report
    if not req["budget"]:
        report["status"] = "budget"
        return report

    def call(name, kind, size, **data):
        packet = dict(kind=kind, **data)
        ticket = _digest([req["family"], req["authority"], name, packet])
        report["calls"] += 1
        report["remaining"] -= 1
        report["profiles" if kind == "profile" else "measurements"] += 1
        try:
            reply = peers[name](dict(packet, ticket=ticket))
            _fields(reply, ("ticket", "values"))
            values = reply["values"]
            if (reply["ticket"] == ticket and isinstance(values, list)
                    and len(values) == size and all(map(_integer, values))):
                return values
        except Exception:
            pass
        report["failed"] += 1
        return None

    pairs = list(permutations(range(len(fields)), 2))
    for name in sorted(peers):
        profile = None
        # Reserve at least one call for a measurement.
        if strategy == "probe" and report["remaining"] >= 2:
            profile = call(name, "profile", len(_GRID)**2, axis=list(_GRID))
        for i, j in pairs:
            if profile is not None:
                sample = ((profile[row[i]*len(_GRID)+row[j]], y)
                          for row, y in zip(rows, labels)
                          if row[i] in _GRID and row[j] in _GRID)
                if _fit(sample) is None:
                    report["eliminated"] += 1
                    continue
            if not report["remaining"]:
                if report["rule"] is None:
                    report["status"] = "budget"
                return report
            selected = [fields[i], fields[j]]
            values = call(name, "measure", len(rows), fields=selected.copy(),
                          revision=req["revision"], count=len(rows))
            if values is None:
                continue
            cut = _fit(zip(values, labels))
            if cut is not None and report["rule"] is None:
                report.update(status="delegated", rule=dict(source=name, fields=selected, **cut))
                if strategy != "all":
                    return report
    return report
