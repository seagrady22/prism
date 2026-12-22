"""Online execution against each constant policy with audit after timing."""
from __future__ import annotations

from collections import Counter
from itertools import islice
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

from .. import PRIVATE, ROOT, digest, run_dir, write_new
from ..gaps.experiment import anonymize
from ..gaps.experiment import wire
from ..question_sets import corpus
from . import policy, stream

HERE = Path(__file__).resolve().parent
METHODS = (*policy.ARMS, "periodic", "online")


def freeze(dest, repeats, block, seed):
    files = [*corpus.PATHS, *HERE.glob("*.py"), HERE.parent/"__init__.py",
             *(HERE.parent/"gaps").glob("*.py"), *(HERE.parent/"seven").glob("*.py"),
             *(HERE.parent/"question_sets").glob("*.py"), *Path(corpus.ac.__file__).parent.glob("*.py"),
             HERE.parent/"extensions"/"experiment.py"]
    bindings = {f.stem:anonymize(corpus.ac.parse(f.read_text(encoding="utf8"))[1])[1]
                for f in corpus.PATHS}
    snapshot = dict(revision=subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                            capture_output=True, check=True).stdout.strip(),
                    python=sys.version, repeats=repeats, block=block, seed=seed, order=METHODS,
                    bindings=bindings, changing=stream.STAGES, second=stream.SECOND,
                    shuffled=stream.shuffled(),
                    sources={str(f.relative_to(ROOT)):digest(f.read_bytes()) for f in files})
    write_new(dest/"freeze.json", wire(snapshot))


def verify(dest):
    snapshot = json.loads((dest/"freeze.json").read_bytes())
    for file, h in snapshot["sources"].items():
        if digest((ROOT/file).read_bytes()) != h:
            raise ValueError("source changed during benchmark")
    return snapshot


def check(req, result, records):
    if result["excluded"] != req.expected:
        raise ValueError("excluded set changed")
    if records and result["values"].keys() != req.missing.keys():
        raise ValueError("missing record")
    for key, values in result["values"].items():
        expected = req.missing[key]
        if (values.keys() != expected.keys() or
                any(v != expected[k] or type(v) != type(expected[k]) for k,v in values.items())):
            raise ValueError("incorrect output or type")


def execute(requests, method, records, block):
    sections = []
    decisions = []
    for start in range(0,len(requests),block):
        group = requests[start:start+block]
        begin = time.process_time_ns()
        if start == 0:
            agent = policy.Engine(method)
        outcomes = [agent.solve(req.visible, req.lookup, records=records, closed=True)
                    for req in group]
        elapsed = (time.process_time_ns()-begin)/1e6
        counts = Counter()
        queries = 0
        for req, (action, answer) in zip(group, outcomes, strict=True):
            check(req, answer, records)
            counts[action] += 1
            decisions.append("SFA"[policy.ARMS.index(action)])
            queries += answer["fetched"].bit_count()
        sections.append(dict(start=start, count=len(group), ms=elapsed, queries=queries, actions=dict(counts)))
    return dict(ms=sum(b["ms"] for b in sections), lookups=sum(b["queries"] for b in sections),
                blocks=sections, sequence="".join(decisions))


def compare(requests, records, repeats, block):
    runs = {m:[] for m in METHODS}
    for rep in range(repeats):
        turn = rep%len(METHODS)
        for method in METHODS[turn:]+METHODS[:turn]:
            runs[method].append(execute(requests, method, records, block))
    times = {m:statistics.median(r["ms"] for r in rows) for m,rows in runs.items()}
    best = min(policy.ARMS, key=times.get)
    return dict(trials=len(requests), cpu=times, best=best, saved=1-times["online"]/times[best],
                versus_scan=1-times["online"]/times["scan"],
                lookups={m:statistics.median(r["lookups"] for r in rows) for m,rows in runs.items()},
                runs=runs)


def run(dest, repeats=10, block=128, seed=41):
    if repeats < 1 or block < 1:
        raise ValueError("positive repeat and block sizes required")
    freeze(dest, repeats, block, seed)
    sources = stream.original()
    sources["changing"] = list(islice(stream.instrument(seed, block), len(stream.STAGES)*block))
    sources["second"] = list(islice(stream.instrument(seed+1, block, stream.SECOND),
                                    len(stream.SECOND)*block))
    stages = stream.shuffled()
    sources["shuffled"] = list(islice(stream.instrument(seed+2, block, stages),
                                      len(stages)*block))
    visible = {k:digest(wire([r.visible for r in v]).encode()) for k,v in sources.items()}
    write_new(dest/"inputs.json", wire(visible))
    results = {}
    for name, requests in sources.items():
        for records in (False, True):
            key = name+("_records" if records else "_guard")
            report = compare(requests, records, repeats, block)
            write_new(dest/(key+".json"), wire(report))
            results[key] = {k:v for k,v in report.items() if k!="runs"}
            print(key,results[key],flush=True)
    verify(dest)
    write_new(dest/"results.json", wire(results))
    return results


if __name__=="__main__":
    dest = run_dir(PRIVATE,"balance")
    print(dest,flush=True)
    run(dest, repeats=int(sys.argv[1]) if len(sys.argv)>1 else 10)
