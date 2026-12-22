"""Precommit finite questions, score all admissible answers, and time the run."""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

from prism import ac
from .. import PRIVATE, ROOT, digest, run_dir, write_new
from ..gaps.experiment import anonymize, wire
from ..gaps import search
from . import corpus, plan

HERE = Path(__file__).resolve().parent
MODES = ("scan", "exhaustive", "minimum", "adaptive", "records", "adaptive_records")
LIVE = ("scan", "minimum", "adaptive", "records", "adaptive_records")


def exhaustive(problem):
    """Reference shortest set by increasing size on distinct question columns."""
    options = tuple(plan.columns(problem).values())
    tried = 0
    for size in range(len(options)+1):
        for group in combinations(options, size):
            tried += 1
            tests = sum(group)
            if len({tests & h for h in problem.candidates}) == len(problem.candidates):
                return dict(ask=tests, examined=tried)
    raise AssertionError("no differentiating set")


def freeze(dest, trials, bindings):
    files = [*corpus.PATHS, *HERE.glob("*.py"), *(HERE.parent/"gaps").glob("*.py"),
             *Path(ac.__file__).parent.glob("*.py"), HERE.parent/"__init__.py",
             HERE.parent/"seven"/"experiment.py", HERE.parent/"extensions"/"experiment.py"]
    rev = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                         capture_output=True, check=True).stdout.strip()
    fingerprints = {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in files}
    planner = plan.Planner()
    frozen = []
    for t in trials:
        p = planner.prepare(t.visible)
        fixed = plan.minimum(p)
        tree = plan.adaptive(p)
        frozen.append(dict(study=t.study, omitted=t.hidden, evidence=digest(wire(t.visible).encode()),
                           candidates=p.candidates, gaps=p.gaps, fixed=fixed, adaptive=tree))
    write_new(dest/"plans.json", wire(frozen))
    write_new(dest/"freeze.json", wire(dict(sources=fingerprints, revision=rev,
              python=sys.version, bindings=bindings, plans=digest((dest/"plans.json").read_bytes()))))


def verify(dest):
    snapshot = json.loads((dest/"freeze.json").read_bytes())
    for path, fingerprint in snapshot["sources"].items():
        if digest((ROOT/path).read_bytes()) != fingerprint:
            raise ValueError("source changed")
    if digest((dest/"plans.json").read_bytes()) != snapshot["plans"]:
        raise ValueError("plan changed")
    return snapshot


def evidence():
    """Resolve explicit exclusions separately from undeclared or unknown inputs."""
    from ..gaps.audit import opportunities
    from ..gaps.experiment import restore
    tables = {}
    for path in corpus.PATHS:
        source = path.read_text(encoding="utf8")
        rows, names, tags = anonymize(ac.parse(source)[1])
        observed = {search.key(r["inputs"]): r["expected"] for r in rows}
        declared = opportunities(source)
        table = {}
        for x in search.grid(search.axes_of(rows)):
            if search.key(restore(x, names, tags)) not in declared:
                raise ValueError("unavailable answer in this design")
            table[search.key(x)] = observed.get(search.key(x))
        tables[path.stem] = table
    return tables


def inspect_tree(node, candidates):
    """Verify every branch, including the branches not taken in this trial."""
    if node is None:
        if len(candidates) != 1:
            raise ValueError("ambiguous leaf")
        return 0
    point, no, yes = node
    left = [m for m in candidates if point & m]
    right = [m for m in candidates if not point & m]
    if not left or not right:
        raise ValueError("uninformative question")
    return 1+max(inspect_tree(no, left), inspect_tree(yes, right))


