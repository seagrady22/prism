"""Keep a prior output rule if it still satisfies every applicable criterion."""
from .syntax import combine, parse
from .compiler import compile_release, fields, score


def extend(previous, laws):
    """Compare each observable independently. Retain a falsifying case for changes."""
    laws = list(laws)
    candidate = compile_release(laws)
    _, cases = combine(laws)
    decisions = {}
    for k, rule in candidate["outputs"].items():
        if k not in previous["outputs"]:
            decisions[k] = {"status": "added"}
            continue
        prior = previous["outputs"][k]
        attempt = {"defaults": candidate["defaults"], "outputs": {k: prior}}
        for x, y in cases:
            if k in y and score(attempt, [(x, {k: y[k]})])[0] != 1:
                decisions[k] = {"status": "changed", "input": x, "required": y[k]}
                break
        else:
            candidate["outputs"][k] = prior
            decisions[k] = {"status": "preserved"}
    candidate["bindings"] = {k: fields(r) for k, r in candidate["outputs"].items()}
    candidate["inputs"] = sorted(set().union(*candidate["bindings"].values()))
    for law in laws:
        count, total = score(candidate, law.cases)
        if count != total:
            raise ValueError(f"could not preserve {law.name}")
    return candidate, decisions


def continue_from(text, base):
    """Start with a specified cumulative model, then extend one law at a time."""
    domain, laws = parse(text)
    if not 1 <= base <= len(laws):
        raise ValueError("invalid base release")
    model = compile_release(laws[:base])
    result = []
    for i in range(base, len(laws)+1):
        decisions = {}
        if i > base:
            model, decisions = extend(model, laws[:i])
        result.append({"index": i, "law": laws[i-1].name, "program": model,
                       "decisions": decisions, "scores": [score(model, l.cases) for l in laws]})
    return {"domain": domain, "versions": result}
