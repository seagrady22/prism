"""Freeze anonymous fits, then emit plain AC for fresh inputs and check every output."""
from __future__ import annotations
from collections import defaultdict
from fractions import Fraction
import json
import re
from pathlib import Path
import subprocess

from prism import ac
from .. import PRIVATE, ROOT, digest, run_dir, write_new
from . import search

D = Path(__file__).resolve().parent


def encode(obj):
    return json.dumps(obj, default=ac.serial, sort_keys=True, indent=2)+"\n"


def literal(value):
    return str(value) if type(value) is Fraction else json.dumps(value)


def prepare(laws):
    _, cases = ac.combine(laws)
    rows = ac.observations(laws)
    # The experiment has fewer than 10 fields on either side.
    bindings = {}
    for j, prefix in enumerate("xy"):
        names = sorted({k for pair in cases for k in pair[j]})
        assert len(names) < 10
        bindings.update({prefix+str(i): name for i, name in enumerate(names)})
    labels = sorted({v for row in rows for v in row["inputs"].values() if type(v) is str})
    tokens = {v: f"tag{i}" for i, v in enumerate(labels)}
    for row in rows:
        row["inputs"] = {k: tokens.get(v, v) for k, v in row["inputs"].items()}
    fit = search.fit(rows)
    return dict(bindings=bindings, tokens=tokens, model=fit, rows=len(rows),
                observations=digest(encode(rows).encode()))


def fitted_rules(fit, x):
    names, tokens = fit["bindings"], fit["tokens"]
    for case in fit["model"]["groups"]:
        if all(tokens.get(x[names[k]]) == v for k, v in case["when"].items()):
            return {names[k]: re.sub(r"\bx[0-9]+\b", lambda m: names[m[0]], expr)
                    for k, expr in case["rules"].items() if expr is not None}
    return {}


def emit(fit, inputs):
    """Only the query inputs are visible here. Compress repeated rows into finite grids."""
    axis = max(sorted(inputs[0]), key=lambda k: len({x[k] for x in inputs}))
    groups = defaultdict(list)
    for x in inputs:
        fixed = tuple(sorted((k, v) for k, v in x.items() if k != axis))
        rules = tuple(sorted(fitted_rules(fit, x).items()))
        if rules:
            groups[fixed, rules].append(x[axis])
    lines = ["domain inferred"]
    for i, ((fixed, rules), values) in enumerate(groups.items()):
        lines.extend(["", f"law group_{i}"])
        lines.extend(f"    given {k} = {literal(v)}" for k, v in fixed)
        lines.append(f"    for {axis} in [{', '.join(map(literal, values))}]")
        lines.extend(f"    expect {k} = {expr}" for k, expr in rules)
    return "\n".join(lines)+"\n" if groups else ""


def key(row):
    return tuple(sorted(row.items()))


def execute(fit, inputs):
    text = emit(fit, inputs)
    if not text:
        return text, {}
    cases = ac.combine(ac.parse(text)[1])[1]
    return text, {key(x): y for x, y in cases}


def score(queries, predictions):
    hits = 0
    first = None
    for x, expected in queries:
        got = predictions.get(key(x), {})
        if got.keys() == expected.keys() and all(type(v) is type(got[k]) and v == got[k]
                                               for k, v in expected.items()):
            hits += 1
        elif first is None:
            first = dict(inputs=x, expected=expected, actual=got)
    return dict(hits=hits, total=len(queries), first_miss=first)


def fit_all(dest):
    fits = {}
    for path in sorted(D.glob("*.ac")):
        domain, laws = ac.parse(path.read_text(encoding="utf8"))
        assert domain == path.stem
        releases = [prepare(laws[:i]) for i in range(1, len(laws)+1)]
        try:
            stock = ac.compile_release(laws)
            error = None
        except ValueError as exc:
            stock, error = None, str(exc)
        fits[domain] = dict(releases=releases, stock=stock, error=error, training=ac.combine(laws)[1])
    blob = encode(fits)
    write_new(dest/"programs.json", blob)
    files = [*D.glob("*.py"), *D.glob("*.ac"), *Path(ac.__file__).parent.glob("*.py")]
    repo = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True)
    freeze = dict(revision=repo.stdout.strip() or None, programs=digest(blob.encode()),
                sources={str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in files},
                procedure="All outputs must agree. Compare one frozen model per final table. "
                          "Only the lab search can inline witnessed output substitutions.")
    write_new(dest/"freeze.json", encode(freeze))


def run(dest):
    fit_all(dest)
    # Independent calculations are not imported by the search.
    from .checks import CHECKS, rotate
    frozen = (dest/"programs.json").read_bytes()
    assert digest(frozen) == json.loads((dest/"freeze.json").read_text())["programs"]
    models = ac.decode(frozen)
    assert models.keys() == CHECKS.keys()
    results = {}
    for domain, trial in models.items():
        fit = trial["releases"][-1]
        train = trial["training"]
        samples = list(CHECKS[domain]())
        inputs = [x for x, _ in samples]
        assert len({key(x) for x in inputs}) == len(inputs)
        assert not {key(x) for x in inputs}.intersection(key(x) for x, y in train)
        _, known = execute(fit, [x for x, y in train])
        training = score(train, known)
        assert training["hits"] == training["total"]
        text, predictions = execute(fit, inputs)
        write_new(dest/(domain+".ac"), text)
        write_new(dest/(domain+"-checks.json"), encode(samples))
        stock = trial["stock"]
        comparison = (score(samples, {key(x): ac.evaluate(stock, x) for x in inputs})
                    if stock else dict(error=trial["error"]))
        results[domain] = dict(stock=comparison, search=score(samples, predictions), training=training)
        if domain == "phase":
            # Use the inferred link to roll forward. No target values enter the loop.
            link, = fit["model"]["links"]
            slot = fit["bindings"][link["input"]]
            output = fit["bindings"][link["output"]]
            current = inputs
            for _ in range(25):
                unique = {key(x): x for x in current}
                _, values = execute(fit, list(unique.values()))
                current = [{**x, slot: values[key(x)][output]} for x in current]
            hits = sum(last[slot] == rotate(x, 25) for x, last in zip(inputs, current))
            results[domain]["after_25"] = dict(hits=hits, total=len(inputs))
    write_new(dest/"results.json", encode(results))
    from .limits import challenge
    controls = challenge(models, dest, fitted_rules)
    write_new(dest/"limits.json", encode(controls))
    witness = controls["alternative"]
    # The independent transfer calculation supplies the verdict on the new input.
    lines = ["domain transfer", "", "law distinguish_counters"]
    lines.extend(f"    given {k} = {v}" for k, v in witness["inputs"].items())
    lines.append(f"    expect valid = {literal(witness['valid'])}")
    proposal = "\n".join(lines) + "\n"
    ac.combine(ac.parse(proposal)[1])
    write_new(dest/"proposed.ac", proposal)
    from .packing import measure
    write_new(dest/"packing.json", encode(measure(models, dest, controls, execute, key)))
    return results


if __name__ == "__main__":
    folder = run_dir(PRIVATE, "seven")
    print(folder, flush=True)
    for name, s in run(folder).items():
        print(name, "stock", s["stock"].get("hits", s["stock"].get("error")),
              "search", s["search"]["hits"], "/", s["search"]["total"], s.get("after_25", ""))
