"""Experimental memory selection by replay and bounded, advisory family transfer."""
from __future__ import annotations

from collections import Counter
from itertools import product

from .memory import _machine, memory
from .planner import _fields, _label
from .seat import Seat

_METHODS = ("length", "set", "counts", "fifo", "lifo", "first", "last")


def _run(report, word):
    machine = report["machine"]
    i = machine["initial"]
    for token in word:
        edge = machine["states"][i]["edges"][report["alphabet"].index(token)]
        i = edge["to"]
    return edge["emit"]


def _data(req):
    full = memory(req)
    if full["status"] != "complete":
        raise ValueError("complete the scoped memory experiment first")
    if full["depth"] < 3:
        raise ValueError("expected at least three lengths")
    seen = {tuple(e["word"]): e["answer"] for e in req["evidence"]
            if e["scope"] == full["scope"] and e["source"] == full["authority"]}
    rows = {w: seen[w] for n in range(1, full["depth"] + 1)
            for w in product(full["alphabet"], repeat=n)}
    return full, rows


def _profile(rows, depth):
    """Count the minority outcome and its palindromes, independent of token names."""
    result = []
    for n in range(1, depth + 1):
        totals, pal = [0, 0], [0, 0]
        for w, y in rows.items():
            if len(w) == n:
                totals[y] += 1
                pal[y] += int(w == w[::-1])
        result.append(list(min(zip(totals, pal))))
    return result


def _feature(word, marker, method):
    count = word.count(marker)
    if count != 1:
        return "absent" if count == 0 else "repeated"
    i = word.index(marker)
    a, b = word[:i], word[i+1:]
    if not a or not b:
        return "empty"
    if method == "length":
        match = len(a) == len(b)
    elif method == "set":
        match = set(a) == set(b)
    elif method == "counts":
        match = Counter(a) == Counter(b)
    elif method == "first":
        match = a[0] == b[0]
    elif method == "last":
        match = a[-1] == b[-1]
    elif method == "fifo":
        match = a == b
    elif method == "lifo":
        match = a == b[::-1]
    else:
        raise ValueError("unknown memory strategy")
    return "same" if match else "different"


def _fit(rows, alphabet, methods):
    for method in methods:
        for marker in alphabet:
            decision = {}
            for w, y in rows.items():
                key = _feature(w, marker, method)
                if decision.setdefault(key, y) != y:
                    break
            else:
                yield dict(method=method, marker=marker, decision=decision)


def experience(request: dict) -> dict:
    """Advertise a family's signature and strategies, omitting raw records and bindings."""
    full, rows = _data(request)
    alphabet = full["alphabet"]
    matches = {r["method"] for r in _fit(rows, alphabet, _METHODS)}
    return dict(family=full["family"], width=len(alphabet),
                profile=_profile(rows, full["depth"]),
                methods=[m for m in _METHODS if m in matches])


