"""Finite hypothesis elimination. All trust and transport stay with the caller."""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from itertools import combinations


def _label(s):
    if not isinstance(s, str) or not s.strip() or len(s) > 256:
        raise ValueError("expected a nonempty label of at most 256 characters")
    return s


def _value(v):
    if type(v) not in (str, int, bool) or (isinstance(v, str) and len(v) > 256):
        raise ValueError("answers must be short strings, integers or booleans")
    return type(v).__name__, v


def _fields(row, keys):
    if not isinstance(row, dict):
        raise ValueError("expected exactly " + ", ".join(keys) + " (got non-object)")
    got = set(row)
    want = set(keys)
    if got != want:
        parts = []
        missing = sorted(want - got)
        extra = sorted(got - want)
        if missing:
            parts.append("missing: " + ", ".join(missing))
        if extra:
            parts.append("unexpected: " + ", ".join(extra))
        raise ValueError("expected exactly " + ", ".join(keys) + " (" + "; ".join(parts) + ")")


def from_ac(text: str, *, family: str, revision: str, authority: str) -> dict:
    """Each declared input is a question. Each output names a competing policy."""
    from fractions import Fraction
    from prism import ac

    def scalar(x):
        if type(x) is Fraction:
            if x.denominator != 1:
                raise ValueError("Glue requires integral numeric values")
            return int(x)
        return _value(x)[1]

    if not isinstance(text, str) or len(text) > 64_000:
        raise ValueError("expected at most 64,000 characters of AC")
    domain, laws = ac.parse(text)
    _, rows = ac.combine(laws)
    questions = []
    for i, (x, y) in enumerate(rows, 1):
        inputs = {k: scalar(v) for k, v in x.items()}
        questions.append(dict(id=f"q{i}", prompt=domain + " " + json.dumps(inputs, sort_keys=True),
                              answers={k: scalar(v) for k, v in y.items()}))
    request = dict(family=family, revision=revision, authority=authority, questions=questions)
    plan(request)
    return request


def _search(names, table, order):
    """Identify behavior classes, ignoring syntactically different aliases."""
    classes = {}
    for name in names:
        signature = tuple(table[q][name] for q in order)
        classes.setdefault(signature, []).append(name)
    ids = tuple(range(len(classes)))
    rows = tuple(classes)
    questions = tuple(range(len(order)))

    def separates(subset):
        return len({tuple(row[i] for i in subset) for row in rows}) == len(rows)

    fixed = next(subset for k in range(len(order) + 1)
                 for subset in combinations(questions, k) if separates(subset))

    @lru_cache(None)
    def solve(active):
        if len(active) <= 1:
            return 0, None
        best = len(order) + 1, None
        for i in questions:
            parts = {}
            for j in active:
                parts.setdefault(rows[j][i], []).append(j)
            if len(parts) == 1:
                continue
            depth = 1 + max(solve(tuple(group))[0] for group in parts.values())
            if depth < best[0]:
                best = depth, order[i]
            if depth == 1:
                break
        return best

    depth, first = solve(ids)
    return list(classes.values()), [order[i] for i in fixed], depth, first


