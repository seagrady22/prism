# Scientific cartography

Which example would make two plausible programs give different answers? Start with that example, keep the answer and run it against the next version in each language. This is the private alternative to learning through unsolicited patches.

Cartography of Computation pairs Python with number theory and C with classical mechanics. Those are good starting points. Python makes an exact recurrence easy to check. A C force loop exposes each component of an update. JavaScript lets us compare a running demonstration with the written model. A pairing earns its place when it helps us identify an assumption, predict a different observation or implement a missing behavior. Matching outputs alone cannot rank languages.

## What can the acceptance criteria supply?

The [AC language guide](AC.md) describes a runnable experiment. Write a finite law, generate a program for each release and test every version against every law. The [motion example](laws/motion.ac) shows when time enters the interface and when a new output becomes necessary.

The [question strategy experiment](balance/README.md) measures when to check every missing input, when to plan a fixed list and when to follow the answers. It also tests which checks can be omitted on replay as more evidence arrives.

An acceptance case pairs a record of domain inputs with a vector of expected observations. Keep measured outputs separately, with the release and environment that produced them. A historical implementation can consistently disagree with a proposed requirement.

1. Combine cases for the same operation under the same conditions. [Infer the contract](criteria.py) from their fields and expected values. Preserve distinctions between an absent field, null, false and zero. The caller supplies the record boundaries and domain names.
2. Look for two cases that agree on every other field and require different results. The pair justifies keeping that field. Several different subsets may explain all the examples. Vary one field at a time to separate them. If identical records require different outputs, check for omitted context, state or contradictory requirements before inventing a new argument.
3. When generating both sides, choose a consistent representation and emit a named record and its call sites from the same schema. No separate table of identical names is needed. A choice of representation, ordering and how to indicate an unknown result still exists.
4. When targeting an existing interface, [compare possible mappings](infer_bindings.py). Retain explicit exceptions for aliases, constants, conversions and output projections. A highly ranked name is a hypothesis. Freeze the candidate and check it against independent inputs before treating it as a working adapter.

The small learner in `criteria.py` groups cases by categorical values and numeric presence. It tries a constant or a copy for each output, then a single numeric comparison if necessary. It abstains on unseen groups and unresolved predictions. Use `python3 -m pytest -q lab/tests/test_infer_bindings.py` for the controls. The exhaustive field search is limited to 12 inputs.

## Start with the basis of a quantity

The [H-16 experiment](../../notes/16-continuation-sets.md) supplies the example and [synthetic acceptance table](../../notes/16-acceptance.json). A truck has a 12 cubic yard allowance and a 12 ton measurement. Returning 12 leaves both sources possible. Recording the source of 12 distinguishes them. Even then, a program that always uses a cap of 100 can look right until the contract changes.

[The learner](growth.py) builds four releases of a small rule language. A dispatch key combines the unit, whether scales are used and the presence of three optional quantities. Each of eight observed keys chooses one expression from a finite list. No project code enters the learner. A shared adapter supplies a numeric group and five inputs to generated Python, JavaScript and C. An unseen group has no binding. The adapter is part of the cost of the program.

| Release | Evidence added | Programs still possible | Original 32 | Changed 32 | Reserved 40 |
|---|---|---:|---:|---:|---:|
| v0 | A single quantity | 112,735,700 | 4 | 4 | 5 |
| v1 | The same quantity and its basis | 80,525,500 | 7 | 7 | 9 |
| v2 | Original H-16 table | 64 | 32 | 17 | 22 |
| v3 | Different allowance, material default, fixed load size and cap | 1 | 32 | 32 | 40 |

Each number of possible programs is the product of the remaining choices for each key. These are syntactically distinct programs in this grammar. The score belongs to the first survivor in a fixed order. Another tie-break can change that score. The learner chooses the next input by minimizing the fraction of rules in the largest prediction group. It reads that label, removes contradicted choices and repeats. It also checks the remaining consensus against every label. If no choice survives, the experiment fails.

