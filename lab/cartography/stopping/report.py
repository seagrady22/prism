"""Generate an offline replay from the frozen timing and question traces."""
import json
from pathlib import Path
import sys

from prism import ac
from .. import write_new
from ..gaps.experiment import bind, restore
from ..questions.report import describe
from .experiment import verify


def render(dest):
    verify(dest)
    meta = ac.decode((dest/"freeze.json").read_text())
    stats = ac.decode((dest/"results.json").read_text())
    examples = []
    for row in ac.decode((dest/"traces.json").read_text()):
        slow, fast = row["full"], row["stop"]
        if not fast["log"]:
            continue
        key = meta["interfaces"][row["study"]]
        q = fast["log"][0]
        trigger = fast["trigger"]
        examples.append(dict(study=row["study"], family=row["family"],
                             inputs=describe(restore(q["inputs"], key["names"], key["tags"])),
                             rule=bind(trigger["rule"], key["names"]) if trigger else None,
                             rival=trigger["alternative"] if trigger else None,
                             answer=q["response"], gaps=fast["gaps"],
                             checked=q["inspected"], total=slow["work"]["inspected"]))
    cases = sorted(examples, key=lambda e: (e["family"], e["study"]))
    payload = json.dumps(dict(timing=stats["times"], cases=cases),
                         separators=(",", ":")).replace("<", r"\u003c")
    html = Path(__file__).with_name("replay.html").read_text(encoding="utf8")
    write_new(dest/"MAP.html", html.replace("__RUN__", payload))


if __name__ == "__main__":
    render(Path(sys.argv[1]))
