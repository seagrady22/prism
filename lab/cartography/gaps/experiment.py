"""Freeze anonymous predictions and proposed AC before inspecting held-back filters."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys

from prism import ac
from .. import PRIVATE, ROOT, digest, run_dir, write_new
from ..extensions.experiment import TRAIN, PROBES
from ..seven import experiment as seven
from . import search

HERE = Path(__file__).resolve().parent


def wire(data):
    return json.dumps(data, default=ac.serial, ensure_ascii=True, indent=2, sort_keys=True)+"\n"


def anonymize(laws):
    rows = ac.observations(laws)
    cases = ac.combine(laws)[1]
    bindings = {}
    for side, prefix in enumerate("xy"):
        names = sorted({k for pair in cases for k in pair[side]})
        slots = sorted({k for row in rows for k in row[("inputs", "expected")[side]]})
        bindings.update(zip(slots, names, strict=True))
    tags = sorted({v for row in rows for part in row.values() for v in part.values()
                   if isinstance(v, str)})
    tokens = {v: f"label{i}" for i, v in enumerate(tags)}
    for row in rows:
        for obj in row.values():
            for k, v in obj.items():
                if isinstance(v, str):
                    obj[k] = tokens[v]
    return rows, bindings, {v: k for k, v in tokens.items()}


def bind(expression, names):
    return re.sub(r"\b[xy]\d+\b", lambda m: names[m[0]], expression)


def restore(record, names, tags):
    return {names[k]: tags.get(v, v) for k, v in record.items()}


def guarded_ac(name, guess, names, tags):
    lines = ["# Proposed support on the observed levels only.", f"domain {name}", "",
             "law inferred_support"]
    for k, levels in guess["axes"].items():
        literals = ", ".join(seven.literal(tags.get(v, v)) for v in levels)
        lines.append(f"    for {names[k]} in [{literals}]")
    lines.append("    where "+bind(guess["guards"][0], names))
    for k, formula in guess["formulas"].items():
        lines.append(f"    expect {names[k]} = "+bind(formula, names))
    return "\n".join(lines)+"\n"


def verify_proposal(text, rows, names, tags):
    """No changes to observed fields, output types or the set of covered inputs."""
    _, laws = ac.parse(text)
    left = {search.key(restore(r["inputs"], names, tags)): restore(r["expected"], names, tags)
            for r in rows}
    right = {search.key(x): y for x, y in ac.combine(laws)[1]}
    if left.keys() != right.keys() or any(wire(y) != wire(right[k]) for k, y in left.items()):
        raise ValueError("guarded replay failed")
    return len(left)


def freeze(dest, paths):
    files = [*paths, *HERE.glob("*.py"), HERE.parent/"__init__.py", HERE/"replay.html",
             *(HERE.parent/"seven").glob("*.py"), *Path(ac.__file__).parent.glob("*.py"),
             HERE.parent/"extensions"/"experiment.py"]
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                              capture_output=True, check=True).stdout.strip()
    fingerprints = {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in files}
    rows_by_file, models = {}, {}
    out = dest/"proposed"
    out.mkdir(mode=0o700)
    for path in paths:
        name = path.stem
        if name in rows_by_file:
            raise ValueError("duplicate study")
        rows, names, tags = anonymize(ac.parse(path.read_text(encoding="utf8"))[1])
        rows_by_file[name] = rows
        # Only the plain table crosses this boundary.
        guesses = search.discover(rows)
        for i, (guess, group) in enumerate(zip(guesses, search.layouts(rows), strict=True)):
            if guess["guards"] and guess["formulas"]:
                text = guarded_ac(name, guess, names, tags)
                outputs = set(guess["formulas"])
                if all(r["expected"].keys() == outputs for r in group):
                    guess["replayed"] = verify_proposal(text, group, names, tags)
                    file = out/f"{name}-{i}.ac"
                    write_new(file, text)
                    guess["path"] = str(file.relative_to(dest))
        models[name] = dict(bindings=names, labels=tags, layouts=guesses)
    write_new(dest/"tables.json", wire(rows_by_file))
    write_new(dest/"candidates.json", wire(models))
    archive = [dest/"tables.json", dest/"candidates.json", *out.glob("*.ac")]
    snapshot = dict(revision=revision, python=sys.version, sources=fingerprints,
                    studies=[str(p.relative_to(ROOT)) for p in paths],
                    candidate={str(p.relative_to(dest)): digest(p.read_bytes()) for p in archive})
    write_new(dest/"freeze.json", wire(snapshot))


def verify_freeze(dest):
    snapshot = json.loads((dest/"freeze.json").read_text(encoding="utf8"))
    for root, group in ((dest, "candidate"), (ROOT, "sources")):
        for relative, h in snapshot[group].items():
            if digest((root/relative).read_bytes()) != h:
                raise ValueError(f"changed after freeze: {relative}")
    return snapshot


def run(dest):
    freeze(dest, TRAIN+PROBES)
    snapshot = verify_freeze(dest)
    from . import audit, replay
    results = audit.compare(dest, snapshot)
    verify_freeze(dest)
    write_new(dest/"results.json", wire(results))
    write_new(dest/"FINDINGS.md", audit.report(results))
    replay.render(dest, results)
    return results


if __name__ == "__main__":
    dest = run_dir(PRIVATE, "gaps")
    print(dest, flush=True)
    print(wire(run(dest)["totals"]))
