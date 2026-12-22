"""Counterexamples to plausible alternative observations of the same interface."""
from copy import deepcopy
from decimal import Decimal
import json
import re

from . import digest
from .cases import Case


def alternatives(problem, args, result):
    """Post-process one language's actual result. No access to the reference label."""
    x = args[0]
    choices = {"as returned": result}
    if problem in ("fib", "rhythm"):
        choices.update({"unsigned 16-bit": result % 65536, "empty means zero": result if x else 0,
                        "one extra": result + 1})
    elif problem == "atoms":
        choices.update({"literal C": x.count("C"), "ignore subscripts": len(re.findall("C(?![a-z])", x)),
                        "one digit total": result % 10})
    elif problem == "energy":
        choices.update({"whole joules": round(result), "grams": result / 1000,
                        "integer kilograms": round(x) * 299792458**2})
    elif problem == "orbit":
        choices.update({"circular": x, "farthest": 2*x - result, "whole AU": round(result)})
    elif problem == "pitch":
        choices.update({"whole notes": round(result), "pitch class": result % 12,
                        "octave high": result + 12})
    return choices


def narrow(rows, prior=None):
    """Report the first separating observation, retaining all alternatives that still fit."""
    result = deepcopy(prior) if prior is not None else {}
    for row in rows:
        for lang, value in row["actual"].items():
            values = alternatives(row["problem"], row["args"], value)
            entry = result.setdefault(row["problem"], {}).setdefault(lang, {
                "survivors": list(values), "witnesses": {}})
            for name in list(entry["survivors"]):
                error = abs(Decimal(str(values[name])) - Decimal(str(row["expected"])))
                if error > Decimal(str(row["tolerance"])):
                    entry["witnesses"][name] = {
                        "case": {k: row[k] for k in ("key", "problem", "args", "expected", "tolerance")},
                        "observed": values[name]}
                    entry["survivors"].remove(name)
    return result


def collect(result):
    """A witness becomes a regression, never a second independent reference."""
    cases = {}
    for langs in result.values():
        for entry in langs.values():
            for witness in entry["witnesses"].values():
                c = witness["case"]
                cases[c["key"]] = c
    return list(cases.values())


def previous(parent):
    """Load the most recently completed local lesson set. Only bounded data crosses runs."""
    files = [f for f in parent.glob("science-*/lessons.json")
             if not f.is_symlink() and not f.parent.is_symlink() and (f.parent / "ATLAS.md").is_file()]
    if not files:
        return None, []
    path = max(files, key=lambda f: f.stat().st_mtime_ns)
    raw = path.read_bytes()
    records = json.loads(raw)["regressions"]
    return {"run": path.parent.name, "sha256": digest(raw)}, [
        Case(**(row | {"args": tuple(row["args"])})) for row in records]
