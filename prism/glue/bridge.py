"""Exact finite decision planning with source-specific observations."""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
from itertools import combinations
import json

from .planner import _fields, _label, _value


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _solve(names, goals, table, order):
    # Full signatures bound what even an exhaustive interrogation could learn.
    groups = {}
    for h in names:
        signature = tuple(table[q][h] for q in order)
        groups.setdefault(signature, []).append(h)
    rows = tuple(groups)
    labels, conflicts = [], []
    for members in groups.values():
        a = members[0]
        b = next((h for h in members if goals[h] != goals[a]), None)
        labels.append(goals[a] if b is None else None)
        if b is not None:
            conflicts.append([a, b])

    # A fixed batch must separate every pair with distinct attainable labels.
    differences = set()
    for i, j in combinations(range(len(rows)), 2):
        if labels[i] != labels[j]:
            differences.add(sum(1 << k for k in range(len(order)) if rows[i][k] != rows[j][k]))
    fixed = []
    if differences:
        for size in range(1, len(order)+1):
            for subset in combinations(range(len(order)), size):
                mask = sum(1 << k for k in subset)
                if all(mask & d for d in differences):
                    fixed = [order[k] for k in subset]
                    break
            if fixed:
                break

    @lru_cache(None)
    def solve(active):
        if all(labels[i] == labels[active[0]] for i in active):
            return 0, None
        best = len(order)+1, None
        for k, q in enumerate(order):
            parts = {}
            for i in active:
                parts.setdefault(rows[i][k], []).append(i)
            if len(parts) == 1:
                continue
            depth = 1 + max(solve(tuple(part))[0] for part in parts.values())
            if depth < best[0]:
                best = depth, q
            if depth == 1:
                break
        return best

    depth, first = solve(tuple(range(len(rows))))
    return fixed, depth, first, conflicts


def bridge(request: dict) -> dict:
    """Minimize questions for the requested outcome or an unavoidable unknown.

    The caller supplies locally compatible candidates and validates every source.
    Scope checks detect mismatched observations. They cannot establish origin.
    """
    if not isinstance(request, dict):
        raise ValueError("expected a bridge request")
    req = {"evidence": [], **request}
    _fields(req, ("family", "revision", "authority", "goals", "questions", "evidence"))
    meta = {k: _label(req[k]) for k in ("family", "revision", "authority")}
    goals = req["goals"]
    if not isinstance(goals, dict) or not 1 <= len(goals) <= 16:
        raise ValueError("expected 1 to 16 locally compatible candidates")
    goals = {_label(h): _value(v) for h, v in goals.items()}
    questions = req["questions"]
    if not isinstance(questions, list) or len(questions) > 16:
        raise ValueError("expected at most 16 questions")
    items, table = {}, {}
    for item in questions:
        _fields(item, ("id", "prompt", "source", "answers"))
        key = _label(item["id"])
        _label(item["prompt"])
        if key in items or _label(item["source"]) in (meta["family"], meta["authority"]):
            raise ValueError("use distinct question IDs and external sources")
        answers = item["answers"]
        if not isinstance(answers, dict) or answers.keys() != goals.keys():
            raise ValueError("each question must cover exactly the goal candidates")
        table[key] = {h: _value(v) for h, v in answers.items()}
        items[key] = item
    scope = _digest(dict(**meta, experiment="glue-bridge-v1", goals=req["goals"], questions=items))
    records = req["evidence"]
    if not isinstance(records, list) or len(records) > 256:
        raise ValueError("expected at most 256 observations")
    seen, ignored = {}, 0
    for row in records:
        _fields(row, ("id", "scope", "source", "answer"))
        q, source, value = _label(row["id"]), _label(row["source"]), _value(row["answer"])
        if _label(row["scope"]) != scope:
            ignored += 1
            continue
        if q not in items:
            raise ValueError("unknown question in current scope")
        if items[q]["source"] != source:
            ignored += 1
            continue
        if seen.setdefault(q, value) != value:
            raise ValueError("contradictory observations")
    names = sorted(h for h in goals if all(table[q][h] == v for q, v in seen.items()))
    if not names:
        raise ValueError("no compatible candidate remains")
    order = sorted(items, key=lambda q: (len(items[q]["prompt"]), q))
    fixed, depth, first, conflicts = _solve(names, goals, table, order)
    ask = None
    if first is not None:
        ask = dict(id=first, scope=scope, source=items[first]["source"], prompt=items[first]["prompt"])
    status = "ask" if ask else ("unknown" if conflicts else "resolved")
    return dict(**meta, scope=scope, status=status, observed=sorted(seen), ignored=ignored,
                survivors=names, conflicts=conflicts, fixed=fixed, worst_case=depth, next=ask,
                outcome=goals[names[0]][1] if status == "resolved" else None)
