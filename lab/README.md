# lab/: research code

Ideas being tried. None of this is the product: `prism/` never imports from here, and
nothing here is needed to compress files or run the hub.

Each module has tests in `lab/tests/`, which run with the main suite. A passing test shows
the code does what it says on the inputs the test gives it, not that the idea behind it
holds in general. The write-ups in [`notes/`](../notes/README.md) are ideas and working
logs, not results.

| Module | What it tries |
|---|---|
| `spectrum.py` | Multi-resolution token spectroscopy (4-band Optical, 7-band ROYGBIV, and 12-Pole Semantic Primes), low-frequency "phase chords", prompt translation phase delta, and zero-LLM 12-pole structural rework risk (`assess_rework_risk`, `assess_slice_rework_risk`). |
| `envelope.py` | Per-band gain curves over a task's life (ADSR), one band's contour shaping another (`Env(A) * B`), and sidechain ducking of a signal. |
| `knobs.py` | Live agent Knob Deck (12-band EQ, ADSR phase, U-curve expert routing, cross-family skeptic rotation, FrugalGPT escalation, mechanical gate verification, `OVER_COMP_TAX` detection, 4-strategy rework risk simulator, and sortable Problem/Solution/Human-Intuition leaderboard), logging metadata only (`0600`) to `.prism_hub/telemetry/knobs.jsonl`. `python -m lab.knobs turn\|hydrate\|gate\|outcome\|analyze\|risk\|review`. |
| `fluid.py` | Truecolor ASCII fluid physics lab of tokens flowing through selectable 4-, 7-, or 12-band chambers, multiband limiter pistons, sidechain ducking, and cross-bin wave tanks. `python -m lab.fluid --repo . --scene prism --bands 12`. |
| `graph_basis.py`, `lang.py`, `grammar.py` | A 12-concept basis from a dictionary graph's Laplacian, plus a directional cross-lingual grammar (`EN`/`ES`/`FR`/`JA`) built on it. |
| `rationals.py` | Prime-factorized rationals, Stern–Brocot frequency snapping, and non-commutative continued-fraction sentences. |
| `wordnet_lab.py`, `wordnet_duolingo.py` | Real 4-language Open Multilingual WordNet 1.4 (`EN`, `ES`, `FR`, `JA`) Graph Laplacian & k-core experiments, read from `.wn_data/` at the repo root. |
| `libticket.py`, `libagreement.py` | Typed algebraic ticket DAG (`libticket`) and 3D+4D linker-style governance engine (`libagreement`) pilots with standalone invariant test suites. |
| `cpp_study.py`, `cross_domain_study.py` | Old vs. Modern C++20 Three-Space (`OOP → ASM → Binary`) entropy & $P_4$ study ([Note 13](../notes/13-cpp-asm-binary-case-study.md)) and 6-domain longitudinal $N \to P$ + `EN ↔ Latin ↔ Kanji` probe ([Note 14](../notes/14-cross-domain-n-to-p-and-language-probe.md)). |
| `evolution_matrix.py` | Pure-stdlib `v0 → vN` longitudinal evolution runner across isolated `git archive` snapshots, 2×2 Language Breadth × Skeptic Hardening factorial, and pipeline feature ablations ([`docs/PRISM_EVOLUTION_MATRIX.md`](../docs/PRISM_EVOLUTION_MATRIX.md)). `python3 -m lab.evolution_matrix --repo . --md-out docs/PRISM_EVOLUTION_MATRIX.md`. |

## Running it

```bash
pip install -e ".[dev,lab]"     # numpy
pip install -e ".[wordnet]"     # scipy and wn, for the WordNet experiments
pytest lab/tests -v
```
