"""Grow a small rule language from synthetic acceptance cases. No external source required.

Each dispatch key has a finite set of expressions. The product of the remaining
sets is the exact continuation set for this grammar. Only synthetic labels from
the declared H-16 table are available to the learner.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import tempfile

from lab.release_cases import DATA, load_quantity

from . import digest, encode, run_program, write_new

# Expressions are fixed, reviewed templates. Never splice a dataset into program text.
# name -> (quantity expression, basis, optional test for an outlier)
RULES = {
    "blank": ("null", "unset", ""),
    "one": ("1", "per_unit_line", ""),
    "twelve": ("12", "base_rate", ""),
    "nine": ("9", "material_default", ""),
    "eight": ("8", "qty_per_unit", ""),
    "allowance": ("a", "base_rate", ""),
    "material": ("m", "material_default", ""),
    "fixed": ("f", "qty_per_unit", ""),
    "unchecked": ("x", "measured_units", ""),
    "inclusive": ("x", "measured_units", "x >= cap"),
    "round": ("ceil(x)", "measured_units", "x > cap"),
    "hundred": ("x", "measured_units", "x > 100"),
    "measured": ("x", "measured_units", "x > cap"),
}
BASIS = ("unset", "per_unit_line", "base_rate", "material_default", "qty_per_unit",
         "measured_units", "measured_units_outlier")


def grid(table, prefix, values, allowance, material, fixed, cap):
    config = deepcopy(table)
    config.update(measured=values, outlier_cap=cap)
    for case in config["use_cases"]:
        for field, value in [("yard_allowance", allowance), ("material_quantity", material),
                             ("per_load", fixed)]:
            if field in case:
                case[field] = value
    return [r | {"goal": prefix + r["goal"]} for r in load_quantity(config)]


def inputs(row):
    d = row["kwargs"]
    fields = (d["base_vol_rate"], d["material_default"], d["qty_per_unit"])
    key = (d["line_uom"], d["uses_vendor_scales"], *(x is not None for x in fields))
    return key, (float(d["measured_units"]), d["outlier_cap"], *fields)


def predict(rule, args):
    x, cap, a, m, f = args
    expr, basis, test = RULES[rule]
    if {"": False, "x >= cap": x >= cap, "x > cap": x > cap, "x > 100": x > 100}[test]:
        return None, "measured_units_outlier"
    return {"null": None, "1": 1, "12": 12, "9": 9, "8": 8, "a": a, "m": m,
            "f": f, "x": x, "ceil(x)": math.ceil(x)}[expr], basis


def initial(rows):
    space = {}
    for row in rows:
        key, (_, _, a, m, f) = inputs(row)
        if key in space:
            continue
        fields = {"a": a, "m": m, "f": f}
        space[key] = [r for r, (expr, _, _) in RULES.items() if fields.get(expr, True) is not None]
    return space


def size(space):
    return math.prod(map(len, space.values()))


def learn(space, rows, trace, width=2):
    """Choose the most evenly split predictions first. Inspect its label only after selection."""
    pending = list(rows)
    while pending:
        def score(row):
            key, args = inputs(row)
            groups = Counter(predict(rule, args)[:width] for rule in space[key])
            return 1 - max(groups.values()) / len(space[key])

        row = max(pending, key=score)
        key, args = inputs(row)
        expected = tuple(row["expect"][:width])
        prior = space[key]
        survivors = [rule for rule in prior if predict(rule, args)[:width] == expected]
        if not survivors:
            raise ValueError("No continuation for " + row["goal"])
        if survivors != prior:
            before = size(space)
            space[key] = survivors
            trace.append({"goal": row["goal"], "observations": width, "expected": expected,
                          "before": before, "after": size(space), "rules": survivors,
                          "eliminated": [r for r in prior if r not in survivors]})
        else:
            break  # All remaining predictions agree. Check that consensus below.
        pending.remove(row)
    for row in rows:
        key, args = inputs(row)
        if any(predict(r, args)[:width] != tuple(row["expect"][:width]) for r in space[key]):
            raise ValueError("Unanimous prediction contradicts " + row["goal"])


def render(selected):
    """Emit executable programs over a normalized row (group, x, cap, a, m, f)."""
    py = ["import sys", "from math import ceil", "def bill(group, x, cap, a, m, f):"]
    js = ['"use strict";', 'const ceil = Math.ceil;', 'function bill(group, x, cap, a, m, f) {']
    c = ['#include <math.h>', '#include <stdio.h>', 'typedef struct { double value; int basis; } Bill;',
         'static Bill bill(int group, double x, double cap, double a, double m, double f) {']
    for i, rule in enumerate(selected):
        expr, basis, test = RULES[rule]
        b = BASIS.index(basis)
        value = "-1" if expr == "null" else expr  # negative values are outside the domain
        py.append(f"    if group == {i}:")
        js.append(f"  if (group === {i}) {{")
        c.append(f"  if (group == {i}) {{")
        if test:
            py.append(f"        if {test}: return -1, 6")
            js.append(f"    if ({test}) return [-1, 6];")
            c.append(f"    if ({test}) return (Bill){{-1, 6}};")
        py.append(f"        return {value}, {b}")
        js.append(f"    return [{value}, {b}];\n  }}")
        c.append(f"    return (Bill){{{value}, {b}}};\n  }}")
    py += ["    raise ValueError(group)", "for line in sys.stdin:",
           "    print(*bill(*map(float, line.split())))"]
    js += ['  throw new Error("unseen group");', '}',
           r'for (const line of require("node:fs").readFileSync(0,"utf8").trim().split(/\r?\n/))',
           r'  console.log(...bill(...line.trim().split(/\s+/).map(Number)));']
    c += ['  return (Bill){-1, -1};', '}', 'int main(void) {',
          '  int g; double x, cap, a, m, f;',
          '  while (scanf("%d%lf%lf%lf%lf%lf", &g, &x, &cap, &a, &m, &f) == 6) {',
          '    Bill b = bill(g,x,cap,a,m,f);', '    if (b.basis < 0) return 2;',
          r'    printf("%.17g %d\n", b.value, b.basis);', '  }', '  return 0;', '}']
    return {ext: "\n".join(lines) + "\n" for ext, lines in (("py", py), ("js", js), ("c", c))}


def compile_release(folder, space, step):
    folder.mkdir(mode=0o700)
    programs = render([rules[0] for rules in space.values()])
    for ext, text in programs.items():
        write_new(folder / ("bill." + ext), text)
    lock = {"observations_added": step, "count": size(space), "basis": BASIS,
            "groups": [{"key": k, "selected": v[0], "survivors": list(v)} for k, v in space.items()],
            "source": {ext: digest(text.encode()) for ext, text in programs.items()}}
    write_new(folder / "frozen.json", encode(lock))
    return lock


def exercise(folder, lock, rows, cc, node):
    groups = [tuple(g["key"]) for g in lock["groups"]]
    lines, model = [], []
    for row in rows:
        key, args = inputs(row)
        index = groups.index(key)
        lines.append(" ".join(str(x if x is not None else -1) for x in (index, *args)))
        model.append(list(predict(lock["groups"][index]["selected"], args)))
    wire = "\n".join(lines) + "\n"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        binary = str(Path(tmp) / "bill")
        run_program([cc, "-std=c11", str(folder / "bill.c"), "-lm", "-o", binary], "")
        for cmd in ([sys.executable, "-I", "-B", str(folder / "bill.py")],
                    [node, str(folder / "bill.js")], [binary]):
            lines = run_program(cmd, wire).splitlines()
            for expected, line in zip(model, lines, strict=True):
                x, basis = line.split()
                if not 0 <= int(basis) < len(BASIS):
                    raise ValueError("Invalid basis")
                if [None if float(x) == -1 else float(x), BASIS[int(basis)]] != expected:
                    raise ValueError(f"Generated {cmd[0]} diverged from the rule interpreter")
    return model


def grow(folder, cc, node, data=DATA):
    table = json.loads(data.read_text(encoding="utf8"))["load_quantity"]
    original = list(load_quantity(table))
    varied = grid(table, "vary-", [11, 18.5, 75, 75.25], 11, 6, 10, 75)
    space, steps = initial(original), []
    seed = next(r for r in original if r["goal"] == "weight-Ton-12")
    versions = {}
    for name, rows, width in (("v0", [seed], 1), ("v1", [seed], 2),
                              ("v2", original, 2), ("v3", original + varied, 2)):
        offset = len(steps)
        learn(space, rows, steps, width)
        versions[name] = compile_release(folder / name, space, steps[offset:])

    # New input values arrive only after every program and group binding has been written.
    extra = grid(table, "reserve-", [14, 17.25, 99.75, 115, 115.25], 14, 7, 16, 115)
    suites = {"H16": original, "varied": varied, "reserve": extra}
    rows = original + varied + extra
    report = {"source": digest(data.read_bytes()), "cases": suites, "versions": {},
              "languages": ["Python", "JavaScript", "C"], "initial": size(initial(original))}
    for name, lock in versions.items():
        results = exercise(folder / name, lock, rows, cc, node)
        values = {row["goal"]: v for row, v in zip(rows, results, strict=True)}
        failures = {key: [r["goal"] for r in suite if values[r["goal"]] != r["expect"]]
                    for key, suite in suites.items()}
        report["versions"][name] = {"survivors": lock["count"], "failures": failures,
                                    "trace": lock["observations_added"], "values": values}
    write_new(folder / "growth.json", encode(report))
    return report
