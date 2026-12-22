"""Post-freeze checks. This module can see the original AC and domain names."""
from collections import Counter
from fractions import Fraction

from prism import ac
from prism.ac import syntax
from .. import ROOT, write_new
from ..extensions import grammar
from ..seven.experiment import literal
from .experiment import bind, restore, wire
from .search import key


def opportunities(source):
    """Expand dimensions and defaults without evaluating filtered output expressions."""
    lines = []
    for line in source.splitlines():
        stmt = line.strip()
        if stmt.startswith("where "):
            continue
        if stmt.startswith("expect "):
            line = line.split("=", 1)[0]+"= true"
        lines.append(line)
    _, rows = ac.combine(ac.parse("\n".join(lines))[1])
    return {key(x) for x, _ in rows}


def common_guard(source):
    """A reference challenge is meaningful only with one common explicit predicate."""
    groups = []
    for line in source.splitlines():
        line = line.strip()
        if line.startswith("law "):
            groups.append([])
        if line.startswith("where "):
            groups[-1].append(line[6:])
    if groups and len(groups[0]) == 1 and all(g == groups[0] for g in groups):
        return groups[0][0]
    return None


def compare_guards(guess, names, tags, reference):
    rules = [bind(r, names) for r in guess["guards"]]
    remaining = list(range(len(rules)))
    checks = []
    for probe in guess["challenges"]:
        x = restore(probe["inputs"], names, tags)
        answer = None
        if reference:
            # Counterfactual predicate only. This never evaluates a physical output.
            answer = syntax._value(syntax._expr(reference), x)
            remaining = [i for i in remaining if probe["votes"][i] == answer]
        checks.append(dict(inputs=x, votes=probe["votes"], predicate_answer=answer))
    return dict(candidates=rules, common_reference=reference, checks=checks,
                consistent=[rules[i] for i in remaining])


def independent(name, x):
    """Alternate finite calculations for the four sparse studies, following ac_science."""
    if name == "motion":
        speed, pos = x["velocity"], x["origin"]
        for _ in range(int(x["time"])):
            after = speed + x["acceleration"]
            pos += (speed+after)/2
            speed = after
        return dict(position=pos, final_velocity=speed)
    if name == "pairs":
        nodes = range(int(x["vertices"]))
        edges = sum(1 for i in nodes for j in nodes if i < j or (x["directed"] and i > j))
        return dict(edges=Fraction(edges))
    if name == "atoms":
        stock = Counter("HHO"*int(x["water"])+"COO"*int(x["carbon_dioxide"])+
                        "HHCO"*6*int(x["glucose"]))
        return dict(carbon=Fraction(stock["C"]), hydrogen=Fraction(stock["H"]),
                    oxygen=Fraction(stock["O"]))
    if name == "pitch":
        note, octave = x["step"], Fraction()
        while note < 0:
            note += 12
            octave -= 1
        while note >= 12:
            note -= 12
            octave += 1
        return dict(pitch_class=note, register=octave)
    return None


def check_completions(name, laws, guess, names, tags, dest):
    """Review additional fields separately. A guarded-out point receives no outputs."""
    if guess["guards"]:
        return {}
    counts, failures = Counter(), []
    lines = ["# Inferred fields checked against a separate finite calculation.",
             "# Proposed additions only. Combine with the original laws to review.", f"domain {name}"]
    holes = {key(x) for x in guess["holes"]}
    for i, prediction in enumerate(guess["additional"]):
        x = restore(prediction["inputs"], names, tags)
        y = restore(prediction["expected"], names, tags)
        expected = independent(name, x)
        if expected is None:
            continue
        if any(k not in expected or type(v) is not type(expected[k]) or v != expected[k]
               for k, v in y.items()):
            failures.append(dict(inputs=x, predicted=y, reference=expected))
            continue
        counts["new_rows" if key(prediction["inputs"]) in holes else "partial_rows"] += 1
        counts["fields"] += len(y)
        lines.extend(["", f"law completion_{i}"])
        lines.extend(f"    given {k} = {literal(v)}" for k, v in x.items())
        lines.extend(f"    expect {k} = {literal(v)}" for k, v in y.items())
    if not counts and not failures:
        return {}
    report = dict(**counts, failures=failures)
    if counts:
        text = "\n".join(lines)+"\n"
        _, added = ac.parse(text)
        original = ac.combine(laws)[1]
        joined = ac.combine([*laws, *added])[1]
        if (len(joined) != len(original)+counts["new_rows"] or
                sum(len(y) for _, y in joined)-sum(len(y) for _, y in original) != counts["fields"]):
            raise ValueError("proposed continuation did not add exactly the checked observations")
        report["path"] = f"completions/{name}.ac"
        write_new(dest/report["path"], text)
    return report