def _catalog(families, target):
    if not isinstance(families, list) or len(families) > 8:
        raise ValueError("expected at most eight family profiles")
    entries = {}
    for entry in families:
        _fields(entry, ("family", "width", "profile", "methods"))
        name, width = _label(entry["family"]), entry["width"]
        if name in entries or name in (target["family"], target["authority"]):
            raise ValueError("use distinct peer names outside the target and authority")
        if type(width) is not int or not 1 <= width <= 8:
            raise ValueError("invalid alphabet width")
        profile, methods = entry["profile"], entry["methods"]
        if not isinstance(profile, list) or not 3 <= len(profile) <= 12:
            raise ValueError("invalid family profile")
        for n, row in enumerate(profile, 1):
            if (not isinstance(row, list) or len(row) != 2 or any(type(i) is not int for i in row)
                    or not 0 <= row[1] <= row[0] <= width**n // 2):
                raise ValueError("invalid family statistics")
        if (not isinstance(methods, list) or len(methods) > len(_METHODS)
                or any(m not in _METHODS for m in methods) or len(set(methods)) != len(methods)):
            raise ValueError("invalid family methods")
        entries[name] = entry
    return entries


def _consult(full, profile, entries, budget, advisers):
    eligible = {n: e for n, e in entries.items() if e["width"] == len(full["alphabet"])
                and len(e["profile"]) >= len(profile)}
    if not eligible or budget < 2:
        return [], [], 0

    def distance(name):
        return sum(abs(a-b) for x, y in zip(profile, eligible[name]["profile"])
                   for a, b in zip(x, y))

    closest = min(map(distance, eligible))
    route = sorted(n for n in eligible if distance(n) == closest)[:budget-1]
    # An adapter can suggest a method name but can never supply an executable rule.
    prompt = "Which segment measurements fit your own history? Reply with comma-separated method names."
    query = dict(family=full["family"], revision=full["scope"], authority=full["authority"],
                 questions=[dict(id="strategy", prompt=prompt, answers={m: m for m in _METHODS})])
    peers = {n: (lambda packet, e=e: ",".join(e["methods"])) for n, e in eligible.items()}
    if advisers is not None:
        for name in peers:
            if name in advisers:
                peers[name] = advisers[name]
    seat = Seat("plan", query, router=lambda packet, names: route, peers=peers, budget=budget)
    advice = seat.consult(query)
    methods = set()
    for answer in advice.get("suggestions", {}).values():
        if type(answer) is str:
            names = answer.split(",")
            if all(name in _METHODS for name in names):
                methods.update(names)
    return [m for m in _METHODS if m in methods], route, advice["calls"]


def _predict(rule, word):
    return rule["decision"].get(_feature(word, rule["marker"], rule["method"]))


def _check_word(word, alphabet):
    if (not isinstance(word, list) or not 1 <= len(word) <= 256
            or any(_label(t) not in alphabet for t in word)):
        raise ValueError("expected 1 to 256 tokens from the target alphabet")


def forecast(report: dict, word: list[str]) -> dict:
    """Apply a trusted local adapt result. Only in-range answers are observed."""
    _check_word(word, report["alphabet"])
    if len(word) <= report["depth"]:
        return dict(basis="observed", answer=_run(report, word))
    if report["status"] == "retained":
        return dict(basis="hypothesis", answer=_run(report, word))
    votes = {_predict(r, word) for r in report["rules"]}
    if len(votes) == 1 and None not in votes:
        return dict(basis="hypothesis", answer=votes.pop())
    return dict(basis="unknown", answer=None)


def adapt(request: dict, *, advisers=None) -> dict:
    """Challenge a shorter fit. Route only after a failure and replay every proposed rule."""
    if not isinstance(request, dict):
        raise ValueError("expected an adaptation request")
    req = {"families": [], "budget": 4, "cases": [], **request}
    _fields(req, ("target", "families", "budget", "cases"))
    budget, cases = req["budget"], req["cases"]
    if type(budget) is not int or not 0 <= budget <= 9:
        raise ValueError("expected a budget from 0 to 9")
    if not isinstance(cases, list) or len(cases) > 256:
        raise ValueError("expected at most 256 cases")
    full, rows = _data(req["target"])
    entries = _catalog(req["families"], full)
    # Use only observations that the full scoped experiment admitted.
    cutoff = full["depth"] - 2
    alphabet = full["alphabet"]
    early = {w: y for w, y in rows.items() if len(w) <= cutoff}
    late = {w: y for w, y in rows.items() if len(w) > cutoff}
    prior = dict(machine=_machine(early, alphabet), alphabet=alphabet)
    failures = [w for w, y in late.items() if _run(prior, w) != y]
    result = dict(scope=full["scope"], alphabet=alphabet, depth=full["depth"],
                  machine=full["machine"], minimum_states=full["minimum_states"],
                  requires_memory=full["requires_memory"], witness=full["witness"],
                  cutoff=cutoff, checked=len(late), failures=len(failures),
                  counterexample=list(failures[0]) if failures else None,
                  status="retained", consulted=[], calls=0, tested=[], rules=[])
    for word in cases:
        _check_word(word, alphabet)
    if failures:
        proposed, route, calls = _consult(full, _profile(early, cutoff), entries, budget, advisers)
        result.update(status="unresolved", consulted=route, calls=calls)
        # Try advice first. If none survives, try the remaining local vocabulary.
        for methods in (proposed, [m for m in _METHODS if m not in proposed]):
            result["tested"].extend(methods)
            for rule in _fit(early, alphabet, methods):
                if all(_predict(rule, w) == y for w, y in late.items()):
                    result["rules"].append(rule)
            if result["rules"]:
                result["status"] = "replaced"
                break
    result["predictions"] = [forecast(result, word) for word in cases]
    return result
