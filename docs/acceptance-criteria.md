# Acceptance criteria in Prism

A `.ac` file describes a domain and its observable behavior. Each named law adds a requirement. Prism expands the examples, fits a program, and reports which fields each output uses. Everything runs locally with the Python standard library.

## Which results have evidence?

By default, `prism ac run` writes values to standard output and warns on standard error about predictions. For machine-readable evidence, run `prism ac run pitch.ac '{"step":-13}' --explain` with the example below. The result separates three kinds of fields.

* `verified` contains values that agree with an explicit expectation for this exact input, including types and defaults. A declared null counts.
* `predicted` contains fitted values that the supplied laws never required for this input.
* `unknown` lists fields for which the program produced no answer.

The example verifies the register and predicts the pitch class. One observed field cannot verify the other. Use `--verified-only` to fail without printing any values when any field is predicted or unknown. Without either option an unknown output is an error. With `--explain` alone the report includes unknown fields.

In Python, call `ac.assess(program, inputs, laws)` for the same report. Pass integers or `fractions.Fraction` for numeric evidence. Python floats are rejected to avoid implicit rounding. The CLI reads decimal inputs exactly and rejects duplicate JSON keys. Use the laws that built the program, including any proposed laws for a learned directory. A conflict with a supplied expectation raises an error. The lower-level `ac.evaluate(program, inputs)` returns available values without checking evidence. Verification here means agreement with the supplied examples. An independent reference is still needed to establish whether those examples are correct.

## Independence from implementation history

**A fresh fit should depend on the current requirements.** Changing when an example arrived, which implementation first satisfied it or how the author wrote an equivalent formula should leave the final fit unchanged. This is the default for `prism ac compile` on a plain file.

1. Resolve defaults, reject contradictions and join partial observations for the same input.
2. Replace field names with positional labels and sort the records. The learner sees the values required for each output. Domain names, law names, source formulas, release order and previous implementations stay outside the fit.
3. Restore the caller's field names on the generated rules and derive their bindings. Check the program on fresh cases before relying on its extrapolations.

`prism ac observations pitch.ac` prints the table used in step 2. Each row has `inputs` and `expected` objects. Columns are numbered independently in alphabetical order as `x0`, `x1` and `y0`, `y1`. A missing field stays absent. A required `null` remains present. **The values themselves are visible**, including any sensitive text.

The search still makes choices. Column order can break ties between indistinguishable fields. The vocabulary and cost of the candidate expressions can affect which distinctions emerge. In discovery experiments, record those choices, freeze the candidates before comparison, and try competing objectives when feasible.

For numeric outputs, a decision tree can miss the relationship between a value and a bounded version of it. Prism now tries to reuse a full-rank polynomial fitted to another output. It searches for ranges of inputs or computed values outside which the answer is constant. It requires at least two distinct values outside a proposed interval, which can fall on opposite sides and checks every supplied case. A gap in the examples can still hide the true cutoff.

The search uses at most six numeric inputs, eight eligible companion rules, four distinct exception values per step and a budget of 96 search states per rule. Each path tests each side (`low`/`high`) of a feature at most once. It favors shorter paths and falls back to the ordinary decision tree if equal-length guarded fits disagree on unseen inputs, if different polynomials yield competing guarded fits, or if a search exceeds its budget. These limits describe the search.

History remains useful for other questions. `matrix` measures successive sets of requirements. `--base`, `learn` and replay of a learned directory explicitly use earlier decisions to preserve behavior.

## Write and run a criterion

Save this as `pitch.ac`.

```text
domain pitch

law within_octave
    for step in [0, 1, 3, 5, 7, 11]
    expect pitch_class = step

law next_octave
    for step in [12, 13, 17, 23, 24, 29]
    expect pitch_class = step % 12

law register
    for step in [-13, -12, -1, 0, 1, 11, 12, 13, 24]
    expect register = step // 12
```

```sh
prism skeleton pitch.ac
prism ac check pitch.ac
prism ac observations pitch.ac
prism ac matrix pitch.ac
prism ac compile pitch.ac
prism ac run pitch.ac '{"step":-13}'
```

