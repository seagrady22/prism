"""Experimental local refinement of count measurements on finite token streams."""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from hashlib import sha256
from itertools import product
import json
import operator

from .planner import _fields, _label, plan


_ATOMS = ("state", "one", "seen", "total", "kinds")
_OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul}
_WORDS = tuple(w for n in range(1, 5) for w in product(range(2), repeat=n))


def _programs():
    # Try a projection before trying a binary expression. Suppress commuted aliases.
    for joint in (False, True):
        for atom in _ATOMS:
            yield joint, atom, "", atom
    for joint in (False, True):
        for op in _OPS:
            for i, a in enumerate(_ATOMS):
                for b in (_ATOMS if op == "-" else _ATOMS[i:]):
                    yield joint, a, op, b


def _describe(code):
    joint, a, op, b = code
    return dict(count="token,state" if joint else "state",
                update=f"{a} {op} {b}" if op else a)


def _project(code, word):
    joint, a, op, b = code
    total = Counter(word)
    seen = Counter()
    counts = Counter()
    state = 0
    for token in word:
        counts[(token, state) if joint else state] += 1
        values = dict(state=state, one=1, seen=seen[token],
                      total=total[token], kinds=len(total))
        state = _OPS[op](values[a], values[b]) if op else values[a]
        seen[token] += 1
    return frozenset(counts.items())


def _changed(code, pair):
    return _project(code, pair[0]) != _project(code, pair[1])


@lru_cache(maxsize=120)
def _signature(code):
    # Only the public two-symbol domain is cached. Never retain caller data.
    projections = [_project(code, word) for word in _WORDS]
    return bytes(a != b for a, b in product(projections, repeat=2))


def _pair(row):
    def word(xs):
        if not isinstance(xs, list) or not 1 <= len(xs) <= 32:
            raise ValueError("expected 1 to 32 token labels per stream")
        return tuple(_label(x) for x in xs)

    return word(row["left"]), word(row["right"])


def _coarse(pair):
    return tuple(frozenset(Counter(w).items()) for w in pair)


def _collision(pairs):
    first = {}
    for pair, answer in pairs.items():
        initial = first.setdefault(_coarse(pair), pair)
        if pairs[initial] != answer:
            return initial, pair
    return None


def _challenge():
    # Look for a smallest pair of passes indistinguishable to item counts.
    seen = {}
    for left, right in product(_WORDS, repeat=2):
        key = _coarse((left, right))
        if key[0] != key[1]:
            continue
        if key in seen:
            return seen[key], (left, right)
        seen[key] = left, right
    raise AssertionError("probe domain contains no contrast")


def _separators(groups):
    """Keep columns only while they split at least one current class."""
    rows = []
    labels = [()] * len(groups)
    for i in range(len(_WORDS) ** 2):
        votes = [bool(signature[i]) for signature in groups]
        refined = [old + (vote,) for old, vote in zip(labels, votes)]
        if len(set(refined)) > len(set(labels)):
            rows.append(dict(id=str(i), prompt=f"Compare probe {i}",
                             answers={str(j): value for j, value in enumerate(votes)}))
            labels = refined
        if len(set(labels)) == len(groups):
            break
    return rows


def refine(request: dict) -> dict:
    """Find a count collision, fit finite measurements and suggest a new observation.

    A changed flag describes an independently observed correction. Scope binds
    an experiment, not a person's identity. Authentication belongs to the caller.
    """
    if not isinstance(request, dict):
        raise ValueError("expected a refinement request")
    req = {"evidence": [], "alphabet": ["A", "B"], "case": None, **request}
    _fields(req, ("family", "revision", "authority", "alphabet", "evidence", "case"))
    meta = {k: _label(req[k]) for k in ("family", "revision", "authority")}
    alphabet = req["alphabet"]
    if (not isinstance(alphabet, list) or len(alphabet) != 2
            or _label(alphabet[0]) == _label(alphabet[1])):
        raise ValueError("alphabet requires two distinct labels")
    namespace = dict(meta, alphabet=alphabet, experiment="glue-refine-v1")
    scope = sha256(json.dumps(namespace, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def question(pair):
        x, y = ([alphabet[i] for i in w] for w in pair)
        return dict(scope=scope, source=meta["authority"], left=x, right=y)

    records = req["evidence"]
    if not isinstance(records, list) or len(records) > 128:
        raise ValueError("supply at most 128 observations")
    ignored = 0
    pairs = {}
    for row in records:
        _fields(row, ("source", "scope", "left", "right", "changed"))
        pair = _pair(row)
        value = row["changed"]
        if type(value) is not bool:
            raise ValueError("changed must be a boolean")
        if (_label(row["scope"]), _label(row["source"])) != (scope, meta["authority"]):
            ignored += 1
            continue
        if pairs.setdefault(pair, value) != value:
            raise ValueError("contradictory observations for identical streams")

    result = dict(meta, scope=scope, observed=len(pairs), ignored=ignored, witness=None,
                  next=None, classes=[], tested=0, status="no_witness")
    case = None
    if req["case"] is not None:
        _fields(req["case"], ("left", "right"))
        case = _pair(req["case"])
        result["prediction"] = (dict(basis="observed", changed=pairs[case])
                                if case in pairs else dict(basis="unknown", changed=None))

    collision = _collision(pairs)
    if collision is None:
        for probe in _challenge():
            q = question(probe)
            if _pair(q) not in pairs:
                if len(pairs) == 128:
                    result["status"] = "evidence_limit"
                else:
                    result.update(status="challenge", next=q)
                break
        return result

    result["witness"] = [dict(left=list(x), right=list(y), changed=pairs[x, y])
                         for x, y in collision]
    groups = {}
    votes = set()
    for code in _programs():
        result["tested"] += 1
        if all(_changed(code, key) == value for key, value in pairs.items()):
            groups.setdefault(_signature(code), []).append(_describe(code))
            if case is not None:
                votes.add(_changed(code, case))
    result["classes"] = list(groups.values())
    if case is not None and case not in pairs and len(votes) == 1:
        result["prediction"] = dict(basis="hypothesis", changed=votes.pop())

    if not groups:
        result["status"] = "unsupported"
    elif len(groups) == 1:
        result["status"] = "agree_on_probes"
    elif len(pairs) == 128:
        result["status"] = "evidence_limit"
    elif len(groups) > 16:
        result["status"] = "planner_limit"
    else:
        selected = plan(dict(meta, questions=_separators(groups)))
        i, j = divmod(int(selected["next"]["id"]), len(_WORDS))
        result.update(status="ask", next=question((_WORDS[i], _WORDS[j])))
    return result
