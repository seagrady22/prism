"""Post-fit controls. These tests deliberately go beyond the examples used for scoring."""
from itertools import product
from fractions import Fraction

from prism import ac


def collisions(rows):
    """Remove one column at a time. Report the first indistinguishable pair."""
    result = {}
    for slot in sorted(rows[0][0]):
        previous = {}
        for x, y in rows:
            key = tuple((k, type(v), v) for k, v in sorted(x.items()) if k != slot)
            if key in previous:
                before, output = previous[key]
                if output != y:
                    result[slot] = dict(left=[before, output], right=[x, y])
                    break
            else:
                previous[key] = (x, y)
    return result


def competing_counts(rows):
    """Contrast exact conservation with finite counters. Fit their width to the observations."""
    def modular(x, width):
        return (x["a"]+x["b"]) % width == (x["c"]+x["d"]) % width

    # This alternative family is supplied as a challenge, never as a training rule.
    width = next(w for w in range(2, 100) if all(modular(x, w) == y["valid"] for x, y in rows))
    for values in product(range(width+1), repeat=4):
        x = dict(zip("abcd", values))
        expected = x["a"]-x["c"] == x["d"]-x["b"]
        if expected != modular(x, width):
            return dict(width=width, agreements=len(rows), inputs=x, valid=expected,
                        alternative=modular(x, width))
    raise AssertionError("expected a distinguishing record")


def challenge(models, folder, predict):
    training = {name: trial["training"] for name, trial in models.items()}
    hidden = {name: collisions(rows) for name, rows in training.items()}
    extra = ac.decode((folder/"transfer-checks.json").read_text())
    witness = competing_counts(training["transfer"] + extra)
    # Removing the distinction between trials creates contradictory deterministic outputs.
    sample = """domain sample
law first
    given red = 1
    given blue = 1
    expect drew_red = true
law second
    given red = 1
    given blue = 1
    expect drew_red = false
"""
    try:
        ac.combine(ac.parse(sample)[1])
    except ValueError as exc:
        if "disagree" not in str(exc):
            raise
        conflict = str(exc)
    else:
        raise AssertionError("a conflicting sample was accepted")
    unknown = dict(amount=Fraction(2), source="km", target="m")
    conversion = models["conversion"]["releases"][-1]
    return dict(collisions=hidden, alternative=witness, conflicting_trials=conflict,
                unseen=dict(input=unknown, prediction=predict(conversion, unknown)))
