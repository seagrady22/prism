"""Compare raw answer vectors with replayable AC and corrections, conditional on inputs."""
from copy import deepcopy
from fractions import Fraction
import json
import zlib

from prism import ac


def pack(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def scalar(v):
    # These AC tasks have only numeric, Boolean or null targets.
    if type(v) is Fraction:
        return v.numerator if v.denominator == 1 else [v.numerator, v.denominator]
    if type(v) in (bool, int, type(None)):
        return v
    raise ValueError("unsupported answer")


def vectors(values):
    return [[scalar(y[k]) for k in sorted(y)] for y in values]


def restore(payload, inputs, execute, key):
    data = json.loads(payload)
    if "raw" in data:
        return data["raw"]
    _, predictions = execute(data["fit"], inputs)
    rows = vectors(predictions.get(key(x), {}) for x in inputs)
    for index, values in data["side"]:
        rows[index] = values
    return rows


def compare(fit, queries, execute, key):
    inputs = [x for x, y in queries]
    truth = vectors(y for x, y in queries)
    # Charge the field and label bindings, all rules and every exception.
    decoder = dict(bindings=fit["bindings"], tokens=fit["tokens"],
                   model=dict(groups=fit["model"]["groups"]))
    predicted = restore(pack(dict(fit=decoder, side=[])), inputs, execute, key)
    side = [[i, y] for i, (p, y) in enumerate(zip(predicted, truth, strict=True)) if pack(y) != pack(p)]
    raw, generated = pack(dict(raw=truth)), pack(dict(fit=decoder, side=side))
    for data in (raw, generated):
        decoded = restore(zlib.decompress(zlib.compress(data, 9)), inputs, execute, key)
        assert pack(decoded) == pack(truth)
    # Inspect every prefix. Require a strict advantage through the end of this batch.
    last_raw_win = 0
    for n in range(1, len(inputs)+1):
        prefix = pack(dict(raw=truth[:n]))
        recipe = pack(dict(fit=decoder, side=[row for row in side if row[0] < n]))
        if len(zlib.compress(prefix, 9)) <= len(zlib.compress(recipe, 9)):
            last_raw_win = n
    return dict(rows=len(inputs), exceptions=len(side), raw=len(raw), rules=len(generated),
                prefer_rules_from=last_raw_win+1 if last_raw_win < len(inputs) else None,
                raw_zlib=len(zlib.compress(raw, 9)), rules_zlib=len(zlib.compress(generated, 9)))


def measure(models, folder, controls, execute, key):
    stats = {}
    for name, trial in models.items():
        queries = ac.decode((folder/(name+"-checks.json")).read_text())
        stats[name] = compare(trial["releases"][-1], queries, execute, key)
    # Separate control with a known discrepancy. Use the same decoder for both versions.
    counter = controls["alternative"]
    alt = deepcopy(models["transfer"]["releases"][-1])
    width = counter["width"]
    slots = {v: k for k, v in alt["bindings"].items()}
    a, b, c, d = [slots[k] for k in "abcd"]
    alt["model"]["groups"][0]["rules"][slots["valid"]] = (
        f"(({a} + {b}) % {width} == ({c} + {d}) % {width})")
    batch = models["transfer"]["training"] + ac.decode((folder/"transfer-checks.json").read_text())
    batch.append([counter["inputs"], {"valid": counter["valid"]}])
    correction = compare(alt, batch, execute, key)
    assert correction["exceptions"] == 1
    return dict(studies=stats, counter_control=correction)
