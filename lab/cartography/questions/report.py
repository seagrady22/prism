"""Offline comparison of paired controls and a readable transcript of the queries."""
import json
from pathlib import Path

from .. import write_new
from ..seven.experiment import literal


def describe(values):
    return ", ".join(f"{k} = {literal(v)}" for k, v in sorted(values.items()))


def write(dest, report):
    groups = report["summary"]
    mixed = groups["mixed"]
    original = groups["original"]["total"]
    controls = groups["control"]["total"]
    examples = []
    lines = ["# Questions that challenged the false guards", "",
             f"Prism recovered {controls['refuted']} of {controls['trials']} withheld rows "
             f"and retained {original['retained']} of {original['excluded']} original exclusions. "
             "Each decision required a recorded counterexample. "
             "The empty mixture had no stated outcome.", "",
             "## One missing input", "",
             "Each question asks whether the study requires a result for the given inputs. "
             "An observed result refutes every candidate that excludes that point. The synthetic "
             "copy has identical visible rows and deliberately filters the requested point.", "",
             "| Study | Proposed guard | Question inputs | Recorded result | Synthetic copy |",
             "|---|---|---|---|---|"]
    for row in report["decisions"]:
        if row["kind"] != "control":
            continue
        r = dict(study=row["study"], guard=row["guard"], inputs=describe(row["inputs"]),
                 linked=describe(row["linked"]), expected=describe(row.get("expected", {})),
                 twin=row["twin"])
        examples.append(r)
        lines.append(f"| [{r['study']}](witnesses/{r['study']}.ac) | `{r['guard']}` | "
                     f"`{r['inputs']}` | `{r['expected']}` | [AC]({r['twin']}) |")
    lines += ["", "## One valid input hidden among true exclusions", "",
              "| Study | Trials | Nearest first | Prism first | Within two | Lookups |",
              "|---|---:|---:|---:|---:|---:|"]
    for name, stats in [*mixed["studies"].items(), ("Total", mixed["total"])]:
        lines.append(f"| {name} | {stats['trials']} | {stats['nearest']} | {stats['refuted']} | "
                     f"{stats['refuted_by_two']} | {stats['lookups']} |")
    lines += ["", "## When a second question helped", "",
              "| Study | Excluded first input | Accepted second input | Result |",
              "|---|---|---|---|"]
    for row in report["decisions"]:
        if row["kind"] == "mixed" and row["refuted_by_two"] and not row["refuted"] and not row["unspecified"]:
            first, second = row["log"]
            lines.append(f"| {row['study']} | `{describe(first['inputs'])}` | "
                         f"`{describe(second['inputs'])}` | `{describe(row['expected'])}` |")
    lines += ["", "The [frozen plans](questions.json) preserve the anonymous inputs, competing rules "
              "and predictions. The [audit](results.json) records answers and scores.", ""]
    write_new(dest/"FINDINGS.md", "\n".join(lines))
    payload = json.dumps(dict(examples=examples, mixed=mixed, original=original),
                         separators=(",", ":")).replace("<", r"\u003c")
    template = Path(__file__).with_name("replay.html").read_text(encoding="utf8")
    write_new(dest/"MAP.html", template.replace("__REPORT__", payload))
