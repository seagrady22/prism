"""Observe local programs first. Then compare with separately sourced reference data."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
import json
import math
from pathlib import Path
import re
import shutil
import sys
import tempfile

from prism.skeleton import extract_skeleton

from . import PRIVATE, ROOT, digest, encode, run_dir, run_program, write_new
from .cases import PROBLEMS, controls, references, source_map
from .dictionary import infer, validate
from .growth import grow
from .lessons import collect, narrow, previous
from .rhythm import run as grow_rhythm

FORMS = {"Python": "forms.py", "JavaScript": "forms.js", "C": "forms.c"}
CARTOGRAPHY = ROOT.parent / "cartography-of-computation" / "src"


def interfaces():
    """Identify actual source spans and align each lexicon by the declared observable."""
    records = {}
    for idx, (language, filename) in enumerate(FORMS.items()):
        text = Path(__file__).with_name(filename).read_text(encoding="utf8")
        lines = text.splitlines(keepends=True)
        events = {e.event_id: e for e in extract_skeleton(text, filename) if e.kind == "func"}
        for key, (domain, meaning, names) in PROBLEMS.items():
            fun = names[idx]
            event = events[f"{filename}::{fun}"]
            body = "".join(lines[event.start_line - 1:event.end_line])
            terms = re.findall(r"[A-Za-z_]\w*", body)
            entry = records.setdefault(key, {"domain": domain, "contract": meaning, "bindings": {}})
            entry["bindings"][language] = {
                "symbol": fun, "interface": event.signature, "path": filename,
                "lines": [event.start_line, event.end_line], "bytes": len(body.encode()),
                "terms": sorted(set(terms)), "sha256": digest(body.encode()),
            }
    return records


def measure(commands, cases, bindings):
    observations = {}
    for lang, cmd in commands.items():
        lines = []
        for row in cases:
            symbol = bindings[row.problem]["bindings"][lang]["symbol"]
            lines.append(" ".join(map(str, (symbol, *row.args))))
        values = run_program(cmd, "\n".join(lines) + "\n").splitlines()
        if len(values) != len(cases):
            raise ValueError(f"{lang} returned {len(values)} observations for {len(cases)} cases")
        seen = [json.loads(x) for x in values]
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in seen):
            raise ValueError(f"{lang} returned a non-finite or non-numeric result")
        observations[lang] = seen
    rows = []
    for i, row in enumerate(cases):
        actual = {lang: values[i] for lang, values in observations.items()}
        # Compare decimal wire values. Mixed float/int subtraction rounds large
        # integers before subtracting and can label the same observation differently.
        errors = {k: abs(Decimal(str(v)) - Decimal(str(row.expected))) for k, v in actual.items()}
        failed = [k for k, err in errors.items() if err > Decimal(str(row.tolerance))]
        rows.append(row.row() | {"actual": actual, "failed": failed,
                                 "absolute_error": {k: str(err) for k, err in errors.items()}})
    return rows


def align(rows):
    """Infer offsets for integer-valued sequences using small cases, lock before replay."""
    sequences = {}
    for row in rows:
        if row["problem"] in ("fib", "rhythm"):
            for language, value in row["actual"].items():
                sequences.setdefault((row["problem"], language), {})[row["args"][0]] = value
    scores = []
    for lang in FORMS:
        a, b = sequences.get(("fib", lang), {}), sequences.get(("rhythm", lang), {})
        for shift in range(-2, 3):
            common = sorted(i for i in b if i + shift in a)
            bad = [i for i in common if a[i + shift] != b[i]]
            scores.append({"language": lang, "offset": shift, "comparisons": len(common),
                           "first_difference": bad[0] if bad else None,
                           "consistent": len(common) >= 3 and not bad})
    return scores


def summarize(rows):
    result = {}
    for key in PROBLEMS:
        group = [row for row in rows if row["problem"] == key]
        distinct = {tuple(r["args"]) for r in group}
        result[key] = {
            "cases": len(group), "distinct_inputs": len(distinct),
            "failures": dict(Counter(lang for row in group for lang in row["failed"])),
            "first_mismatch": next((r for r in group if r["failed"]), None),
        }
    return result


def table(data, reference, controls_map, tests, reference_map):
    lines = ["# Scientific language atlas", "",
             "Each row connects three interfaces to one observable. Counts are cases, not independent discoveries.",
             "", "| Domain and contract | Python | JavaScript | C | Anchors | Archive rows | Distinct archive inputs | Failed observations |",
             "|---|---|---|---|---:|---:|---:|---:|"]
    for key, entry in data.items():
        names = " | ".join("\u0060" + b["symbol"] + "\u0060" for b in entry["bindings"].values())
        c, t = controls_map[key], reference[key]
        failures = sum(c["failures"].values()) + sum(t["failures"].values())
        lines.append(f"| {entry['domain']} · {entry['contract']} | {names} | {c['cases']} | "
                     f"{t['cases']} | {t['distinct_inputs']} | {failures} |")
    lines += ["", "## Rhythm and number theory", "",
              "Candidate offsets range from −2 to +2. Each needs three overlapping inputs and no mismatch.",
              "", "| Language | Surviving offset on anchors | Archive comparisons | First counterexample |",
              "|---|---:|---:|---|"]
    for t, r in zip(tests, reference_map, strict=True):
        if t["consistent"]:
            lines.append(f"| {t['language']} | {t['offset']:+d} | {r['comparisons']} | "
                         f"{r['first_difference'] if r['first_difference'] is not None else 'none observed'} |")
    lines += ["", "Pitch uses inverse-generated controls only. The two sequence rows share the same OEIS series.",
              "CODATA pairs are internally related. JPL distances use a rounding allowance. "
              "Chemical counts use a second notation in the same record. The archives are retrospective checks.",
              "A missing archive or an empty comparison supplies no evidence. See observations.json for every discrepancy."]
    return "\n".join(lines) + "\n"


def run(parent=PRIVATE, studies=ROOT / ".prism_hub" / "studies", cartography=CARTOGRAPHY):
    cc, node = shutil.which("cc"), shutil.which("node")
    if not (cc and node):
        raise RuntimeError("Cartography requires a C compiler (cc) and Node.js (node)")
    root = run_dir(parent, "science")
    previous_run, regressions = previous(parent)
    bindings = interfaces()
    original = source_map(cartography / "data" / "pairings.ts")
    write_new(root / "cartography.json", encode(original))
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        # Execute only the project's own fixed programs, never text from a dataset.
        for name in FORMS.values():
            shutil.copyfile(Path(__file__).with_name(name), root / name)
        executable = Path(tmp) / "forms"
        run_program([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                     str(root / "forms.c"), "-lm", "-o", str(executable)], "")
        commands = {"Python": [sys.executable, "-I", "-B", str(root / "forms.py")],
                    "JavaScript": [node, str(root / "forms.js")], "C": [str(executable)]}
        anchors = measure(commands, list(controls()), bindings)
        replay = measure(commands, regressions, bindings) if regressions else []
        lock = {"problems": bindings, "anchors": anchors, "alignment": align(anchors),
                "previous_run": previous_run, "regressions": replay,
                "alternatives": narrow(anchors),
                "searched": infer(commands, bindings, run_program),
                "programs": {n: digest((root / n).read_bytes()) for n in FORMS.values()}}
        write_new(root / "frozen.json", encode(lock))
        checked = validate(commands, bindings, run_program, lock["searched"])
        patterns = grow_rhythm(root, commands)
        sources = {}
        data = list(references(studies, sources))
        rows = measure(commands, data, bindings) if data else []
    report = {"frozen_sha256": digest((root / "frozen.json").read_bytes()),
              "dictionary": checked, "sources": sources, "summary": summarize(rows), "alignment": align(rows), "rows": rows}
    write_new(root / "observations.json", encode(report))
    learned = narrow(rows, lock["alternatives"])
    examples = {encode(r.row()): r.row() for r in regressions}
    for example in collect(learned):
        examples[encode(example)] = example
    write_new(root / "lessons.json", encode({"after_archive": learned, "regressions": list(examples.values())}))
    growth = grow(root, cc, node)
    progress = ["", "## Learning a binding from synthetic H-16 cases", "",
                "All three generated languages are checked against the rule interpreter. "
                "Each version retains earlier constraints. The first surviving rule breaks ties.",
                "", "| Release | Programs consistent with evidence | H-16 | Changed inputs | Reserved |",
                "|---|---:|---:|---:|---:|"]
    for name, version in growth["versions"].items():
        scores = [f"{len(suite) - len(version['failures'][key])}/{len(suite)}"
                  for key, suite in growth["cases"].items()]
        progress.append(f"| {name} | {version['survivors']:,} | " + " | ".join(scores) + " |")
    progress += ["", "v0 observes a number. v1 adds its basis. v2 covers the original grid. "
                 "v3 varies contractual defaults and the cap. The reserve uses a third set of values. "
                 "Counts describe the declared grammar only. See growth.json for every decision."]
    progress += ["", "## Which observations ruled out alternatives?", "",
                 f"Replayed {len(replay)} earlier examples with {sum(len(r['failed']) for r in replay)} "
                 f"failed observations. Saved {len(examples)} distinct examples for the next run.",
                 "Each remaining count sums across the three languages. Zero survivors means the family "
                 "failed. The examples in lessons.json include the first discrepancy for each rule.", "",
                 "| Contract | After controls | After archive | First new counterexample |",
                 "|---|---:|---:|---|"]
    for key, languages in learned.items():
        start = lock["alternatives"][key]
        new = [f"{rule} at {w['case']['key']}" for lang, result in languages.items()
               for rule, w in result["witnesses"].items() if rule in start[lang]["survivors"]]
        a, b = [sum(len(x["survivors"]) for x in group.values()) for group in (start, languages)]
        progress.append(f"| {key} | {a} | {b} | {new[0] if new else 'none observed'} |")
    progress += ["", "## Changing the rhythm vocabulary", "",
                 f"Search over {patterns['candidate_count']} duration sets used lengths 0–6. "
                 f"The first difference occurred at {patterns['first_difference']} beats. "
                 "The challenge uses an exhaustive count through 16 and multiset permutations "
                 f"through 30. {len(patterns['failures'])} languages had discrepancies. "
                 "See rhythm-frozen.json for each decision and rhythm.json for observations."]
    write_new(root / "ATLAS.md", table(bindings, report["summary"], summarize(anchors),
                                       lock["alignment"], report["alignment"]) + "\n".join(progress) + "\n")
    matches = ["# Observed cross-language correspondences", "",
               "For each row compare left(n) to right(n + offset). Search uses six inputs. "
               "The table shows the seven additional inputs used to challenge each surviving relation.",
               "", "| Left | Right | Offset | Additional checks | First counterexample |",
               "|---|---|---:|---:|---|"]
    for r in checked:
        matches.append(f"| {r['left']} | {r['right']} | {r['shift']:+d} | {r['compared']} | "
                       f"{r['first_difference'] or 'none observed'} |")
    write_new(root / "DICTIONARY.md", "\n".join(matches) + "\n")
    return root
