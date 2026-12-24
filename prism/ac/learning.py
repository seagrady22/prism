"""Counterexample-guided selection between two frozen rules per observation.

Only a previously demonstrated answer can be recovered. Examples are proposed
requirements, with no authority to rewrite their source or the observations.
"""
from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
import hashlib
import json
import math
import re
from prism.skeleton_types import split_source_lines

from . import behavior
from .compiler import _record, compile_release, evaluate, fields, score
from .continuation import continue_from
from .syntax import _identity, combine, parse, MAX_CASES


def _value(v):
    if type(v) is float and math.isfinite(v):
        v = Fraction(str(v))
    elif type(v) in (int, Fraction):
        v = Fraction(v)
    elif type(v) in (str, bool) or v is None:
        return v
    else:
        raise ValueError("evidence values must be finite AC scalars")
    if max(v.numerator.bit_length(), v.denominator.bit_length()) > 512:
        raise ValueError("evidence number exceeds 512-bit AC scalar limit")
    return v


def _row(values):
    if not isinstance(values, Mapping):
        raise ValueError("expected an object with named fields")
    if any(not re.fullmatch(r"[a-z][a-z0-9_]*", k) or k in {"true", "false", "null"}
           for k in values):
        raise ValueError("invalid AC field name")
    return {k: _value(v) for k, v in values.items()}


def _literal(v):
    return str(v) if type(v) is Fraction else json.dumps(v, ensure_ascii=True)


def _same(y, k, expected):
    return k in y and type(y[k]) is type(expected) and y[k] == expected


def _hit(actual, expected):
    return all(_same(actual, k, v) for k, v in expected.items())


def _proposal(x, y):
    lines = [f"    given {k} = {_literal(x[k])}" for k in sorted(x)]
    lines.extend(f"    expect {k} = {_literal(y[k])}" for k in sorted(y))
    identity = hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]
    return "\n".join(["", "# Proposed from recorded behavior. Review before adoption.",
                      "law recovered_" + identity, *lines]) + "\n"


def _choose(old, new, laws):
    """Induce a selector only at outputs with conflicting old/new behavior."""
    defaults, cases = combine(laws)
    training = {k: [] for k in new["outputs"]}
    for x, expected in cases:
        prior, current = evaluate(old, x), evaluate(new, x)
        for k, value in expected.items():
            a, b = _same(prior, k, value), _same(current, k, value)
            if not a and not b:
                raise ValueError(f"neither rule can satisfy {k} for {x}")
            if a != b:
                training[k].append((_record(x), "previous" if a else "revised"))
    outputs = dict(new["outputs"])
    for k, examples in training.items():
        choices = {val for _, val in examples}
        if "previous" not in choices:
            continue
        if len(choices) == 1:
            outputs[k] = old["outputs"][k]
        else:
            outputs[k] = dict(form="select", selector=behavior.synthesize(examples),
                              previous=old["outputs"][k], revised=new["outputs"][k])
    bindings = {k: fields(rule) for k, rule in outputs.items()}
    model = dict(defaults=defaults, outputs=outputs, bindings=bindings,
                 inputs=sorted(set().union(*bindings.values())))
    if score(model, cases)[0] != len(cases):
        raise ValueError("selector cannot preserve the supplied laws")
    return model


def _pair(laws, text, base, revised):
    if not 1 <= base < revised <= len(laws):
        raise ValueError("expected 1 <= base < revised <= number of laws")
    old = compile_release(laws[:base])
    # Rebuild the original revised program independently of any proposals.
    lines = split_source_lines(text, keepends=True)
    prefix = "".join(lines[:laws[revised].line-1]) if revised < len(laws) else text
    new = continue_from(prefix, base)["versions"][-1]["program"]
    return old, new


def replay(text, base, revised):
    """Recreate the learned program from its AC and two release boundaries."""
    _, laws = parse(text)
    old, new = _pair(laws, text, base, revised)
    return _choose(old, new, laws)


def learn(text, evidence, base, *, limit=128):
    """Append the closest distinguishing case until all prior wins are retained.

    Unmatched outputs are never invented. Identical inputs with conflicting
    requirements fail closed. A failed run returns no partially accepted model.
    """
    domain, laws = parse(text)
    revised = len(laws)
    old, new = _pair(laws, text, base, revised)
    if not isinstance(evidence, list) or not 1 <= len(evidence) <= MAX_CASES:
        raise ValueError(f"need 1 to {MAX_CASES} observations")
    if limit < 1:
        raise ValueError("limit must be positive")
    defaults, original = combine(laws)
    input_names = {k for x, _ in original for k in x}
    # Compare against the law's actual observations before asking whether
    # either fitted program happened to predict the evidence correctly.
    seen = {_identity(x): dict(y) for x, y in original}
    rows, protected_fields = [], []
    for item in evidence:
        if not isinstance(item, dict) or set(item) != {"inputs", "expected"}:
            raise ValueError("each observation needs inputs and expected")
        x, y = _row(item["inputs"]), _row(item["expected"])
        if not y or y.keys() - new["outputs"].keys() or x.keys() - input_names:
            raise ValueError("unknown input or empty/unknown expected output")
        identity = _identity({**defaults, **x})
        known = seen.setdefault(identity, {})
        for k, v in y.items():
            if k in known and not _same(known, k, v):
                raise ValueError(f"conflicting evidence for {k}")
            known[k] = v
        a, b = evaluate(old, x), evaluate(new, x)
        prior = _hit(a, y)
        current = _hit(b, y)
        protected_fields.append({k: v for k, v in y.items() if _same(a, k, v) or _same(b, k, v)})
        rows.append((x, y, prior, current))
    protected = {i for i, (_, _, a, b) in enumerate(rows) if a or b}
    model, trace, proposal = new, [], text
    anchors = [x for x, y in original if not _hit(evaluate(old, x), y)]

    def distance(i):
        x, y, _, _ = rows[i]
        record = {**defaults, **x}
        # Prefer a contrast with as few changes as possible from a new law.
        gaps = (sum(not _same(other, k, v) for k, v in record.items()) +
                len(other.keys() - record.keys()) for other in anchors)
        return min(gaps, default=0), _proposal(x, y)

    for iteration in range(limit + 1):
        predicted = [evaluate(model, row[0]) for row in rows]
        hits = {i for i, actual in enumerate(predicted) if _hit(actual, rows[i][1])}
        losses = protected - hits
        gaps = {i for i, actual in enumerate(predicted) if not _hit(actual, protected_fields[i])}
        trace.append({"iteration": iteration, "hits": len(hits), "remaining": len(losses),
                      "unresolved": len(rows) - len(hits),
                      "protected": len(protected), "records_with_lost_fields": len(gaps)})
        if not gaps:
            break
        if iteration == limit:
            raise ValueError(f"limit reached with {len(gaps)} protected observations still failing")
        i = min(losses or gaps, key=distance)
        x = rows[i][0]
        delta = {k: v for k, v in protected_fields[i].items() if not _same(predicted[i], k, v)}
        addition = _proposal(x, delta)
        trace[-1]["proposed"] = addition.splitlines()[2].split()[1]
        proposal += addition
        _, updated = parse(proposal)
        model = _choose(old, new, updated)
    return dict(domain=domain, base=base, revised=revised, source=proposal,
                original_sha256=hashlib.sha256(text.encode()).hexdigest(),
                cases=len(rows), original_hits=sum(a for _, _, a, b in rows),
                revised_hits=sum(b for _, _, a, b in rows),
                recovered=sum(a and not b for _, _, a, b in rows),
                proposals=len(trace)-1, trace=trace, program=model)
