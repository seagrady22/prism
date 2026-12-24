"""Infer the minimum memory of a deterministic, bounded stream experiment."""
from __future__ import annotations

from bisect import bisect_left
from hashlib import sha256
from itertools import product
import json

from .planner import _fields, _label


def _machine(table, alphabet):
    """Complete shortlex coverage makes each partial row a prefix of a longer row.

    A row contains outputs for all nonempty continuations of a given history.
    Two incomparable rows disagree on some common continuation. Every maximal
    row thus needs its own state. Assign each shorter row to an extending
    maximal row. Following one symbol preserves extension of the remaining
    row, so these states suffice as well.
    """
    rows = {}
    for word, answer in table.items():
        for cut in range(len(word)):
            rows.setdefault(word[:cut], bytearray()).append(answer)
    representatives = {}
    for prefix, row in rows.items():
        representatives.setdefault(bytes(row), prefix)
    ordered = sorted(representatives)
    maximal = [row for i, row in enumerate(ordered)
               if i + 1 == len(ordered) or not ordered[i + 1].startswith(row)]

    def state(prefix):
        row = bytes(rows.get(prefix, b""))
        index = bisect_left(maximal, row)
        if index == len(maximal) or not maximal[index].startswith(row):
            raise AssertionError("missing residual extension")
        return index

    states = []
    for row in maximal:
        prefix = representatives[row]
        edges = []
        for token in alphabet:
            child = prefix + (token,)
            edges.append(dict(emit=table[child], to=state(child)))
        states.append(dict(history=list(prefix), edges=edges))
    return dict(initial=state(()), states=states)


def memory(request: dict) -> dict:
    """Return a finite witness and, only for a full table, a minimum Mealy machine.

    Starting from reset, emit an answer after each token. Observations specify
    the final answer for a word. There is no free input index or external clock.
    """
    if not isinstance(request, dict):
        raise ValueError("expected a memory request")
    req = {"evidence": [], **request}
    _fields(req, ("family", "revision", "authority", "alphabet", "depth", "evidence"))
    meta = {k: _label(req[k]) for k in ("family", "revision", "authority")}
    alphabet, depth = req["alphabet"], req["depth"]
    if not isinstance(alphabet, list) or not 1 <= len(alphabet) <= 8:
        raise ValueError("expected 1 to 8 token labels")
    if len({_label(t) for t in alphabet}) != len(alphabet):
        raise ValueError("duplicate token")
    if type(depth) is not int or not 1 <= depth <= 12:
        raise ValueError("expected depth 1 to 12")
    total = sum(len(alphabet) ** n for n in range(1, depth + 1))
    if total > 4096:
        raise ValueError("more than 4096 words in experiment")
    spec = dict(meta, alphabet=alphabet, depth=depth, experiment="glue-memory-v1")
    scope = sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    evidence = req["evidence"]
    if not isinstance(evidence, list) or len(evidence) > 8192:
        raise ValueError("expected at most 8192 observations")
    ignored = 0
    observed = {}
    for row in evidence:
        if not isinstance(row, dict):
            raise ValueError("expected observation object with word, answer (optional scope, source)")
        norm = {"scope": scope, "source": meta["authority"], **row}
        _fields(norm, ("scope", "source", "word", "answer"))
        tokens, answer = norm["word"], norm["answer"]
        if (not isinstance(tokens, list) or not 1 <= len(tokens) <= depth
                or any(_label(t) not in alphabet for t in tokens)):
            raise ValueError("expected a nonempty word within this experiment")
        if type(answer) is not bool:
            raise ValueError("expected a boolean answer")
        if (_label(norm["scope"]), _label(norm["source"])) != (scope, meta["authority"]):
            ignored += 1
            continue
        if observed.setdefault(tuple(tokens), answer) != answer:
            raise ValueError("contradictory observations for the same word")

    # Normalize the enumeration independently of evidence arrival order.
    table, first = {}, {}
    question = witness = None
    for n in range(1, depth + 1):
        for word in product(alphabet, repeat=n):
            if word not in observed:
                if question is None:
                    question = dict(scope=scope, source=meta["authority"], word=list(word))
                continue
            table[word] = observed[word]
            other = first.setdefault(word[-1], word)
            if witness is None and table[word] != table[other]:
                witness = dict(histories=[list(other[:-1]), list(word[:-1])], token=word[-1],
                               answers=[table[other], table[word]])
    result = dict(spec, scope=scope, observed=len(table), ignored=ignored, total=total,
                  witness=witness, minimum_states=None, minimum_bits=None, machine=None,
                  requires_memory=True if witness else None, next=question, status="collecting")
    if question is None:
        machine = _machine(table, alphabet)
        size = len(machine["states"])
        result.update(status="complete", requires_memory=size > 1, machine=machine,
                      minimum_states=size, minimum_bits=(size - 1).bit_length())
    return result