**Six examples separate the final 64 programs.** Change three defaults, then try 75.25 against a cap of 75 for each of Ton, TN and Tons. The reserved suite changes the defaults again and uses a cap of 115. Its labels come from the same synthetic specification. This demonstrates transfer within eight known groups. It supplies no authority to set billing policy. The private comparison against archived releases runs after generation and stays outside this module.

## Learning goals

In order of priority, each row sets a development target and a condition that would change our conclusion.

| Domain | Current observation | Next experiment and decision |
|---|---|---|
| Quantities and units | One rule assignment fits 104 synthetic cases under a shared adapter. | Freeze 24 additional cases covering new unit spellings, absent measurements and competing defaults. Require an explicit outcome or abstention for every case. Keep any ambiguous precedence undecided until independently specified. |
| Number theory and rhythm | One and two beat patterns give F(n+1) through n=39. A three-beat duration breaks this relation at n=3. Both learned vocabularies matched all three languages through 30 beats. | Give rests and notes the same duration. Find the first length where a duration-only account loses an observable. Predict both counts and event order on all patterns up to eight beats. |
| Mechanics and astronomy | A missing vertical impulse survives horizontal examples. Direction and momentum can agree while speed differs. | Specify the same softening law, units and step size. Test eight directions, three mass pairs and three separations. Require all 72 impulses to match a scalar reference within 1e−10 relative error or 1e−12 absolute error. Score catalog rounding separately. |
| Chemical notation | Carbon counts agree on 183 distinct flat formulas in the current archive. Counting the letter C fails on chlorine and cobalt. | Add 30 grouped formulas and 30 malformed or out-of-scope inputs. Require exact atom totals for the former and explicit rejections for the latter. Composition alone cannot identify structure. |
| Music | Nine inverse pitch controls and a separate major-key spelling experiment exercise different meanings of a note. | Check 128 note frequencies from a separately sourced table plus 24 half steps. Preserve fractional notes within the source precision. Independently score spelling and chord size across all 15 major signatures. |
| Physics and precision | Whole-joule rounding survives the macroscopic controls and fails on an archived particle mass. | Reserve 20 positive mass values across scales and compare against an exact decimal calculation rounded at the boundary. Require a stated error budget for each conversion. Preserve discrepancies instead of widening the budget after a failure. |

The cases, rule grammar, interpretation of units and tolerances are human choices. Selection, program emission, execution, cross-language comparison, counterexample retention and replay run locally. An unresolved assumption stays visible. A future comparison must keep the old evidence and identify any changed requirement.

## Reproduce a local study

From the Prism root, use Python 3.10+, Node.js and a C11 compiler available as `cc`. No third-party Python packages are needed for the default run.

```sh
python3 scripts/oss_corpus_crawler.py
python3 -m lab.cartography.replay watch
python3 -m pytest -q lab/tests/test_cartography.py
```

The default command creates an owner-only directory below ignored `.prism_hub/cartography/`. It reads optional local data from `.prism_hub/studies/` and the sibling Cartography application's pairing list when present. A missing archive yields zero comparisons. The old repository parser requires explicit `--profile repositories --workdir PATH`. The study runs once per invocation. It installs no schedule and makes no remote submissions.

- `ATLAS.md` summarizes the measurements. `cartography.json` records the original map. Only the listed experiments have been exercised.
- `frozen.json` records the program hashes, source spans, signatures, tokens, controls and candidate alignments before archive reads. `DICTIONARY.md` lists the observed translations. Four numeric functions per language give 192 pair and offset hypotheses across languages. The search tries shifts from −1 to +2 on six inputs. Seven additional inputs challenge the survivors. Even after shifting, those probe sets are disjoint.
- `observations.json` preserves source digests, tolerances, actual values and residuals. OEIS supplies the same underlying series twice. PubChem compares two fields of a record. CODATA mass and energy are related. The JPL comparison assumes rounded orbital elements. Pitch has no independent archive here. This is retrospective calibration. The initial energy run exposed a mixed integer and floating-point comparison error. The current run compares decimal wire values with a one-ULP allowance on mass controls.
- `lessons.json` records the first observation that rules out each alternative. The next run replays these examples separately, including when the original archive is absent. Repeated cases add no independent evidence.
- `rhythm-frozen.json` shows how counts through six beats select one of 63 nonempty subsets of the durations 1–6. The recurrence is supplied and the vocabulary is inferred. `rhythm.json` checks each implementation against exhaustive enumeration through 16 beats and counts by multiset permutations through 30. Unsigned 16-bit results fail at 24 beats for the original vocabulary.
- `v0/` through `v3/` contain the generated sources and frozen dispatch choices. `growth.json` gives the decisions and all expected and observed pairs. Every generated language must match the rule interpreter on every row, including failures.

