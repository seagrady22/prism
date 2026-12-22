"""Compare H-16 and the extended release vectors against measured Python paths.

Run from the Prism checkout with python -B lab/continuation_paths.py.
The worker sees only a temporary copy of a pinned Prism revision and synthetic data.
"""
from __future__ import annotations

from collections import defaultdict
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REVISIONS = ("7b3bc398687bbb1a33b20a44950e4ff5aa75061c", "7c02bc34558317825a0c8ba47ca4cc3d6f906f7f")
POOL = ("prism/furnace.py", "prism/skeleton.py", "prism/skeleton_types.py")


def replay():
    root = Path.cwd()
    sys.path.insert(0, str(root))
    from prism.furnace import _slice_monolith_span
    assert Path(_slice_monolith_span.__code__.co_filename).resolve() == root / "prism/furnace.py"
    from prism.skeleton import estimate_tokens  # warm imports outside the recorded span
    del estimate_tokens
    prefix = str(root / "prism") + "/"
    records = []
    for case in json.load(sys.stdin):
        kwargs = dict(case["kwargs"])
        for key in case["sets"]:
            kwargs[key] = set(kwargs[key])
        events = []

        def observe(frame, event, arg):
            code = frame.f_code
            if not code.co_filename.startswith(prefix):
                return None
            if event in ("call", "return", "line"):
                symbol = getattr(code, "co_qualname", code.co_name)
                events.append((event, code.co_filename[len(prefix):], symbol, frame.f_lineno))
            return observe

        try:
            sys.settrace(observe)
            result = _slice_monolith_span(**kwargs)
        finally:
            sys.settrace(None)
        actual = json.loads(json.dumps([result[i] for i in case["select"]]))
        records.append(dict(goal=case["goal"], events=events, actual=actual, ok=actual == case["expect"]))
    json.dump(records, sys.stdout)


def merged_paths(words):
    """Share identical remaining suffix languages. Count distinct words, not terminal nodes."""
    children = [{}]
    ends = set()
    for word in words:
        state = 0
        for token in word:
            if token not in children[state]:
                children[state][token] = len(children)
                children.append({})
            state = children[state][token]
        ends.add(state)
    classes = {}
    states = {}
    counts = {}
    for i in reversed(range(len(children))):
        arcs = tuple(sorted((token, states[j]) for token, j in children[i].items()))
        key = (i in ends, arcs)
        state = states[i] = classes.setdefault(key, len(classes))
        counts[state] = int(i in ends) + sum(counts[j] for _, j in arcs)
    count = counts[states[0]]
    # Independently replay all words. Inclusion plus equal cardinality proves
    # the compressed representation accepts exactly this finite language.
    transitions = {q: (end, dict(arcs)) for (end, arcs), q in classes.items()}
    for word in words:
        q = states[0]
        for token in word:
            q = transitions[q][1][token]
        assert transitions[q][0]
    assert count == len(set(words))
    return dict(paths=count, prefix_states=len(children), shared_states=len(classes))


def report(records):
    accepted = [r for r in records if r["ok"]]
    calls = lambda r: tuple((e, f, s) for e, f, s, _ in r["events"] if e != "line")
    lines = lambda r: tuple(tuple(t) for t in r["events"])
    grouped = defaultdict(set)
    with_output = defaultdict(set)
    for r in records:
        grouped[calls(r)].add(r["ok"])
        with_output[(calls(r), json.dumps(r["actual"]))].add(r["ok"])
    by_output = defaultdict(set)
    for r in accepted:
        by_output[json.dumps(r["actual"])].add(lines(r))
    bound = [(("case", r["goal"]),) + lines(r) + (("output", json.dumps(r["actual"])),)
             for r in accepted]
    return {
        "cases": len(records), "accepted": len(accepted), "distinct_accepted_outputs": len(by_output),
        "accepted_paths_per_output": {k: len(v) for k, v in sorted(by_output.items())},
        "bound_acceptances": merged_paths(bound),
        "mixed_example": next(([(r["goal"], r["ok"]) for r in records if calls(r)==key]
                               for key, verdict in grouped.items() if len(verdict)>1), []),
        "accepted_call_return": merged_paths([calls(r) for r in accepted]),
        "accepted_including_lines": merged_paths([lines(r) for r in accepted]),
        "all_call_return": len(grouped), "mixed_pass_fail_call_groups": sum(len(v) > 1 for v in grouped.values()),
        "mixed_pass_fail_calls_and_results": sum(len(v) > 1 for v in with_output.values()),
        "failed_goals": [r["goal"] for r in records if not r["ok"]],
        "all_including_lines": len({lines(r) for r in records}),
        "mixed_pass_fail_line_groups": len({lines(r) for r in records if not r["ok"]} &
                                           {lines(r) for r in accepted}),
    }


def compression(sources):
    from prism.llm_anatomy import measure_compression_density
    metrics = measure_compression_density(sources, hydrate_sample_n=12)
    return {k: metrics[k] for k in ("files_parsed", "raw_file_tokens", "stub_skeleton_tokens",
            "addr_skeleton_tokens", "multiband_compressed_tokens", "hydration_checked",
            "hydration_exact_matches")}


def experiment():
    sys.path.insert(0, str(ROOT))
    from lab.cartography import history, release_vector
    cases = history.cases()
    reports = {"python": sys.version.split()[0]}
    for revision in REVISIONS:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            history.materialize(revision, base)
            run = subprocess.run([sys.executable, "-IB", str(Path(__file__).resolve()), "--worker"],
                                 cwd=base, text=True, input=json.dumps(cases), capture_output=True)
            if run.returncode:
                raise RuntimeError(run.stderr)
            records = json.loads(run.stdout)
            observations = {r["goal"]: dict(expected=release_vector.wire(case["expect"]),
                                             actual=release_vector.wire(r["actual"]),
                                             status="pass" if r["ok"] else "fail")
                            for case, r in zip(cases, records, strict=True)}
            vector = release_vector.compact_results(cases, observations)
            assert release_vector.restore_results(cases, vector) == observations
            reverse = subprocess.run([sys.executable, "-IB", str(Path(__file__).resolve()), "--worker"],
                                     cwd=base, text=True, input=json.dumps(cases[::-1]), capture_output=True,
                                     check=True, timeout=30)
            if json.loads(reverse.stdout)[::-1] != records:
                raise ValueError("Trace or observation changed under reversed replay")
            reports[revision] = {
                "reverse_replay_identical": True,
                "H16": report([r for case, r in zip(cases, records) if case["split"] == "H-16"]),
                "extended": report(records),
                "vector": vector,
                "source": compression({p: (base/p).read_text() for p in POOL}),
            }
    with (ROOT/"notes/16-outcomes.csv").open() as f:
        rows = list(csv.DictReader(f))
    for name in ("load_quantity", "source_excerpt"):
        profiles = [r for r in rows if r["use_case"] == name and r["model"] == "spans"]
        reports[name] = dict(selections=sum(int(r["selections"]) for r in profiles),
                             outcome_vectors=len({r["outcomes"] for r in profiles}),
                             survivors=sum(int(r["selections"]) for r in profiles if "F" not in r["outcomes"]))
    return reports


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        replay()
    else:
        print(json.dumps(experiment(), indent=2))
