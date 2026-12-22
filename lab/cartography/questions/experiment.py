"""Blind question generation, commitment, then local answers from frozen AC."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys

from prism import ac
from .. import PRIVATE, ROOT, digest, run_dir, write_new
from ..extensions.experiment import TRAIN, PROBES
from ..gaps import search
from ..gaps.experiment import anonymize, bind, guarded_ac, restore, verify_proposal, wire
from ..seven.experiment import literal
from . import ask

HERE = Path(__file__).resolve().parent


def tasks(group):
    """Reconstruct the previous leave-one-out controls from scratch."""
    original = ask.plan(group)
    if original and not original["guard"]:
        return
    if original:
        yield "original", None, group
    levels = search.axes_of(group)
    for i in range(len(group)):
        visible = group[:i]+group[i+1:]
        if visible and search.axes_of(visible) == levels:
            yield "mixed" if original else "control", i, visible


def freeze(dest, paths):
    files = [*paths, *HERE.glob("*.py"), HERE/"replay.html", HERE.parent/"__init__.py",
             *(HERE.parent/"gaps").glob("*.py"), *(HERE.parent/"seven").glob("*.py"),
             *Path(ac.__file__).parent.glob("*.py"), HERE.parent/"extensions"/"experiment.py"]
    rev = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                         capture_output=True, check=True).stdout.strip()
    fingerprint = {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in files}
    plans, interfaces, counts = [], {}, Counter()
    for path in paths:
        rows, names, tags = anonymize(ac.parse(path.read_text(encoding="utf8"))[1])
        interfaces[path.stem] = dict(names=names, tags=tags, rows=digest(wire(rows).encode()))
        for j, group in enumerate(search.layouts(rows)):
            for kind, removed, visible in tasks(group):
                counts[kind] += 1
                plan = ask.plan(visible)
                if kind == "control" and plan["guard"] is None:
                    continue
                if kind != "mixed":
                    plan = ask.plan(visible, probe_model=True)
                plans.append(dict(study=path.stem, layout=j, kind=kind, removed=removed,
                                  visible_hash=digest(wire(visible).encode()), plan=plan))
    write_new(dest/"questions.json", wire(plans))
    write_new(dest/"freeze.json", wire(dict(revision=rev, python=sys.version, sources=fingerprint,
              questions=digest((dest/"questions.json").read_bytes()), interfaces=interfaces,
              counts=dict(counts), criteria=[str(p.relative_to(ROOT)) for p in paths])))


def verify(dest):
    meta = json.loads((dest/"freeze.json").read_text(encoding="utf8"))
    if digest((dest/"questions.json").read_bytes()) != meta["questions"]:
        raise ValueError("questions changed after freeze")
    for path, fingerprint in meta["sources"].items():
        if digest((ROOT/path).read_bytes()) != fingerprint:
            raise ValueError("source changed after freeze")
    return meta


def answers(meta):
    from ..gaps.audit import opportunities
    for relative in meta["criteria"]:
        source = (ROOT/relative).read_text(encoding="utf8")
        name, laws = ac.parse(source)
        rows, names, tags = anonymize(laws)
        if meta["interfaces"][name] != dict(names=names, tags=tags, rows=digest(wire(rows).encode())):
            raise ValueError("table or bindings changed")
        cases = {search.key(x): y for x, y in ac.combine(laws)[1]}
        yield name, (names, tags, search.layouts(rows), cases, opportunities(source))


def witness_ac(trial, x, y):
    lines = [f"law question_{trial}"]
    lines.extend(f"    given {k} = {literal(v)}" for k, v in x.items())
    lines.extend(f"    expect {k} = {literal(v)}" for k, v in y.items())
    return "\n".join(lines)


def twin(item, visible, names, tags, question, dest):
    """Make the best-fitting false guard real while keeping every visible row."""
    plan = item["plan"]
    model = plan["model"]
    formulas = dict(model["formulas"])
    for target, options in model["links"].items():
        field, op, bound = options[0]
        formulas[target] = f"({formulas[field]}) {op} {bound}"
    if sorted(formulas) != model["outputs"]:
        return None
    guess = dict(guards=[plan["guard"]], axes=search.axes_of(visible), formulas=formulas)
    text = guarded_ac(item["study"], guess, names, tags)
    text = "# Synthetic control with an intentional exclusion.\n"+text
    verify_proposal(text, visible, names, tags)
    from ..gaps.audit import opportunities
    if search.key(question) not in opportunities(text):
        raise ValueError("the twin never declared this input")
    # Layouts may use different slot numbers in a standalone AC file. Compare
    # the two tables after rebinding to the original opaque slots.
    _, cases = ac.combine(ac.parse(text)[1])
    inv = {name: k for k, name in names.items()}
    def opaque(record):
        return {inv[k]: v for k, v in record.items()}
    repeated = ask.plan([dict(inputs=opaque(x), expected=opaque(y)) for x, y in cases],
                        probe_model=True)
    if wire(repeated) != wire(plan):
        raise ValueError("same evidence led to different questions")
    accepted = {search.key(x) for x, _ in cases}
    def evidence(point):
        return "observed" if search.key(restore(point, names, tags)) in accepted else "excluded"
    if ask.interview(repeated, evidence, 1)["refuted"]:
        raise ValueError("refuted an explicit exclusion in the twin")
    filename = f"twins/{item['study']}-{item['removed']}.ac"
    write_new(dest/filename, text)
    return filename


def score(item, source, dest):
    names, tags, layouts, cases, declared = source
    group = layouts[item["layout"]]
    visible = [r for i, r in enumerate(group) if i != item["removed"]]
    if digest(wire(visible).encode()) != item["visible_hash"]:
        raise ValueError("different evidence at audit")
    plan = item["plan"]
    def rename(record):
        return restore(record, names, tags)
    def status(x):
        k = search.key(rename(x))
        if k in cases:
            return "observed"
        return "excluded" if k in declared else "unspecified"

    decision = ask.interview(plan, status, budget=2)
    first = decision["log"][0]
    x, reply = first["inputs"], first["response"]
    log = [dict(inputs=rename(p["inputs"]), response=p["response"]) for p in decision["log"]]
    points = plan["questions"]
    # Only now does the scorer inspect the full key, including unqueried gaps.
    shown = {search.key(row["inputs"]) for row in visible}
    missing = {search.key(p) for p in search.grid(search.axes_of(visible))} - shown
    if missing != {search.key(q["inputs"]) for q in points}:
        raise ValueError("question omitted a missing input")
    statuses = [status(q["inputs"]) for q in points]
    excluded = {search.key(q["inputs"]) for q, s in zip(points, statuses) if s == "excluded"}
    retained = excluded.intersection(search.key(p) for p in decision["remaining"])
    if excluded != retained:
        raise ValueError("a protected exclusion was lost")
    result = dict(study=item["study"], kind=item["kind"], guard=bind(plan["guard"], names)
                  if plan["guard"] else None, gaps=len(points), excluded=len(excluded),
                  retained=len(retained), unspecified=statuses.count("unspecified"),
                  inputs=rename(x), response=reply, refuted=reply == "observed",
                  refuted_by_two=decision["refuted"], log=log,
                  nearest=status(plan["nearest"]), alternatives=len(plan["alternatives"]),
                  votes=points[0]["admits"], rank=statuses.index("observed")+1
                  if "observed" in statuses else None)
    if decision["refuted"]:
        witness = log[-1]["inputs"]
        y = cases[search.key(witness)]
        result["expected"] = y
        # Restoring the witness must reproduce exactly the original typed table.
        new = {search.key(rename(r["inputs"])): rename(r["expected"]) for r in visible}
        new[search.key(witness)] = y
        if len(new) != len(group) or any(wire(new[search.key(rename(r["inputs"]))]) !=
                                         wire(rename(r["expected"])) for r in group):
            raise ValueError("failed to restore the original observations")
    if "model" in plan:
        result["predicted"] = rename(points[0]["prediction"])
        result["computable"] = all(q["complete"] for q in points)
        c = plan["costs"]
        result["costs"] = c
        result["flag"] = result["computable"] and c["indices"] < c["predicate"]
        result["linked"] = rename(points[0]["linked"])
        result["linked_flag"] = (all(q["linked_complete"] for q in points)
                                 and c["indices"] < c["predicate"])
        if reply == "observed":
            result["exact"] = wire(result["expected"]) == wire(result["predicted"])
            result["linked_exact"] = wire(result["expected"]) == wire(result["linked"])
    if item["kind"] == "control":
        result["twin"] = twin(item, visible, names, tags, result["inputs"], dest)
    return result


def summarize(rows):
    return dict(trials=len(rows), refuted=sum(r["refuted"] for r in rows),
                refuted_by_two=sum(r["refuted_by_two"] for r in rows),
                lookups=sum(len(r["log"]) for r in rows),
                excluded=sum(r["excluded"] for r in rows), retained=sum(r["retained"] for r in rows),
                unknown=sum(r["unspecified"] for r in rows),
                nearest=sum(r["nearest"] == "observed" for r in rows),
                uniform=sum(1/r["gaps"] for r in rows if r["rank"]),
                computable=sum(r.get("computable", False) for r in rows),
                flags=sum(r.get("flag", False) for r in rows),
                exact=sum(r.get("exact", False) for r in rows),
                linked_flags=sum(r.get("linked_flag", False) for r in rows),
                linked_exact=sum(r.get("linked_exact", False) for r in rows),
                twins=sum(bool(r.get("twin")) for r in rows),
                lost_if_linked=sum(r["excluded"] for r in rows if r.get("linked_flag")),
                lost_if_computable=sum(r["excluded"] for r in rows if r.get("computable")),
                lost_if_flagged=sum(r["excluded"] for r in rows if r.get("flag")),
                budget={b: sum(0 < (r["rank"] or 0) <= b for r in rows) for b in (1, 2, 3, 5, 10)})


def audit(dest):
    meta = verify(dest)
    sources = dict(answers(meta))
    questions = ac.decode((dest/"questions.json").read_text(encoding="utf8"))
    (dest/"twins").mkdir(mode=0o700)
    rows = [score(item, sources[item["study"]], dest) for item in questions]
    witnesses, groups = defaultdict(list), defaultdict(list)
    for i, row in enumerate(rows):
        kind, name = row["kind"], row["study"]
        if kind == "mixed" and row["unspecified"]:
            kind = "mixed_unknown"
        groups[kind].append(row)
        if kind == "control" and row["refuted"]:
            witnesses[name].append(witness_ac(i, row["inputs"], row["expected"]))
    out = dest/"witnesses"
    out.mkdir(mode=0o700)
    for name, laws in witnesses.items():
        text = "\n\n".join([f"domain {name}", *laws])+"\n"
        _, restored = ac.combine(ac.parse(text)[1])
        cases = sources[name][3]
        if len(restored) != len(laws) or any(wire(cases[search.key(x)]) != wire(y) for x, y in restored):
            raise ValueError("witnesses do not match the original AC")
        write_new(out/(name+".ac"), text)
    summary = {}
    for group, cases in groups.items():
        names = sorted({c["study"] for c in cases})
        summary[group] = dict(total=summarize(cases), studies={
            n: summarize([c for c in cases if c["study"] == n]) for n in names})
    report = dict(counts=meta["counts"], summary=summary, decisions=rows)
    verify(dest)
    write_new(dest/"results.json", wire(report))
    return report


def run(dest):
    freeze(dest, TRAIN+PROBES)
    from .report import write
    results = audit(dest)
    write(dest, results)
    return results


if __name__ == "__main__":
    root = run_dir(PRIVATE, "questions")
    print(root, flush=True)
    report = run(root)
    print(report["counts"])
    for kind, stats in report["summary"].items():
        print(kind, stats["total"])
