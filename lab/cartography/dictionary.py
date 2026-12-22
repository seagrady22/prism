"""Infer links from observations, with names and domain labels withheld from matching."""
from itertools import product
import math

# Safe common intersection of the four unary numeric contracts.
TRAIN = (2, 3, 4, 5, 8, 12)
RESERVED = (16, 20, 24, 28, 32, 36, 40)
OFFSETS = range(-1, 3)
NUMERIC = ("fib", "rhythm", "pitch", "energy")


def probes(commands, bindings, inputs, run_program):
    points = sorted({n + shift for n in inputs for shift in OFFSETS})
    profiles = {}
    for language, cmd in commands.items():
        functions = [bindings[k]["bindings"][language]["symbol"] for k in NUMERIC]
        lines = [f"{name} {n}" for name in functions for n in points]
        out = run_program(cmd, "\n".join(lines) + "\n").splitlines()
        for (name, n), value in zip(product(functions, points), out, strict=True):
            profiles.setdefault(f"{language}/{name}", {})[n] = float(value)
    return profiles


def compare(values, candidates, inputs):
    for a, b, shift in candidates:
        bad = []
        for n in inputs:
            x, y = values[a][n], values[b][n + shift]
            if not math.isclose(x, y, abs_tol=1e-10, rel_tol=1e-14):
                bad.append({"input": n, "left": x, "right": y})
        yield {"left": a, "right": b, "shift": shift, "compared": len(inputs),
               "first_difference": bad[0] if bad else None}


def infer(commands, bindings, run_program):
    profiles = probes(commands, bindings, TRAIN, run_program)
    names = sorted(profiles)
    search = ((a, b, s) for a, b, s in product(names, names, OFFSETS)
              if a < b and a.split("/")[0] != b.split("/")[0])
    return list(compare(profiles, search, TRAIN))


def validate(commands, bindings, run_program, candidates):
    profiles = probes(commands, bindings, RESERVED, run_program)
    valid = [(r["left"], r["right"], r["shift"]) for r in candidates if not r["first_difference"]]
    return list(compare(profiles, valid, RESERVED))
