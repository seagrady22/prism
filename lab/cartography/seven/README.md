# How much can seven AC constructs express?

The five synthetic studies here use only `domain`, `law`, `given`, `for`, `default`, `where` and `expect`. No parser or production compiler changes are required. The question is how much behavior can be recovered from examples before adding a keyword.

## Experiment

From the Prism root, run the following with Python 3.10 or later.

```sh
python3 -m lab.cartography.seven.experiment
python3 -m pytest -q lab/tests/test_seven.py
```

The [runner](experiment.py) builds a model after each law. It uses Prism's positional observations, replaces categorical input values with opaque labels, and withholds the original expressions and domain names from the [lab search](search.py). It freezes the programs, bindings, criteria and code digests in a new local directory before loading [independent checks](checks.py). Fresh inputs have no matching records in training. Each pass requires all outputs to agree exactly.

I supplied the scientific examples, test procedures and search vocabulary. The search can fit proportional values, group by opaque categories, compose up to two arithmetic operations, and compare arithmetic terms individually or in pairs of predicates. It can also look for constants across outputs and try substituting an output into each input. It has no list of scientific extension names. It emits ordinary AC expressions for the test inputs. Prism evaluates those expressions by expanding the generated criteria. Recompiling that finite table with the stock learner can lose the inferred rule again.

| Study | Training rows | Stock compiler on fresh inputs | Lab search on fresh inputs | Inferred structure |
|---|---:|---:|---:|---|
| [Conversions](conversion.ac) | 64 | 50/80 | 80/80 | Two groups of compatible labels, conversion factors and invalid pairs |
| [Transit window](window.ac) | 135 | 96/156 | 156/156 | Two simultaneous inequalities for an inclusive interval |
| [Circular phase](phase.ac) | 147 | 38/144 | 144/144 | A modular update and a unique feedback connection |
| [Conservation](transfer.ac) | 81 | 244/256 | 256/256 | Equality of the before and after totals |
| [One draw](draw.ac) | 24 | Could not fit | 96/96 | Two ratios and the observation that their sum is one |

The stock compiler matched 428 of 636 fresh records on the four studies it could fit. On the fifth, the polynomial search fell through to a decision learner that requires a lossless decimal conversion. A third fails that conversion. AC itself can express exact fractions. The separate search matched 732 of 732 records under these specific models. This measures idealized computations, not experimental data or a percentage of science.

The first phase law supplied a single step. Adding the second observation let the search try feeding each output back into each input. One connection explained all 147 transitions. A Python loop following that inferred connection predicted the 25th position for 144 of 144 new inputs on circles of two previously unseen sizes. The loop lives outside AC.

## Where the evidence stops

- The inferred compatibility groups apply to four known unit labels. The model abstains on an unseen kilometre label. The data do not establish dimensional algebra.
- The timing model classifies a measurement against a supplied radius. It cannot determine the instrument's uncertainty from these examples.
- Removing the current phase creates conflicting outcomes. A caller must expose the state for a deterministic step.
- A supplied competing model conserves counts modulo a fitted integer. A modulus of seven agrees with exact conservation on all 337 training and test records. The [challenge](limits.py) finds the separating case of zero particles becoming seven and emits a proposed criterion with the independent count check. Finite success is insufficient for a universal proof.
- A probability table is deterministic. Two different observed draws with identical inputs produce a conflict. Reasoning about samples needs more evidence, such as a trial identifier or an explicit aggregate.

## Connection to Mid/Side compression

[Prism Mid/Side](../../../prism/dsp_fx.py#L1197) shares common material and keeps differences per channel. The [cost comparison](../../../prism/dsp_fx.py#L3216) charges for later retrieval. For the experiment the common material is an inferred rule, and the side data are exact observed answers that differ from it. This is a behavioral analogue. It cannot recover source comments, layout or a unique implementation.

The [packing check](packing.py) compares two self-identifying JSON payloads per study, each compressed separately with zlib level 9. Both decoders already have the ordered inputs, output schema and shared runtime. The rule payload pays for bindings, category labels, expressions and all exceptional rows. Each representation must reconstruct the same canonical answer bytes. Search time, runtime deployment and execution cost are excluded. Results can depend on zlib version and row order.

| Study | Compressed answers | Compressed rules and corrections | First prefix with a sustained rule advantage |
|---|---:|---:|---:|
| Conversions | 123 B | 236 B | None through 80 |
| Transit window | 55 B | 148 B | None through 156 |
| Circular phase | 312 B | 153 B | 58 rows |
| Conservation | 74 B | 133 B | None through 256 |
| One draw | 388 B | 132 B | 25 rows |

For each prefix, the same frozen rule was available. Picking the smaller payload per study costs 537 bytes versus 952 bytes for always storing compressed answers, a 43.6% reduction. All five fits have empty correction lists. A separate 338-row control requires one correction to restore the modular counter's wrong answer. Its corrected rule costs 148 bytes versus 80 bytes for compressed answers. The correction belongs in the evidence even when the rule loses the storage comparison.

A useful expression can stay available for discovery even if the current batch is cheaper to store directly. A candidate for new syntax should address a recurring need that remains awkward or ambiguous across studies, after accounting for the cost of specifying and checking its meaning.
