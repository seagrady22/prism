"""Make a local standalone comparison from the recorded runs."""
import json
from pathlib import Path
import sys

from .. import write_new
from . import experiment


def build(dest):
    meta = experiment.verify(dest)
    cases = json.loads((dest/"results.json").read_bytes())
    for key, entry in cases.items():
        full = json.loads((dest/(key+".json")).read_bytes())
        runs = full.pop("runs")
        if entry != full:
            raise ValueError("summary does not match raw data")
        entry["series"] = {}
        for method in ("online", "periodic"):
            entry["series"][method] = [
                dict(ms=r["ms"], sequence=r["sequence"]) for r in runs[method]]
        entry["stages"] = meta.get(key.split("_")[0])
    data = dict(cases=cases, repeats=meta["repeats"], block=meta["block"],
                witnesses=json.loads((dest/"witnesses.json").read_bytes())["totals"])
    template = Path(__file__).with_name("replay.html").read_text(encoding="utf8")
    payload = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    write_new(dest/"MAP.html", template.replace("__RESULTS__", payload))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
