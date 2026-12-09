# lab/: research code

Ideas being tried. None of this is the product: `prism/` never imports from here, and
nothing here is needed to compress files or run the hub.

Each module has tests in `lab/tests/`, which run with the main suite. A passing test shows
the code does what it says on the inputs the test gives it, not that the idea behind it
holds in general. The write-ups in [`notes/`](../notes/README.md) are ideas and working
logs, not results.

| Module | What it tries |
|---|---|
| `spectrum.py` | Frequency spectra of a text's tokens, low-frequency "phase chords", and the phase delta between a text and its translation. |
| `envelope.py` | Per-band gain curves over a task's life (ADSR), one band's contour shaping another, and sidechain ducking of a signal. |
| `knobs.py` | Lets an agent turn per-band gains on a session, logging each turn (metadata only) to `.prism_hub/telemetry/knobs.jsonl`. `python -m lab.knobs turn\|hydrate\|outcome\|analyze\|review`. |
| `fluid.py` | An ASCII fluid animation of tokens moving through the bands. `python -m lab.fluid --repo . --scene prism`. |
| `graph_basis.py`, `lang.py`, `grammar.py` | A 12-concept basis from a dictionary graph's Laplacian, and a small language and grammar built on it. |
| `rationals.py` | Prime-factorized rationals as semantic coordinates. |
| `wordnet_lab.py`, `wordnet_duolingo.py` | The graph experiments on Open Multilingual WordNet data (EN, ES, FR, JA), read from `.wn_data/` at the repo root. |

## Running it

```bash
pip install -e ".[dev,lab]"     # numpy
pip install -e ".[wordnet]"     # scipy and wn, for the WordNet experiments
pytest lab/tests
```