def compare(dest, snapshot):
    (dest/"completions").mkdir(mode=0o700)
    models = ac.decode((dest/"candidates.json").read_text(encoding="utf8"))
    totals, cases, proposals = Counter(studies=len(models)), [], {}
    for rel in snapshot["studies"]:
        source = (ROOT/rel).read_text(encoding="utf8")
        name, laws = ac.parse(source)
        model = models[name]
        names, tags = model["bindings"], model["labels"]
        declared, reference = opportunities(source), common_guard(source)
        for guess in model["layouts"]:
            holes = [restore(x, names, tags) for x in guess["holes"]]
            filtered = sum(key(x) in declared for x in holes)
            completion = check_completions(name, laws, guess, names, tags, dest)
            comparison = compare_guards(guess, names, tags, reference)
            trimmed = guess.get("trimmed", {})
            errors = {key(r["inputs"]) for r in guess["undefined"]}
            repeated = errors & {key(r["inputs"]) for r in trimmed.get("outside", [])}
            case = dict(study=name, inputs=[names[k] for k in guess["axes"]],
                        observed=guess["seen"], gaps=len(holes), filtered=filtered,
                        undeclared=len(holes)-filtered, undefined=len(errors),
                        rediscovered=len(repeated), exterior_undefined=len(guess["outside"]),
                        arithmetic=[bind(s, names) for s in guess["arithmetic_guards"]],
                        reduced=[bind(s, names) for s in trimmed.get("arithmetic_guards", [])],
                        extrapolated=guess["extrapolated"], comparison=comparison,
                        controls=guess["controls"], completions=completion)
            if guess.get("path"):
                proposals[name] = (dest/guess["path"]).read_text(encoding="utf8")
                case.update(path=guess["path"], replayed=guess["replayed"])
            cases.append(case)
            totals.update(layouts=1, observed=guess["seen"], gaps=len(holes), filtered=filtered,
                          undeclared=len(holes)-filtered, undefined=len(errors), rediscovered=len(repeated),
                          guarded=bool(guess["guards"]), explained=len(holes) if guess["guards"] else 0,
                          common=bool(reference and guess["guards"]), replayed=guess.get("replayed", 0),
                          new_rows=completion.get("new_rows", 0), partial_rows=completion.get("partial_rows", 0),
                          fields=completion.get("fields", 0), failed=len(completion.get("failures", [])),
                          **guess["controls"])
    texts = list(proposals.values())
    compression, packet = grammar.learn(texts)
    if grammar.unpack(packet) != texts:
        raise ValueError("guard dictionary changed a proposed criterion")
    with (dest/"proposed.z").open("xb") as stream:
        stream.write(packet)
    return dict(totals=dict(totals), cases=cases, compression=dict(**compression, studies=list(proposals)))


def report(results):
    t, c = results["totals"], results["compression"]
    lines = ["# Recovering conditions from observations", "",
             f"Prism scanned {t['observed']:,} records across {t['studies']} studies. "
             f"It proposed {t['guarded']} guards explaining {t['explained']} of {t['gaps']} unobserved "
             f"combinations and reconstructed {t['replayed']} rows in those studies exactly.", "",
             "A gap combines input levels seen separately. Filtered gaps occurred in a declared "
             "grid before its original filters ran. Other gaps have no stated answer. An arithmetic "
             "failure describes a fitted expression. It does not prescribe an API response.", "",
             "| Study | Rows | Gaps | Filtered | Fitted arithmetic failures in gaps | Proposed condition or independently checked additions |",
             "|---|---:|---:|---:|---:|---|"]
    for case in results["cases"]:
        study = case["study"]
        if sum(ca["study"] == study for ca in results["cases"]) > 1:
            study += " ("+", ".join(case["inputs"])+")"
        comparison = case["comparison"]
        extra = case["completions"]
        summary = "—"
        if "path" in case:
            summary = f"[`{comparison['candidates'][0]}`]({case['path']})"
        elif "path" in extra:
            summary = f"[{extra['fields']} new output values]({extra['path']})"
        lines.append(f"| {study} | {case['observed']} | {case['gaps']} | {case['filtered']} | "
                     f"{case['undefined']} | {summary} |")
    lines += ["", "## Arithmetic outside the observed grid", "",
              "Each cell gives the shortest exact condition found for evaluating the fitted expressions "
              "on a grid extended by one estimated step in both directions. The last column repeats "
              "the fit and extension after removing the lowest input levels. A dash means the search "
              "found no condition. These describe which inputs the fitted arithmetic can handle.", "",
              "| Study | Failures beyond the original grid | All rows | Lowest levels withheld |",
              "|---|---:|---|---|"]
    for case in results["cases"]:
        if case["arithmetic"] or case["reduced"]:
            full, reduced = [(f"`{case[k][0]}`" if case[k] else "—") for k in ("arithmetic", "reduced")]
            lines.append(f"| {case['study']} | {case['exterior_undefined']} | {full} | {reduced} |")
    lines += ["", "## Competing conditions", "",
              "The probes below were selected before checking the predicates. They fall outside "
              "the finite grids. A result is the value of a shared filter alone. A dash means "
              "there was no single reference filter.", ""]
    for case in results["cases"]:
        comp = case["comparison"]
        if not comp["candidates"]:
            continue
        lines += ["### "+case["study"], "", "All exact matches on the grid were "+
                  ", ".join(f"`{v}`" for v in comp["candidates"])+".", ""]
        for probe in comp["checks"]:
            values = ", ".join(f"{k}={v}" for k, v in probe["inputs"].items())
            decisions = ", ".join("yes" if vote else "no" for vote in probe["votes"])
            result = {None: "—", True: "yes", False: "no"}[probe["predicate_answer"]]
            lines.append(f"- At `{values}` the candidates voted {decisions}. Reference {result}.")
        lines += [""]
    lines += ["## Controls", "",
              f"- Hiding one valid row at a time from complete grids produced a plausible false "
              f"guard in {t['spurious']} of {t['held_out']} trials with all input levels preserved.",
              f"- With every numeric minimum withheld, the search rediscovered {t['rediscovered']} of the "
              f"{t['undefined']} arithmetic failures in the original gaps.",
              f"- Separate calculations checked {t['fields']:,} added fields on {t['new_rows']} new "
              f"inputs and {t['partial_rows']} partial rows. There were {t['failed']} mismatched rows.",
              f"- Compressing the {len(c['studies'])} guarded proposals went from {c['raw']} to "
              f"{c['bytes']} bytes including the dictionary.", "",
              "See [the results](results.json) for comparisons and [the frozen candidates](candidates.json) "
              "for the anonymous formulas, missing cases, extrapolations and disagreements.", ""]
    return "\n".join(lines)
