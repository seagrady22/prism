"""Expand the two H-16 acceptance tables for `prism snapshot --cases`."""
from __future__ import annotations

import argparse
from itertools import product
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "notes" / "16-acceptance.json"


def _bind(binding, goal, inputs):
    module, symbol = binding["entry"].rsplit(".", 1)
    kwargs = {param: inputs.get(field) for field, param in binding["inputs"].items()}
    return {"entry": module.replace(".", "/") + ".py::" + symbol,
            "goal": goal, "kwargs": binding["fixed"] | kwargs}


def load_quantity(table):
    binding = table["binding"]
    cap = table["outlier_cap"]
    for case in table["use_cases"]:
        for unit, measured in product(case["units"], table["measured"]):
            goal = f"{case['id']}-{unit}-{measured}"
            inputs = dict(case, unit=unit, measured=str(measured), outlier_cap=cap)
            basis = case["expect"]
            if basis == "measurement_or_outlier":
                basis = "outlier" if measured > cap else "measurement"
            quantity = {
                "allowance": case.get("yard_allowance"), "measurement": float(measured),
                "outlier": None, "one": 1.0, "material": case.get("material_quantity"),
                "fixed": case.get("per_load"), "blank": None,
            }[basis]
            yield _bind(binding, goal, inputs) | {"expect": [quantity, binding["basis"][basis]]}


def source_excerpt(table):
    binding = table["binding"]
    lines = table["lines"]
    for sep, omit, terms in product(table["separator"], table["omit_one_based"], table["terms"]):
        positions = [i for i in range(1, len(lines) + 1) if i not in omit]
        text = sep.join(lines[i - 1] for i in positions)
        ranges = []
        for line in positions:
            if ranges and ranges[-1][1] + 1 == line:
                ranges[-1][1] = line
            else:
                ranges.append([line, line])
        raw = sep.join(lines).splitlines(keepends=True) if sep == "\r\n" else None
        inputs = dict(lines=lines, terms=terms, omit_one_based=[i - 1 for i in omit], crlf_lines=raw)
        goal = f"{'CRLF' if raw else 'LF'}-omit{omit}-task{terms}"
        yield _bind(binding, goal, inputs) | {
            "sets": [binding["inputs"][k] for k in ("omit_one_based", "terms")],
            "select": [0, 1], "expect": [text, ranges],
        }


if __name__ == "__main__":
    tables = {"load_quantity": load_quantity, "source_excerpt": source_excerpt}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", choices=tables)
    name = parser.parse_args().table
    spec = json.loads(DATA.read_text(encoding="utf-8"))
    print(json.dumps(list(tables[name](spec[name])), indent=2))
