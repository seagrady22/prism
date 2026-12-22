"""Check the stopping rule away from the single-omission benchmark."""
from collections import Counter
from pathlib import Path
import random
import sys

from prism import ac
from .. import digest, write_new
from ..gaps import search
from ..gaps.experiment import anonymize, restore, wire
from .detect import Planner
from .experiment import TRAIN, PROBES, verify, verify_disagreement, Trial


def run(dest, paired=None, repeats=32):
    verify(dest)
    # Use the six designs with declared exclusions from the earlier experiment.
    names = {"phase", "dial", "rhythm", "draw", "optics", "occupancy"}
    trials = []
    for source in TRAIN+PROBES:
        if source.stem not in names:
            continue
        rows = anonymize(ac.parse(source.read_text(encoding="utf8"))[1])[0]
        rng = random.Random(0)
        axes = search.axes_of(rows)
        seen = set()
        for _ in range(10000):
            omitted = tuple(sorted(rng.sample(range(len(rows)), 2)))
            visible = [r for i, r in enumerate(rows) if i not in omitted]
            if omitted in seen or search.axes_of(visible) != axes:
                continue
            seen.add(omitted)
            trials.append((source.stem, visible, omitted, {search.key(r["inputs"]) for r in rows}))
            if len(seen) == repeats:
                break
        if len(seen) != repeats:
            raise ValueError("too few distinct samples")
    scripts = []
    for stop in (False, True):
        planner = Planner(interrupt=stop, reuse=True)
        scripts.append([planner.run(visible, lambda _: "unspecified")["log"]
                        for _, visible, _, _ in trials])
    files = sorted((paired/"twins").glob("*.ac")) if paired else []
    lock = dict(code=digest(Path(__file__).read_bytes()), baseline=digest((dest/"freeze.json").read_bytes()),
                inputs=[(n, omitted, digest(wire(v).encode())) for n, v, omitted, _ in trials],
                paired_files={p.name:digest(p.read_bytes()) for p in files}, plans=scripts)
    write_new(dest/"controls-freeze.json", wire(lock))
    report = {}
    for side, stop in enumerate((False, True)):
        planner = Planner(interrupt=stop, reuse=True)
        scores = Counter()
        for i, (name, visible, _, truth) in enumerate(trials):
            def answer(x):
                return "observed" if search.key(x) in truth else "excluded"
            r = planner.run(visible, answer)
            if r["trigger"]:
                verify_disagreement(Trial(name, "two", 0, None, visible), r)
            if [q["inputs"] for q in r["log"]] != [q["inputs"] for q in scripts[side][i][:len(r["log"])]]:
                raise ValueError("changed question")
            replies = [q["response"] for q in r["log"]]
            scores.update(trials=1, triggers=int(bool(r["trigger"])), lookups=len(replies),
                          first=int(replies[:1] == ["observed"]), within_two=int("observed" in replies),
                          inspected=r["work"]["inspected"])
        report["stop" if stop else "full"] = dict(scores)
    if paired:
        from ..gaps.audit import opportunities
        trials_by_index = {(t["name"], t["removed"]): r for t, r in zip(
            ac.decode((dest/"freeze.json").read_text())["trials"],
            ac.decode((dest/"traces.json").read_text()), strict=True) if r["family"] == "false"}
        scores = Counter()
        for path in files:
            source = path.read_text(encoding="utf8")
            name, laws = ac.parse(source)
            rows, slots, tags = anonymize(laws)
            prior = trials_by_index[name, int(path.stem.split("-")[-1])]
            missing = opportunities(source)-{search.key(x) for x, _ in ac.combine(laws)[1]}
            def answer(x):
                return "excluded" if search.key(restore(x, slots, tags)) in missing else "unspecified"
            r = Planner(interrupt=True, reuse=False).run(rows, answer)
            scores.update(trials=1, triggers=int(bool(r["trigger"])),
                          retained=int(r["log"][0]["response"] == "excluded"),
                          same=int(list(r["log"][0]["inputs"].values()) ==
                                   list(prior["stop"]["log"][0]["inputs"].values())))
        report["intentional"] = dict(scores)
    write_new(dest/"controls.json", wire(report))
    return report


if __name__ == "__main__":
    print(run(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv)>2 else None))