The last command returns pitch class 11 and register −2. The first release can copy the input. The second requires wrapping, and the third exposes an extra output. Each row of the matrix uses only the laws through that release. Each column tests one law, including later requirements. Use `--json` on `matrix` for complete counts, programs and changes.

The skeletonizer maps a domain and each law to source lines, such as `pitch.ac::pitch.next_octave`. Put the domain declaration first, after any comments or blank lines. Ordinary Autoconf files such as `configure.ac` continue to use the M4 extractor.

## Language reference

| Clause | Meaning |
|---|---|
| `domain name` | One operation or family of related records per file |
| `law name` | A unique name for the next cumulative requirement |
| `given field = value` | A fixed input |
| `for field in [a, b]` | A finite set of values. Multiple fields produce their Cartesian product |
| `default field = value` | Extend earlier and later records where that field is absent. Declare the field in this law too |
| `where condition` | Keep records satisfying every filter |
| `expect output = expression` | Require one observable. Repeat for other outputs |

Write one clause per line. Names start with a lowercase letter and may contain lowercase letters, digits and underscores. Whole-line comments begin with `#`. Use integers, exact fractions such as `7/2`, quoted strings, `true`, `false`, `null`, arithmetic, comparisons, Boolean `and`, `or`, `not` or `a if condition else b`. An omitted output makes no claim about that output. An explicit null is a required value. Conflicting expectations for one record produce a diagnostic naming the two laws.

Prism limits expansion to 10,000 cases. The compiler receives the expanded records without the formula text. It searches a finite vocabulary of polynomial, periodic and conditional rules. Different programs may fit the same examples. Missing predictions fail a check. A finite set of passes cannot establish behavior on every possible input. Numeric rules use exact fractions. Decision rules preserve fractions too. JSON input and output use `{"$rational":"1/3"}` for a non-integral rational.

## Recover a regression

Save this example as `sensor.ac`.

```text
domain sensor

law reading
    for value in [2, 3, 4]
    given channel = "a"
    given switch = false
    expect amount = value
    expect basis = "reading"

law override
    given value = 5
    given channel = "a"
    for switch in [false, true]
    expect basis = "override" if switch else "reading"
```

The second law shows an override on channel A. It leaves the effect on channel B unspecified. Save independent observations as `observations.json`.

```json
[
  {"inputs":{"value":5,"channel":"b","switch":true},"expected":{"amount":5,"basis":"reading"}},
  {"inputs":{"value":6,"channel":"a","switch":true},"expected":{"amount":6,"basis":"override"}},
  {"inputs":{"value":6,"channel":"b","switch":true},"expected":{"amount":6,"basis":"reading"}}
]
```

```sh
prism ac learn sensor.ac --base 1 --evidence observations.json --output candidate
prism ac compile candidate
prism ac run candidate '{"value":89,"channel":"b","switch":true}'
```

Here `--base 1` freezes the first law as the earlier program. The revised program adds each remaining law, keeping prior output rules that still pass. The learner compares both versions with the recorded observations. It protects every individually correct field and every complete success. If the revision loses a protected field, the learner proposes a concrete example for that field and infers when to use the earlier or revised rule. It checks the accumulated laws and evidence after each attempt. Intermediate guesses may regress. The final report separates lost prior successes (`remaining`) from all records still missing an expected result (`unresolved`). A run can preserve every prior success and still have unresolved records.

The output must be a new directory. Its contents are `proposed.ac`, `program.json` and `manifest.json`. Review generated criteria before adopting them. The manifest records inputs by digest, the two release boundaries and the learning trace. Running the directory rebuilds the program from the proposed laws and boundaries and checks its digest. To rebuild this example explicitly, use `prism ac compile candidate/proposed.ac --base 1 --revised 2`. Compiling the bare file without boundaries fits all examples from scratch, a different experiment.

The command never executes an external application or modifies the source or evidence. It uses the expectations you supply, which may themselves be wrong. The selector can only reuse behavior available in the two candidate rules. An output that both versions miss remains unresolved. Contradictory evidence, an impossible selection, or exhausting `--limit` (default 128 proposals) aborts the run. Separately test the result on fresh inputs.

## Python API

