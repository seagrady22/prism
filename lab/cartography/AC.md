# A small language for acceptance criteria

Write the distinction a program must preserve. Give it a name, supply examples or a finite input domain, and say which results a caller must be able to observe. Prism can then try several implementations without making their function signatures part of the requirements.

The [Prism AC package and CLI](../../docs/acceptance-criteria.md) support deterministic input and output records. Cartography adds science experiments and CSV reports. The language uses Python's expression parser and a restricted evaluator. It does not call application code.

## Measured coverage

The four quantitative examples contain 18 laws and 131 distinct input records after merging defaults and partial observations. The [science runner](ac_science.py) freezes the criteria digests, positional observations and fitted programs before testing them on 268 additional records. Each record must match every requested output. These checks compare idealized calculations. They establish no percentage of science covered.

| Example | Laws | Training records | Fresh records passed | Independent calculation |
|---|---:|---:|---:|---|
| [One-dimensional motion](laws/motion.ac) | 6 | 84 | 60 / 60 | Step through time, advancing velocity and averaging it over each step |
| [Directed and unordered pairs](laws/pairs.ac) | 4 | 12 | 38 / 38 | Enumerate distinct pairs of vertices |
| [Pitch class and register](laws/pitch.ac) | 4 | 16 | 106 / 106 | Shift by whole octaves until the step is in range |
| [Atom inventories](laws/atoms.ac) | 4 | 19 | 64 / 64 | Count element symbols in expanded inventories |

Motion illustrates how a new law can change an interface. After four laws the model already predicted all 60 fresh positions. The fifth law combined the inputs and confirmed the same rule. The sixth asked for final velocity. Only then did the program acquire a second output and pass all 60 complete records.

Three other files serve different purposes. [Reading](laws/reading.ac) is a synthetic example of missing values and classification. [Riemann logic](laws/riemann.ac) tests all 16 assignments of four predicates. [Proof review](laws/riemann_proof.ac) classifies all 243 combinations of five evidence checks. Neither logic table computes zeta zeros or proves the hypothesis.

The broader cartography lab also studies astronomical observations. The [seven-construct experiment](seven/README.md) tests five more idealized problems, including a transit window and circular phase. It compares the stock learner with an experimental search on 732 fresh cases. The language can describe exact finite examples and conditional outputs. Units are conventions, and measurement uncertainty, approximate equality and continuous processes have no dedicated syntax.

The [language extension experiment](extensions/README.md) adds studies one at a time and measures when a repeated expression or group of clauses earns its own shorthand. Across 22 studies, the shared archive favored an inclusive tolerance check and a pair of complementary shares. Both expand to the seven constructs below.

To inspect one fit, run `python3 -m prism ac observations lab/cartography/laws/pairs.ac`. To repeat the measurements, run `python3 -m lab.cartography.ac_science`. Reversing the order of laws and examples across all seven files is covered by [the regression tests](../tests/test_ac_language.py).

## Try a law

```text
domain pitch

law first_octave
    for step in [0, 1, 3, 5, 7, 11]
    expect pitch_class = step

law octave_equivalence
    for step in [12, 13, 17, 23, 24, 29]
    expect pitch_class = step % 12
```

The first program can return the input unchanged. The second law distinguishes absolute pitch from a pitch class. A later requirement to return the register makes the otherwise lost octave observable.

Run from the repository root with Python 3.10 or later.

```sh
python3 -m lab.cartography.ac_releases lab/cartography/laws/*.ac
python3 -m lab.cartography.ac_science
python3 -m pytest -q lab/tests/test_ac_language.py
```

The first command prints each change and writes a new private directory with a JSON program history and a CSV matrix for every domain. Each row represents the program fitted to the laws through that release. Each column tests a law, including criteria withheld until later. A cell counts cases where every required output matched. A later law can pass before the learner sees it. The second command freezes four histories and compares their outputs with separately implemented checks on fresh records.

