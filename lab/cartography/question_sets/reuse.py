"""Reuse plans across isomorphic vote tables without retaining observations."""
import json
from pathlib import Path
import statistics
import sys
import time

from .. import digest, write_new
from ..gaps.experiment import wire
from . import checks, corpus, experiment as exp, plan


class Reuse:
    def __init__(self):
        self.memo = {}
        self.hits = 0

    def policy(self, problem, mode):
        # Each column lists the policies that would exclude the input. Keep the
        # ordering to preserve the exact tie breaks used by the original planner.
        cols = plan.columns(problem)
        key = (mode, len(problem.candidates), tuple(cols))
        points = tuple(cols.values())
        if key not in self.memo:
            if mode == "minimum":
                selected = plan.minimum(problem)["ask"]
                self.memo[key] = tuple(i for i, b in enumerate(points) if selected & b)
                return dict(ask=selected)
            tree = plan.adaptive(problem)["tree"]
            index = {p:i for i, p in enumerate(points)}
            self.memo[key] = remap(index, tree)
            return dict(tree=tree)
        self.hits += 1
        if mode == "minimum":
            return dict(ask=sum(points[i] for i in self.memo[key]))
        return dict(tree=remap(points, self.memo[key]))


def remap(mapping, tree):
    if tree is None:
        return None
    p, left, right = tree
    return mapping[p], remap(mapping, left), remap(mapping, right)


def batch(cases, oracles, mode, warmed, cached):
    planner = warmed or plan.Planner()
    start = time.process_time_ns()
    book = Reuse()
    calls = 0
    for t in cases:
        p = planner.prepare(t.visible, scan=mode=="scan")
        if mode == "scan":
            policy = None
        elif cached:
            policy = book.policy(p, mode)
        else:
            policy = plan.minimum(p) if mode == "minimum" else plan.adaptive(p)
        result = plan.resolve(p, policy, oracles[t.study], payloads=True)
        calls += result["fetched"].bit_count()
    return (time.process_time_ns()-start)/1e6, book.hits, calls


def benchmark(cases, oracles, repeats, warm=True):
    modes = [("scan", False), ("minimum", False), ("minimum", True),
             ("adaptive", False), ("adaptive", True)]
    planner = plan.Planner() if warm else None
    if warm:
        for t in {t.study:t for t in cases}.values():
            planner.prepare(t.visible)
    timings = {}
    for i in range(repeats):
        for mode, cached in modes[i % len(modes):]+modes[:i % len(modes)]:
            ms, hits, count = batch(cases, oracles, mode, planner, cached)
            label = mode+("_reuse" if cached else "")
            entry = timings.setdefault(label, dict(samples=[], hits=hits, calls=count))
            if hits != entry["hits"] or count != entry["calls"]:
                raise ValueError("replay differs")
            entry["samples"].append(ms)
    for entry in timings.values():
        entry["median_ms"] = statistics.median(entry["samples"])
    return timings


def run(dest, repeats=5):
    exp.verify(dest)
    write_new(dest/"reuse-freeze.json", wire(dict(source=digest(Path(__file__).read_bytes()),
              baseline=digest((dest/"freeze.json").read_bytes()))))
    cases, bindings = corpus.trials()
    frozen = json.loads((dest/"plans.json").read_bytes())
    book, planner = Reuse(), plan.Planner()
    for t, row in zip(cases, frozen, strict=True):
        p = planner.prepare(t.visible)
        if (book.policy(p,"minimum")["ask"] != row["fixed"]["ask"] or
                wire(book.policy(p,"adaptive")["tree"]) != wire(row["adaptive"]["tree"])):
            raise ValueError("reused policy differs from frozen plan")
    live = checks.evaluators(exp.evidence(), bindings)
    result = {}
    for k in corpus.DEPTHS:
        result[str(k)] = benchmark([t for t in cases if len(t.hidden)==k], live, repeats)
    result["all"] = benchmark(cases, live, repeats, warm=False)
    write_new(dest/"reuse.json", wire(result))
    return result


if __name__ == "__main__":
    for depth, row in run(Path(sys.argv[1])).items():
        print(depth, {name:round(v["median_ms"], 2) for name,v in row.items()})
