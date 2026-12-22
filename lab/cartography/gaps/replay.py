"""Render the frozen observations, fitted arithmetic failures and probe votes."""
from pathlib import Path
import json
import re

from prism import ac
from .. import write_new
from .search import pad


def view(case, guess, model, rows):
    slots = list(dict.fromkeys(re.findall(r"\bx\d+\b", guess["guards"][0])))
    if len(slots) != 2:
        return None
    def pair(x):
        return tuple(str(x[k]) for k in slots)

    grids = []
    for which in ("observed", "trimmed", "extended"):
        g = guess.get("trimmed") if which == "trimmed" else guess
        if not g:
            continue
        axes = g["axes"] if which == "observed" else pad(g["axes"])
        available = {pair(r["inputs"]) for r in rows if r["inputs"].keys() == g["axes"].keys()
                     and all(v in g["axes"][k] for k, v in r["inputs"].items())}
        failures = {pair(r["inputs"]) for r in g.get("undefined", [])+g["outside"]}
        def state(p):
            if p in available:
                return "observed"
            if p in failures:
                return "undefined"
            return "unseen"
        a, b = [list(map(str, axes[k])) for k in slots]
        grids.append(dict(mode=which, a=a, b=b, states=[[state((x, y)) for x in a] for y in b]))
    comp = case["comparison"]
    return dict(study=case["study"], fields=[model["bindings"][k] for k in slots],
                grids=grids, candidates=comp["candidates"], reference=comp["common_reference"],
                arithmetic=case["arithmetic"], reduced=case["reduced"], filtered=case["filtered"],
                gaps=case["gaps"], probes=[dict(label=", ".join(f"{k} = {v}" for k, v in p["inputs"].items()),
                                               votes=p["votes"], answer=p["predicate_answer"]) for p in comp["checks"]])


def render(dest, results):
    models = ac.decode((dest/"candidates.json").read_text(encoding="utf8"))
    tables = ac.decode((dest/"tables.json").read_text(encoding="utf8"))
    data = []
    for case in results["cases"]:
        name = case["study"]
        if case["comparison"]["candidates"]:
            model = models[name]
            g = next(x for x in model["layouts"] if [model["bindings"][k] for k in x["axes"]] == case["inputs"])
            panel = view(case, g, model, tables[name])
            if panel:
                data.append(panel)
    data.sort(key=lambda c: (not c["reference"], not c["arithmetic"], c["study"]))
    template = Path(__file__).with_name("replay.html").read_text(encoding="utf8")
    payload = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    write_new(dest/"MAP.html", template.replace("__PANELS__", payload))