## Vocabulary

| Clause | Meaning |
|---|---|
| `domain name` | One family of related cases in this file. |
| `law name` | Add one named criterion and produce another cumulative release. |
| `given field = value` | Fix an input for this law. |
| `for field in [a, b]` | Expand these values. Multiple fields give the Cartesian product. |
| `default field = value` | Apply this value to missing inputs, including earlier cases, from this release onward. Supply the field in this law as well. |
| `where condition` | Keep only cases meeting the condition. All filters must pass. |
| `expect output = expression` | Require this observable. Multiple outputs can be tested together or in separate laws. |

Names use lowercase letters, digits and underscores and start with a letter. Use one clause per line, with whole-line `#` comments. Indentation is for the reader. A case can use integers, exact fractions such as `7/2`, quoted text, `true`, `false`, `null`, arithmetic, a comparison and `a if condition else b`. Use division for nonintegral quantities. Omission differs from an explicit null. A missing expected output imposes no requirement. Conflicting expectations on the same record stop compilation and identify both laws.

A law can express a general relation over its declared finite domain. Expanding examples is a sampling decision. The model receives the expanded cases, with the expression text and original application code withheld. A rule fitting a finite grid may fail elsewhere.

## Read the program

```python
from pathlib import Path
from prism.ac import series, evaluate, continue_from

text = Path("lab/cartography/laws/motion.ac").read_text()
history = series(text)
latest = history["versions"][-1]["program"]
print(latest["bindings"])
print(evaluate(latest, {"time": 5, "velocity": 3, "acceleration": 2}))
continued = continue_from(text, base=4)
print(continued["versions"][-1]["decisions"])
```

Use `ac_releases.decode` on saved JSON to restore exact rationals. The generated interface lists the fields needed by the selected program, including coverage checks. Bindings list the dependencies of each observable. Field membership can change when two formerly interchangeable inputs are finally varied separately.

The ordinary run fits each prefix again. `continue_from` starts from a specified release, keeps each previous output rule that still satisfies the accumulated criteria, and records a counterexample for each necessary replacement. This test demonstrates a failure of the previous rule. It cannot prove a unique replacement or a globally minimal implementation.

## How the prototype searches

- [Parser](../../prism/ac/syntax.py) expands finite grids and joins partial observations. It limits expansion to 10,000 records per file and rejects unsupported expressions.
- [Learner](../../prism/ac/compiler.py) tries linear expressions, then a single remainder or integer quotient by 2 through 24, then polynomial terms through degree three for up to six numeric inputs. Coefficients use exact fractions. The search order and zeroing of free coefficients are priors. The saved rank and basis size show when coefficients may be underdetermined.
- [Decision rules](../../prism/ac/behavior.py) handle mixed types through comparisons, copying, conversion and literals. The decision path accepts numeric values that round-trip through a decimal float spelling. It can overfit. An unknown result is distinct from a required null.
- [Continuation](../../prism/ac/continuation.py) tests the prior rule for each output independently. [Scientific checks](ac_science.py) compare against stepwise motion, enumeration of vertex pairs, repeated octave shifts and explicit atom inventories. These checks test idealized definitions. They are separate from physical measurement.

Start with [motion](laws/motion.ac), [pairs](laws/pairs.ac), [pitch](laws/pitch.ac), [atoms](laws/atoms.ac) or the synthetic [reading cap](laws/reading.ac). The next difficult cases involve time-ordered effects, tolerances and persistent state. Those require more evidence than this record language represents.

The [Riemann example](laws/riemann.ac) tests the Boolean structure of the [Mathlib statement](https://leanprover-community.github.io/mathlib4_docs/Mathlib/NumberTheory/LSeries/RiemannZeta.html#RiemannHypothesis). The [proof evidence policy](laws/riemann_proof.ac) classifies a separate record of checks. Neither finite set establishes a theorem over all complex numbers.
