# When does an AC extension earn its place?

A timing window, an instrument check and an echo detector all ask whether a reading lies within a margin of a target. With the third example, Prism found a shorter way to express that question. It later grouped a condition and two outputs into a single call. Both expand to ordinary [seven-construct AC](../AC.md). The production parser stays unchanged.

## Replay the experiment

Run from the Prism root with Python 3.10 or later.

```sh
python3 -m lab.cartography.extensions.experiment
python3 -m pytest -q lab/tests/test_extensions.py
```

Open `MAP.html` in the new private directory printed by the runner. Select **Written AC** or **Rebuilt from observations**. Click a bar to see the dictionary after that many studies. To extend the sequence, add a new AC file to [samples](samples/) or [probes](probes/) and rerun. The two directories sort independently by filename. Use a unique study name across all directories.

## What changed

The initial nine studies comprise four from [laws](../laws/) and five from [seven](../seven/). I wrote nine more examples, including deliberate repetitions of several calculations, then added four challenges after freezing the first fit. Each row below uses all studies through that point. The search starts over at each step.

| Studies | Most recent study | Original archive | With dictionary | Change |
|---:|---|---:|---:|---|
| 9 | Transit window | 1,531 B | 1,531 B | No shortcut pays for itself |
| 13 | Dial | 1,973 B | 1,973 B | Still none |
| 14 | Echo | 2,124 B | 2,118 B | Inclusive tolerance |
| 18 | Spectrum | 2,512 B | 2,501 B | Freeze this dictionary |
| 19 | Balance | 2,608 B | 2,586 B | Tolerance gains a fifth use |
| 20 | Occupancy | 2,706 B | 2,682 B | Complementary shares with a positive total |
| 22 | Work | 2,891 B | 2,864 B | Both remain |

**Inclusive tolerance** is my name for the first pattern. Prism assigns it the local identifier `@0` in the final archive. The [spectrum](samples/spectrum.ac) call and its expansion show the order of the arguments.

```text
    expect passes = @0(center,half_width,channel)

    expect passes = center - half_width <= channel and channel <= center + half_width
```

**Complementary shares** uses one call to select the valid rows and define two outputs. The [optics](samples/optics.ac) example expands as follows.

```text
@1(reflected,transmitted,reflection,transmission)

    where reflected + transmitted > 0
    expect reflection = reflected / (reflected + transmitted)
    expect transmission = transmitted / (reflected + transmitted)
```

The argument positions bind the repeated fields. The guard excludes the all-zero row on these nonnegative inputs. It says nothing about what a caller should receive if asked to divide by zero. Identifiers are local to each dictionary and can change on a refit.

## Did Prism learn anything beyond my spelling?

Before inspecting the four probes, the [runner](experiment.py) records the 18-study model and source hashes. Applying it unchanged matched [balance](probes/balance.ac). It missed [tuning](probes/tuning.ac), which expresses the same tolerance as two differences. The other probes ask about proportions and work. Sending the four alone with that dictionary costs **521 B versus 504 B**. Adding them to the existing archive costs **2,867 B versus 2,891 B** in total. Refitting saves three more bytes. These are designed challenges with known relationships to the initial corpus.

A second path gives the [earlier learner](../seven/search.py) anonymous input and output values, withholding formulas and field names. It restores names when emitting AC. Four studies contain partial records the learner cannot accept. It missed outputs on pairs, centroid and flux. The remaining **15 of 22** matched every requested field on their **1,009 observed rows**. Only those fits enter the second replay. This measures reconstruction on known inputs.

The same search for shortcuts found both ideas again, saving 14 B from 2,063 B. Tolerance appeared at study 11, disappeared at 12 and returned with shares at 13. This time the tolerance form included tuning. The arithmetic for shares reappeared without the guard because only valid input rows had been observed. A table of successful calls alone leaves open how to handle excluded cases. A new criterion for a zero total would distinguish competing policies.

The [missing criteria experiment](../gaps/README.md) follows up on all 22 studies. Prism finds the empty pair even after every input minimum is withheld, then proposes two probes to distinguish positivity from the other exact fits.

## What the threshold measures

The earlier [packing experiment](../seven/README.md#connection-to-midside-compression) encoded **outputs**. Here the common material is a reusable AC template. Each use pays for its arguments and the remaining text stays literal. The objective is to reproduce the **source** exactly, including comments, whitespace and ordering.

1. The [miner](grammar.py) scans expression trees, lists and runs of one to six clauses. It substitutes positional slots for names, simple numeric tokens or both. Repeated tokens share a slot. Each candidate needs at least two distinct argument lists. No scientific templates or names are supplied to the search.
2. At each step it compares all single additions and removals. Calls start at the earliest available position, taking the longer span for equal starts. The best change must strictly reduce size. The search is greedy and can miss rules that only pay off together.
3. The baseline is a compact UTF-8 JSON array of sources compressed with zlib level 9. A dictionary, when present, occupies the first entry. Definitions, calls, arguments, escapes and untouched text count. The common decoder, training cost, file names and reports are outside this measure.
4. Every prefix must reconstruct byte for byte. The runner also reparses both versions of the final corpus and compares observations after each law. All **48 laws and 1,293 records** survived. Counts sum distinct records within each study.

| Objective on the same 22 studies | Original | Best found | Shortcuts |
|---|---:|---:|---:|
| Shared compressed archive | 2,891 B | 2,864 B | 2 |
| Separately compressed files and dictionary | 4,433 B | 4,433 B | 0 |
| Uncompressed JSON | 10,521 B | 8,661 B | 22 |

On Python 3.15.1 and zlib 1.2.12 the fixed pair saved 12–31 bytes across 100 seeded orderings, with a median of 22. Refitting each ordering chose the exact tolerance template 99 times and the guarded share block 48 times. An unguarded variant appeared 34 times. Compression depends on order and implementation. The stable candidate for further testing is tolerance. The evidence supports experimenting with reversible shortcuts while keeping the core at seven constructs.

## Inspect a run

`freeze.json` records the training model and hashes. `transfer.json` scores it unchanged. The progression files record additions and removals. `results.json` includes the omitted fits and both order checks. The archive directory contains a compressed packet, a readable dictionary and one experimental `.acx` body per study. To expand the packet in Python, set `run` to the printed directory as a `pathlib.Path`.

```python
from lab.cartography.extensions.grammar import unpack
from prism import ac

sources = unpack((run / "archive" / "corpus.z").read_bytes())
for source in sources:
    domain, laws = ac.parse(source)
    print(domain, len(laws))
```