def audit(trials, tables, frozen):
    from .checks import certificate
    planner = plan.Planner()
    decisions = []
    for t, saved in zip(trials, frozen, strict=True):
        if digest(wire(t.visible).encode()) != saved["evidence"]:
            raise ValueError("changed visible inputs")
        p = planner.prepare(t.visible)
        if p.gaps != saved["gaps"] or list(p.candidates) != saved["candidates"]:
            raise ValueError("changed candidates")
        table = tables[t.study]
        def lookup(x):
            return table[search.key(x)]
        reference = exhaustive(p)
        f, a = saved["fixed"], saved["adaptive"]
        optimum = reference["ask"].bit_count()
        if f["ask"].bit_count() != optimum or len({m & f["ask"] for m in p.candidates}) != len(p.candidates):
            raise ValueError("nonminimal or incomplete separating set")
        if inspect_tree(a["tree"], p.candidates) != a["depth"]:
            raise ValueError("wrong depth")
        exact = plan.resolve(p, f, lookup, payloads=True)
        branch = plan.resolve(p, a, lookup, payloads=True)
        oracle = plan.resolve(p, None, lookup, payloads=True)
        for r in (exact, branch):
            if r["excluded"] != oracle["excluded"] or wire(r["values"]) != wire(oracle["values"]):
                raise ValueError("restored table mismatch")
        actual = oracle["excluded"]
        best_policy = certificate(p, actual, False)
        best_records = certificate(p, actual, True)
        if best_policy > branch["questions"].bit_count() or best_records > branch["fetched"].bit_count():
            raise ValueError("invalid lower bound")
        if len(oracle["values"]) != len(t.hidden):
            raise ValueError("invalid labels")
        decisions.append(dict(study=t.study, hidden=len(t.hidden), gaps=p.gaps.bit_count(),
                              excluded=actual.bit_count(), candidates=len(p.candidates),
                              original=actual, fixed=optimum, adaptive=branch["questions"].bit_count(),
                              depth=a["depth"], records=exact["fetched"].bit_count(),
                              adaptive_records=branch["fetched"].bit_count(),
                              best_policy=best_policy, best_records=best_records,
                              adaptive_mask=branch["questions"], forced=f["mandatory"].bit_count(),
                              classes=f["classes"], tested=f["examined"], exhaustive=reference["examined"]))
    return decisions


def batch(trials, oracles, mode, warmed=None):
    planner = warmed or plan.Planner()
    scan = mode == "scan"
    calls = 0
    start = time.process_time_ns()
    for t in trials:
        problem = planner.prepare(t.visible, scan=scan)
        if scan:
            policy = None
        elif mode in ("adaptive", "adaptive_records"):
            policy = plan.adaptive(problem)
        elif mode == "exhaustive":
            policy = exhaustive(problem)
        else:
            policy = plan.minimum(problem)
        result = plan.resolve(problem, policy, oracles[t.study],
                              payloads=mode in ("records", "adaptive_records"))
        calls += result["fetched"].bit_count()
    elapsed = (time.process_time_ns()-start)/1e6
    return elapsed, calls


def benchmark(trials, oracles, repeats, warm=True, modes=MODES):
    times = defaultdict(list)
    calls = {}
    warmed = plan.Planner() if warm else None
    if warmed:
        for t in {t.study:t for t in trials}.values():
            warmed.prepare(t.visible)
    for r in range(repeats):
        for mode in modes[r % len(modes):] + modes[:r % len(modes)]:
            ms, q = batch(trials, oracles, mode, warmed)
            if calls.setdefault(mode, q) != q:
                raise ValueError("question counts changed on replay")
            times[mode].append(ms)
    return dict(cpu_ms={k: statistics.median(v) for k, v in times.items()},
                samples=dict(times), queries=calls, warm=warm)


def summarize(rows, timing, live):
    result = dict(trials=len(rows), timing=timing, live=live)
    for key in ("gaps","hidden","fixed","adaptive","depth","records","adaptive_records",
                "forced","classes","tested","exhaustive","best_policy","best_records"):
        result[key] = sum(r[key] for r in rows)
    for mode, key in zip(MODES, ("gaps","fixed","fixed","adaptive","records","adaptive_records"), strict=True):
        if result[key] != timing["queries"][mode]:
            raise ValueError("the timed plan differs from the audit")
        if mode in LIVE and result[key] != live["queries"][mode]:
            raise ValueError("on-demand query count changed")
    return result


def run(dest, repeats=5, depths=corpus.DEPTHS, samples=32):
    trials, bindings = corpus.trials(depths, samples)
    freeze(dest, trials, bindings)
    verify(dest)
    tables = evidence()
    from .checks import evaluators
    live = evaluators(tables, bindings)
    indices = {name: (lambda x, table=table: table[search.key(x)]) for name,table in tables.items()}
    frozen = json.loads((dest/"plans.json").read_bytes())
    rows = audit(trials, tables, frozen)
    write_new(dest/"decisions.json", wire(rows))
    summary = {}
    for k in depths:
        subset = [t for t in trials if len(t.hidden)==k]
        summary[k] = summarize([r for r in rows if r["hidden"]==k],
                               benchmark(subset, indices, repeats),
                               benchmark(subset, live, repeats, modes=LIVE))
    aggregate = summarize(rows, benchmark(trials, indices, repeats, warm=False),
                          benchmark(trials, live, repeats, warm=False, modes=LIVE))
    verify(dest)
    result = dict(by_depth=summary, aggregate=aggregate)
    write_new(dest/"results.json", wire(result))
    return result


if __name__ == "__main__":
    root = run_dir(PRIVATE, "question-sets")
    print(root, flush=True)
    report = run(root)
    for k, row in [*report["by_depth"].items(), ("all", report["aggregate"])]:
        print(k, row["trials"], row["timing"]["queries"], row["timing"]["cpu_ms"])