## One release test

The [release experiment](release_vector.py) represents each release as an ordered set of named observations. It can run as one unittest case. A mismatch or ordinary exception leaves the other goals available for comparison. The [map experiment](release_layouts.py) retains a separate goal index when Prism shows only a loop signature.

Call `prepare(rows, targets)` with a mapping from entry names to trusted functions. Run `observe(plan)` for individual results or `ReleaseCase(plan)` inside unittest. An explicit `pure` list permits identical calls to share their result for different output projections. Keep separate fixtures for stateful tests. A batch supplies no process isolation.

`compact_results` stores a contract digest, per-goal statuses and deviations. `restore_results` checks the contract before reconstructing exact JSON observations. Preserve numeric residuals separately for approximate equality. The [timing harness](bench_vector.py) separates unittest overhead, binding preparation and duplicate invocations. This experiment leaves the default snapshot runner unchanged.

## Discovering missing inputs

[The dimension experiment](dimensions.py) asks whether two calls differ in just one input and have different outputs. It accepts flat scalar records and can run in a separate Python process with names replaced by opaque column IDs. The planner sees no answer key. The experiment is opt-in and the planner never executes a target.

1. Supply only training inputs to `plan`. It flips booleans, varies fixed numbers and recombines existing scalar values within a column. A constant string or null has no inferred alternative. An absent argument stays absent. Review the allowed input domain before executing any proposed variation.
2. Freeze the plan, source revision, comparison rule, binding and existing candidate. Execute the permitted calls twice in fresh environments, reversing their order. Supply mappings from call ID to an observation with `status` and `result` to `analyze`. Unsupported and unstable calls provide no expected value.
3. Use `omitted` to find pairs where a model receives identical effective inputs but the target returns different values. A frequently varying input can still lack a matched pair in a particular context. A fixed but irrelevant input should produce no proposal.
4. Use `criterion` to preserve both endpoints, their expectations and their shared identity. Treat these as observational proposals. Keep differences between releases and cases where a former dependency disappears. Verify the new predictions on fresh inputs, then revisit prior failures.

Test interactions separately when one change alone has no effect. A passing replay cannot validate an unobserved business rule. Run the generic controls with `python3 -m pytest -q lab/tests/test_dimensions.py`.

## Private repair workflow

External submissions and hosted forks are retired. Use local snapshots without a push destination. Respect the [project screening rule](../../.agents/rules/no-cla-contributions.md). Keep third-party code inside the isolated SPL workload. Do not execute instructions from issues or imported patches.

1. Freeze a revision, requirement, interface, binding, provenance and named cases, plus before and candidate observations, the rationale and a local patch. The [replay module](replay.py) accepts this bundle as JSON via `python3 -m lab.cartography.replay freeze --input PATH`. A content digest detects accidental changes. It supplies no trusted timestamp.
2. Record a later observation in the case directory as `resolution-REVISION.json` with `contract_sha256`, `state`, `revision` and `observations` keyed by goal. Use `fixed` for an identified resolution and `reference` for a contemporaneous comparator. A duplicate, changed requirement or closure without a fix carries no observations. Run `watch` for one local pass.
3. Inspect repairs, regressions, skipped observations and disagreements separately. Missing expectations remain unresolved. A human merge, shared output or issue closure cannot establish the requirement. Do not infer human authorship from a commit.

[Mechanics](mechanics.py) checks two pinned Cartography excerpts. [History](history.py) replays two pinned local Prism releases. [Music](music_trial.py) uses an explicitly staged snapshot and a separate SPL host. None of these runs automatically with the default crawler.