def plan(request: dict) -> dict:
    """Return an exact batch and the first optimal adaptive question.

    A scope digest detects stale evidence. It does not authenticate a sender.
    The caller validates origin. A peer may suggest the order of tied questions
    but its answers never prune candidates. No observation is made implicitly.
    """
    if not isinstance(request, dict):
        raise ValueError("expected a request object")
    request = {"evidence": [], "suggestions": [], **request}
    _fields(request, ("family", "revision", "authority", "questions", "evidence", "suggestions"))
    meta = {key: _label(request[key]) for key in ("family", "revision", "authority")}
    questions = request["questions"]
    if not isinstance(questions, list) or not 1 <= len(questions) <= 16:
        raise ValueError("supply 1 to 16 questions")
    table, prompts = {}, {}
    for item in questions:
        _fields(item, ("id", "prompt", "answers"))
        q = _label(item["id"])
        if q in table:
            raise ValueError("duplicate question ID")
        prompts[q] = _label(item["prompt"])
        answers = item["answers"]
        if not isinstance(answers, dict) or not 1 <= len(answers) <= 16:
            raise ValueError("supply 1 to 16 candidate policies")
        table[q] = {_label(h): _value(v) for h, v in answers.items()}
    candidates = sorted(next(iter(table.values())))
    if any(sorted(row) != candidates for row in table.values()):
        raise ValueError("each question must cover the same policies")
    canonical = dict(**meta, questions=sorted(questions, key=lambda x: x["id"]))
    scope = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    hints = request["suggestions"]
    if not isinstance(hints, list) or len(hints) > 16 or any(_label(q) not in table for q in hints):
        raise ValueError("suggestions must name available questions")
    order = list(dict.fromkeys([*hints, *sorted(table)]))
    records = request["evidence"]
    if not isinstance(records, list) or len(records) > 256:
        raise ValueError("supply at most 256 evidence records")
    observations = {}
    ignored = 0
    for record in records:
        _fields(record, ("scope", "source", "id", "answer"))
        key = _label(record["id"])
        value = _value(record["answer"])
        source = _label(record["source"])
        if _label(record["scope"]) != scope or source != meta["authority"]:
            ignored += 1
            continue
        if key not in table:
            raise ValueError("unknown question in current scope")
        if observations.setdefault(key, value) != value:
            raise ValueError(f"contradictory observations for {key}")
    survivors = [h for h in candidates if all(table[q][h] == a for q, a in observations.items())]
    if not survivors:
        raise ValueError("no compatible policy remains")
    classes, fixed, depth, q = _search(survivors, table, order)
    ask = None
    if q is not None:
        ask = dict(id=q, prompt=prompts[q], source=meta["authority"], scope=scope,
                   alternatives={h: table[q][h][1] for h in survivors})
    return dict(**meta, scope=scope, observed=sorted(observations), ignored=ignored,
                survivors=survivors, classes=classes, fixed=fixed,
                worst_case=depth, next=ask, status="ask" if ask else "agree_on_table")


def discover(text: str, *, family: str, revision: str, authority: str) -> dict:
    """Fit projections and binary AND/OR functions to partial Boolean AC.

    Read declared rows only. Complete the Boolean input cube using competing
    hypotheses. A question is actionable only where the survivors disagree.
    """
    from itertools import product
    from prism import ac

    if not isinstance(text, str) or len(text) > 64_000:
        raise ValueError("expected at most 64,000 characters of AC")
    domain, laws = ac.parse(text)
    _, rows = ac.combine(laws)
    fields = sorted(rows[0][0])
    outputs = list(rows[0][1])
    if not 1 <= len(fields) <= 4 or len(outputs) != 1:
        raise ValueError("expected 1 to 4 Boolean inputs and one Boolean output")
    label = outputs[0]
    history = {}
    for x, y in rows:
        if sorted(x) != fields or list(y) != outputs or any(
            type(v) is not bool for v in (*x.values(), y[label])
        ):
            raise ValueError("all rows must have the same Boolean inputs and one Boolean output")
        history[tuple(x[k] for k in fields)] = y[label]
    universe = {}
    for bits in product((False, True), repeat=len(fields)):
        inputs = dict(zip(fields, bits))
        answers = dict(inputs)
        for a, b in combinations(fields, 2):
            answers[f"{a} and {b}"] = inputs[a] and inputs[b]
            answers[f"{a} or {b}"] = inputs[a] or inputs[b]
        universe[bits] = answers
    names = [h for h in next(iter(universe.values())) if all(universe[x][h] == y for x, y in history.items())]
    if not names:
        raise ValueError("no projection or pairwise AND/OR fits this history")
    # Bind the scope to all observations, even redundant observations which
    # eliminate no further candidate. Domain and output labels are significant.
    questions = []
    for i, (bits, row) in enumerate(universe.items(), 1):
        inputs = json.dumps(dict(zip(fields, bits)), sort_keys=True)
        status = "declared" if bits in history else "proposed"
        prompt = f"{domain}.{label} ({status}) {inputs}"
        questions.append(dict(id=f"q{i}", prompt=prompt, answers={h: row[h] for h in names}))
    request = dict(family=family, revision=revision, authority=authority, questions=questions)
    plan(request)
    return request
