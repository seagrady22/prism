"""Offline replay of measured question sets across depths."""
import json
from pathlib import Path
import sys

from .. import write_new
from ..gaps.experiment import restore
from ..questions.report import describe
from . import corpus, experiment, plan
from ..gaps import search


def build(dest):
    meta = experiment.verify(dest)
    data = json.loads((dest/"results.json").read_bytes())
    if (dest/"reuse.json").exists():
        data["reuse"] = json.loads((dest/"reuse.json").read_bytes())
    rows = json.loads((dest/"decisions.json").read_bytes())
    frozen = json.loads((dest/"plans.json").read_bytes())
    # Pick one example for each study and depth without choosing by performance.
    axes, names = corpus.trials()
    examples = {}
    for t, row, choice in zip(axes, rows, frozen, strict=True):
        n = row["study"]
        if names[n] != meta["bindings"][n]:
            raise ValueError("bindings changed")
        group = examples.setdefault(str(row["hidden"]), {})
        if n in group:
            continue
        grid = search.grid(search.axes_of(t.visible))
        def question(bit):
            x = grid[bit.bit_length()-1]
            return [describe(restore(x, names[n], {})), "Excluded" if bit & row["original"] else "Valid"]
        branch = choice["adaptive"]["tree"]
        path = []
        while branch:
            bit, no, yes = branch
            path.append(question(bit))
            branch = no if bit & row["original"] else yes
        group[n] = dict(fixed=[question(b) for b in plan.bits(choice["fixed"]["ask"])],
                        adaptive=path, gaps=row["gaps"], alternatives=row["candidates"],
                        extra=row["adaptive_records"]-row["adaptive"])
    data["examples"] = examples
    template = Path(__file__).with_name("replay.html").read_text(encoding="utf8")
    payload = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    write_new(dest/"MAP.html", template.replace("__RESULTS__", payload))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
