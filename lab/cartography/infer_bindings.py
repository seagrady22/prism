"""Compare an inferred example schema with a catalog of callable signatures.

Ranking uses only slot types, token overlap and optional observations. A top
score is a hypothesis. Neither a tie nor an unobserved constant is resolved
by the order of declarations.
"""
from collections import Counter, defaultdict
from itertools import islice
import re

from .criteria import kind


def words(label):
    return frozenset(re.findall(r"[a-z]+|\d+", re.sub(r"([a-z])([A-Z])", r"\1 \2", label).lower()))


def compatible(kinds, annotation):
    allowed = set(annotation.split("|"))
    return "*" in allowed or set(kinds) <= allowed


def assignments(columns, slots):
    """Yield injective assignments of typed columns covering required slots."""
    needed = {i for i, (_, _, required) in enumerate(slots) if required}
    if not len(needed) <= len(columns) <= len(slots):
        return
    choices = [[i for i, (_, hint, _) in enumerate(slots) if compatible(t, hint)]
               for t in columns]
    order = sorted(range(len(columns)), key=lambda j: len(choices[j]))
    selected = [None] * len(columns)

    def visit(index, used):
        if len(needed - used) > len(columns) - index:
            return
        if index == len(columns):
            yield tuple(selected)
            return
        j = order[index]
        for i in choices[j]:
            if i not in used:
                selected[j] = i
                yield from visit(index + 1, used | {i})

    yield from visit(0, set())


def _unique(scores):
    top = max(scores.values(), default=0)
    winners = [k for k, score in scores.items() if score == top]
    return winners[0] if top > 0 and len(winners) == 1 else None


def retrieve(interfaces, versions, title, fields):
    """Rank candidate declarations by names, with no supplied entry or path."""
    vocabulary = words(title)
    tokens = set().union(*map(words, fields))
    scores = {}
    for i, api in enumerate(interfaces):
        if len(api["slots"]) not in (len(fields), len(fields) + 1):
            continue
        names = {slot[0] for slot in api["slots"]}
        scores[i] = (4 * len(names & set(fields)) + len(words(api["name"]) & vocabulary)
                     + len(tokens.intersection(set().union(*map(words, names)))))
    return [_unique({k: scores[k] for k in active if k in scores}) for _, active in versions]


def _copy_hints(observations):
    # An output tag can name the source of a value, but equality at a single
    # point is not evidence of copying.
    groups = defaultdict(list)
    for x, _, y in observations:
        if len(y) == 2 and kind(y[0]) == "number" and isinstance(y[1], str):
            groups[y[1]].append((x, y[0]))
    hints = defaultdict(set)
    for label, rows in groups.items():
        if len({v for _, v in rows}) < 2:
            continue
        for k in rows[0][0]:
            if all(kind(x[k]) == "number" and x[k] == v for x, v in rows):
                hints[k].update(words(label))
    return hints


def infer(schema, slots, observations=()):
    """Compare typed mappings with one extra Boolean, left unresolved.

    The extra Boolean is an explicit search prior. Its value and the wire
    representation of data in unannotated slots require separate evidence.
    """
    names = sorted(schema)
    if len(slots) != len(names) + 1:
        return None
    hints = _copy_hints(observations)
    slot_words = [words(n) for n, _, _ in slots]
    base = [[4 * int(k == n) + len(words(k) & w)
             for (n, _, _), w in zip(slots, slot_words)] for k in names]
    bonus = [[len(hints[k] & w) for w in slot_words] for k in names]
    candidates = []
    for indices in assignments([schema[k] for k in names] + [["bool"]], slots):
        if slots[indices[-1]][1] != "bool":
            continue
        lexical = sum(base[j][i] for j, i in enumerate(indices[:-1]))
        evidence = sum(bonus[j][i] for j, i in enumerate(indices[:-1]))
        candidates.append((indices, lexical, lexical + evidence))
    if not candidates:
        return None
    results = {}
    for key, level in (("shape", 0), ("names", 1), ("with_outputs", 2)):
        best = max(c[level] for c in candidates) if level else None
        tied = [c[0] for c in candidates if not level or c[level] == best]
        consensus = {}
        for j, k in enumerate(names):
            choices = {slots[seq[j]][0] for seq in tied}
            if len(choices) == 1:
                consensus[k] = choices.pop()
        results[key] = {"ties": len(tied), "consensus": consensus,
                        "extra": sorted({slots[t[-1]][0] for t in tied})}
        if level == 2:
            results[key]["options"] = [
                {"fields": dict(zip(names, [slots[i][0] for i in seq[:-1]])),
                 "constant": slots[seq[-1]][0],
                 "encoding_choices": [k for k, i in zip(names, seq[:-1])
                                      if schema[k] == ["number"] and slots[i][1] == "*"]}
                for seq in tied
            ]
    return results


def match_tests(apis, active, queries):
    """A limited static control using literal kinds and optional test titles.

    Test inputs are unordered. Use a declaration only if one best name wins.
    Report the permutation only when there is exactly one compatible one.
    """
    buckets = defaultdict(list)
    tokens = {}
    freq = Counter()
    for i in active:
        spec = apis[i]
        tokens[i] = words(spec["name"])
        freq.update(tokens[i])
        for n in range(sum(s[2] for s in spec["slots"]), min(6, len(spec["slots"])) + 1):
            buckets[n].append(i)
    weight = {k: 1_000_000 // f for k, f in freq.items()}
    cache = {}
    answers = {}
    for key, title, redacted, kinds, result in queries:
        shape = (tuple(sorted(kinds)), result)
        if shape not in cache:
            options = []
            index = defaultdict(list)
            for i in buckets[len(kinds)]:
                api = apis[i]
                if not compatible([result], api["return"]):
                    continue
                if next(assignments([[k] for k in shape[0]], api["slots"]), None) is None:
                    continue
                options.append(i)
                for word in tokens[i]:
                    index[word].append(i)
            cache[shape] = options, index
        options, index = cache[shape]
        guess = {"shape": options[0] if len(options) == 1 else None}
        for arm, description in (("redacted", redacted), ("title", title)):
            scores = Counter()
            for token in words(description):
                for i in index.get(token, ()):
                    scores[i] += weight[token]
            guess[arm] = _unique(scores) if scores else guess["shape"]
        record = {"candidates": len(options)}
        for arm, i in guess.items():
            binding = None
            if i is not None:
                slots = apis[i]["slots"]
                matches = list(islice(assignments([[t] for t in kinds], slots), 2))
                if len(matches) == 1:
                    binding = [slots[j][0] for j in matches[0]]
            record[arm] = [i, binding]
        answers[key] = record
    return answers
