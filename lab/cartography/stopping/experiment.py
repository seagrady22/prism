"""Replay the finite AC admission task with and without interruption."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import random
import statistics
import subprocess
import sys
import time

from prism import ac
from .. import PRIVATE, ROOT, digest, run_dir, write_new
from ..extensions.experiment import TRAIN, PROBES
from ..gaps import search
from ..gaps.experiment import anonymize, restore, wire
from .detect import Planner

HERE = Path(__file__).resolve().parent


@dataclass
class Trial:
    name: str
    family: str
    layout: int
    removed: int | None
    rows: list

    def identify(self):
        return dict(name=self.name, family=self.family, layout=self.layout,
                    removed=self.removed, visible=digest(wire(self.rows).encode()))


def corpus(paths):
    """Use the prior finite grids. Keep even the controls with no exact guard."""
    trials, interfaces = [], {}
    for path in paths:
        rows, names, tags = anonymize(ac.parse(path.read_text(encoding="utf8"))[1])
        interfaces[path.stem] = dict(names=names, tags=tags)
        for layout, group in enumerate(search.layouts(rows)):
            axes = search.axes_of(group)
            points = search.grid(axes)
            full = len(points) == len(group)
            if not full:
                exact, _ = search.masks(axes, points, {search.key(r["inputs"]) for r in group})
                if not exact:  # Prior sparse completion studies, outside the guard task.
                    continue
            trials.append(Trial(path.stem, "complete" if full else "original", layout, None, group))
            for i in range(len(group)):
                visible = group[:i]+group[i+1:]
                if visible and search.axes_of(visible) == axes:
                    trials.append(Trial(path.stem, "control" if full else "mixed", layout, i, visible))
    return trials, interfaces


def freeze(dest, paths, trials, interfaces, shuffles):
    files = [*paths, *HERE.glob("*.py"), HERE.parent/"__init__.py",
             *(HERE.parent/"gaps").glob("*.py"), *(HERE.parent/"seven").glob("*.py"),
             *Path(ac.__file__).parent.glob("*.py"), HERE.parent/"extensions"/"experiment.py",
             HERE.parent/"questions"/"ask.py"]
    hashes = {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in files}
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                              capture_output=True, check=True).stdout.strip()
    # Force the no-witness branch to commit to any follow-up before consulting data.
    plans = []
    for reverse in (False, True):
        for stop in (False, True):
            planner = Planner(interrupt=stop, reuse=True, reverse=reverse)
            plans.append([[q["inputs"] for q in planner.run(t.rows, lambda _: "unspecified")["log"]]
                          for t in trials])
    write_new(dest/"plans.json", wire(dict(full=plans[0], stopped=plans[1],
                                           reversed_full=plans[2], reversed_stopped=plans[3])))
    snapshot = dict(revision=revision, python=sys.version, sources=hashes, interfaces=interfaces,
                    shuffle_seeds=list(range(shuffles)),
                    trials=[t.identify() for t in trials], plans=digest((dest/"plans.json").read_bytes()))
    write_new(dest/"freeze.json", wire(snapshot))
    return plans


def verify(dest):
    data = json.loads((dest/"freeze.json").read_text(encoding="utf8"))
    if digest((dest/"plans.json").read_bytes()) != data["plans"]:
        raise ValueError("changed plans")
    for path, h in data["sources"].items():
        if digest((ROOT/path).read_bytes()) != h:
            raise ValueError("source changed during run")


def evidence(paths, interfaces):
    """Prepare indexed, three-way local lookups outside of the timed region."""
    from ..gaps.audit import opportunities
    tables = {}
    for path in paths:
        source = path.read_text(encoding="utf8")
        name, laws = ac.parse(source)
        mapping = interfaces[name]
        observed = {search.key(x) for x, _ in ac.combine(laws)[1]}
        declared = opportunities(source)
        rows, _, _ = anonymize(laws)
        for j, group in enumerate(search.layouts(rows)):
            table = {}
            for x in search.grid(search.axes_of(group)):
                k = search.key(restore(x, mapping["names"], mapping["tags"]))
                table[search.key(x)] = ("observed" if k in observed else
                                        "excluded" if k in declared else "unspecified")
            tables[name, j] = table
    return tables


def batch(trials, tables, stop, reuse, reverse=False):
    start = time.process_time_ns()
    planner = Planner(interrupt=stop, reuse=reuse, reverse=reverse)
    outcomes = []
    for t in trials:
        table = tables[t.name, t.layout]
        outcomes.append(planner.run(t.rows, lambda x: table[search.key(x)]))
    return outcomes, (time.process_time_ns()-start)/1e6


def tally(outcomes):
    counts = Counter()
    for r in outcomes:
        log = r["log"]
        counts.update(r["work"])
        counts.update(trials=1, triggers=int(bool(r["trigger"])), abstained=int(not log),
                      first=int(bool(log) and log[0]["response"] == "observed"),
                      recovered=sum(q["response"] == "observed" for q in log))
    return dict(counts)


def check(trials, tables, runs, plans):
    rows = []
    for i, t in enumerate(trials):
        table = tables[t.name, t.layout]
        shown = {search.key(r["inputs"]) for r in t.rows}
        positive = {k for k in table if table[k] == "observed"}-shown
        rejected = {k for k in table if table[k] == "excluded"}
        if any(table[k] != "observed" for k in shown) or len(positive) != int(t.removed is not None):
            raise ValueError("input binding changed")
        family = t.family
        if family == "control":
            family = "false" if runs[0][i]["log"] else "no_guard"
        if family == "mixed" and "unspecified" in table.values():
            family = "mixed_unknown"
        row = dict(study=t.name, family=family, removed=t.removed, excluded=len(rejected))
        for label, output, script in zip(("full","stop","reverse_full","reverse_stop"), runs, plans, strict=True):
            result = output[i]
            log = result["log"]
            actual = [q["inputs"] for q in log]
            if actual != script[i][:len(actual)]:
                raise ValueError("unplanned query")
            accepted = {search.key(q["inputs"]) for q in log if q["response"] == "observed"}
            if accepted & rejected or not accepted <= positive:
                raise ValueError("incorrect restoration")
            if any(search.key(x) in shown for x in actual):
                raise ValueError("repeated a known case")
            if accepted and accepted != positive:
                raise ValueError("incomplete restoration")
            if result["trigger"]:
                verify_disagreement(t, result)
            row[label] = result
        rows.append(row)
    return rows


def verify_disagreement(t, result):
    """Re-evaluate the actual AC expression, independently of the stored mask."""
    from prism.ac import syntax
    trigger = result["trigger"]
    guard = syntax._expr(trigger["rule"])
    visible = {search.key(r["inputs"]) for r in t.rows}
    test = result["log"][0]["inputs"]
    differences = []
    for x in search.grid(search.axes_of(t.rows)):
        accept = syntax._value(guard, x)
        known = search.key(x) in visible
        if known and not accept:
            raise ValueError("guard breaks a visible case")
        if accept != (known or trigger["alternative"] == "true"):
            differences.append(x)
    if differences != [test]:
        raise ValueError("the query did not isolate the disagreement")


def compare(rows):
    summaries = {}
    for family in sorted({r["family"] for r in rows} | {"all", "prior"}):
        subset = [r for r in rows if family in ("all", r["family"]) or
                  (family == "prior" and r["family"] not in {"no_guard", "complete"})]
        summaries[family] = {label: tally([r[label] for r in subset])
                             for label in ("full", "stop", "reverse_full", "reverse_stop")}
    return summaries


def benchmark(trials, tables, repeats, reuse=True):
    samples = []
    counts = {}
    for repeat in range(repeats):
        pair = {}
        for stop in ((False, True) if repeat%2 == 0 else (True, False)):
            results, ms = batch(trials, tables, stop, reuse=reuse)
            label = "stop" if stop else "full"
            pair[label] = ms
            current = tally(results)
            if counts.setdefault(label, current) != current:
                raise ValueError("benchmark changed behavior")
        samples.append(pair)
    median = {k: statistics.median(s[k] for s in samples) for k in ("full","stop")}
    return dict(cpu_ms=median, saved=1-median["stop"]/median["full"], samples=samples,
                counts=counts, reuse=reuse)


def shuffle_test(mixed, tables, seeds):
    """Shuffle complete candidate streams, outside the CPU benchmark."""
    planner = Planner(interrupt=False, reuse=True)
    for t in mixed:
        planner.run(t.rows, lambda _: "unspecified", budget=1)
    ordered = [(space, list(space.prefix)) for space in planner.spaces.values()]
    planner.interrupt = True
    data = []
    for seed in seeds:
        rng = random.Random(seed)
        for space, stream in ordered:
            space.prefix = list(stream)
            rng.shuffle(space.prefix)
        results = []
        for t in mixed:
            table = tables[t.name, t.layout]
            decision = planner.run(t.rows, lambda x: table[search.key(x)])
            results.append(decision)
        data.append(dict(seed=seed, **tally(results)))
    return data


def run(dest, repeats=9, shuffles=100, cold=False):
    paths = TRAIN+PROBES
    trials, interfaces = corpus(paths)
    plans = freeze(dest, paths, trials, interfaces, shuffles)
    verify(dest)
    tables = evidence(paths, interfaces)
    runs = [batch(trials, tables, stop, True, reverse)[0] for reverse in (False, True)
            for stop in (False, True)]
    rows = check(trials, tables, runs, plans)
    counts = compare(rows)
    active = [t for t, r in zip(trials, rows, strict=True)
              if r["family"] not in {"complete", "no_guard"}]
    false = [t for t, r in zip(trials, rows, strict=True) if r["family"] == "false"]
    mixed = [t for t, r in zip(trials, rows, strict=True) if r["family"] == "mixed"]
    times = {label: benchmark(cases, tables, repeats) for label, cases in
             (("false", false), ("prior", active), ("all", trials))}
    if cold:
        times["uncached"] = benchmark(active, tables, 1, reuse=False)
    stress = shuffle_test(mixed, tables, range(shuffles))
    report = dict(counts=counts, times=times, shuffles=stress)
    verify(dest)
    write_new(dest/"traces.json", wire(rows))
    write_new(dest/"results.json", wire(report))
    return report


if __name__ == "__main__":
    root = run_dir(PRIVATE, "stopping")
    print(root, flush=True)
    report = run(root, cold="--cold" in sys.argv)
    for label, stats in report["times"].items():
        print(label, stats["cpu_ms"], stats["saved"])