```python
from pathlib import Path
from prism import ac

source = Path("pitch.ac").read_text(encoding="utf-8")
domain, laws = ac.parse(source)
examples = ac.observations(laws)
program = ac.compile_release(laws)
print(program["bindings"])
print(ac.assess(program, {"step": -13}, laws))
```

Use `ac.series(source)` for release matrices, `ac.continue_from(source, base)` for preserving existing output rules and `ac.learn(source, observations, base)` for counterexample-guided recovery. `ac.replay(result["source"], result["base"], result["revised"])` reconstructs the learned program.

## How to challenge the fit

Train on steps 0 through 5 with `expect phase = step % 12`. A copy rule fits all six examples, but predicts 25 for step 25. Add examples at 12 and 13 and check step 25 again. A useful next criterion distinguishes competing rules on a new input. Keep separate examples outside the fit to test the result.

A `where` clause filters examples during expansion. It does not install a runtime guard on a fitted program. If an input must be rejected, verify that requirement separately.

## When two sources always agreed

Suppose two independent channels, `sensor_a` and `sensor_b`, have always matched in the recorded history. Save this as `dual_sensor.ac`:

```text
domain dual_sensor

law agreement
    for sensor_a in ["low", "high"]
    for sensor_b in ["low", "high"]
    where sensor_a == sensor_b
    expect alarm = sensor_a
```

At least three incompatible policies fit the exact same history:

* **Trust A**: follow `sensor_a` on disagreement (`("low","high") -> "low"`, `("high","low") -> "high"`).
* **Trust B**: follow `sensor_b` on disagreement (`("low","high") -> "high"`, `("high","low") -> "low"`).
* **Fail-safe low**: output `"low"` unless both channels read `"high"` (`("low","high") -> "low"`, `("high","low") -> "low"`).

Compiling `dual_sensor.ac` picks `copy sensor_a` solely by alphabetical tie-breaking, leaving `bindings = {"alarm": ["sensor_a"]}`. Calling `ac.assess` (or `prism ac run dual_sensor.ac '{"sensor_a":"low","sensor_b":"high"}' --explain`) immediately reveals the difference between verified history and an unverified prediction:

```python
from prism import ac

domain, laws = ac.parse(source)
program = ac.compile_release(laws)
ac.assess(program, {"sensor_a": "low", "sensor_b": "low"}, laws)
# {"verified": {"alarm": "low"}, "predicted": {}, "unknown": []}
ac.assess(program, {"sensor_a": "low", "sensor_b": "high"}, laws)
# {"verified": {}, "predicted": {"alarm": "low"}, "unknown": []}
```

Running `prism ac run dual_sensor.ac '{"sensor_a":"low","sensor_b":"high"}' --verified-only` exits with status `1` because that disagreement is only a prediction — a **proposed question** for the domain owner, not a verified requirement. Prism does not automatically infer which channel holds authority.

**Why keeping source identity and checking the reversed reading both matter:**

1. If you drop source identity (for example, collapsing `(sensor_a, sensor_b)` to a count of `"high"` readings), both `("low", "high")` and `("high", "low")` merge into one input, making "Trust A" and "Trust B" impossible to express or tell apart.
2. Keeping `sensor_a` and `sensor_b` distinct exposes both disagreement cases. Answering `("low", "high") -> "low"` rules out **Trust B**, yet both **Trust A** and **Fail-safe low** still fit. A single **reversed reading** `("high", "low")` then separates them (`"high"` under Trust A vs. `"low"` under Fail-safe low).

Adding an explicit `disagreement_policy` law turns those proposed questions into verified criteria (shown here for **Fail-safe low**, or use `expect alarm = sensor_b` for **Trust B**):

```text
law disagreement_policy
    for sensor_a in ["low", "high"]
    for sensor_b in ["low", "high"]
    where sensor_a != sensor_b
    expect alarm = "low"
```

After appending this law, `prism ac matrix dual_sensor.ac` shows release 1 passing `1/2` of `disagreement_policy` and release 2 passing `2/2` on both laws, `program["bindings"]` updates to `{"alarm": ["sensor_a", "sensor_b"]}`, and `ac.assess` moves both reversed readings from `predicted` into `verified`.
