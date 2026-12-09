# Prism

**Pass raw token streams ("white light") through a mathematical prism to separate syntax, schema, concepts, and translation error—on modest local CPUs, without a data center.**

## Core Thesis

1. **Tokens behave like white light.** Every raw stream of text, code, logs, or prompts mixes multiple orthogonal signals: low-entropy syntactic carrier waves, periodic schema crystals, localized conceptual bursts, and governance/protocol overhead.
2. **Permutation-normalized spectroscopy reveals three phases of token matter.** Taking the Symbolic Wiener–Khinchin spectrum over one-hot token indicator waves (invariant to arbitrary BPE token-ID numbering, normalized so shuffled noise equals `1.00×` everywhere) separates streams cleanly into:
   - **Phase I — White Gas** (shuffled / orderless noise: flat `1.00×` across all wavelengths).
   - **Phase II — Hyperuniform Crystal** (structured JSON, logs, tables: long-wavelength power collapses toward `0.00×` while energy locks into sharp harmonic Bragg peaks at the exact record period; anomalies appear as long-wavelength Violet crystal defects).
   - **Phase III — Conceptual Cloud** (source code & multi-topic specs: rare high-IDF concepts oscillate in localized low-frequency envelopes; grouping tokens by low-frequency Fourier phase recovers exact functional subsystems with zero AST parser and zero LLM).
3. **Scale invariance ("8-book series vs. children's novel").** Across real multi-month engineering timelines, the core semantic correlation structure shines through at every binning resolution—preserving `r ≥ 0.89–0.96` even after discarding 95–99% of vocabulary.
4. **Closing the human↔LLM communication gap is an impedance-matching problem.** Before retraining models, we can measure the exact **channel rotation angle ($\theta$)**, **signal-to-overhead SNR drop (dB)**, **spatial envelope phase shift ($\Delta\phi$)**, and **polarity flip** introduced whenever human intent is translated into prompts and code.

## Layout

- [`prism/spectrum.py`](prism/spectrum.py) — Pure-NumPy token spectroscopy (`octave_spectrum`, `extract_phase_chords`, `compute_phase_delta`).
- [`prism/graph_basis.py`](prism/graph_basis.py) — Dictionary+thesaurus node graph → 12-concept normalized Laplacian spectral basis & cross-language Procrustes invariance (`build_language_graph`, `perturb_graph`, `measure_base_invariance`).
- [`prism/lang.py`](prism/lang.py) — **Prism-12** lexical encoder/decoder (`P12[@axis ~scale mode | 12-base chord]`) and structural stretch meter (`PrismLanguage`, `StretchDelta`).
- [`prism/grammar.py`](prism/grammar.py) — **Prism-12 Compositional Sentence Grammar** (`Subject --[Predicate @axis ~scale mode]--> Object :: Context`) supporting SVO (`EN`/`ES`/`FR`) and SOV (`JA`) across Duolingo-style curriculum tiers (`Tier 1 Novice` → `Tier 2 Systems`), role-swap detection, wire parser, and multi-clause trees.
- [`prism/rationals.py`](prism/rationals.py) — **Prime-Rational Semantic Algebra** mapping irreducible primes to semantic atoms (`SemanticRational`), Stern–Brocot smallest-rational frequency snapping (`snap_frequency`), and non-commutative continued-fraction sentence encoding (`encode_cf_sentence` / `decode_cf_sentence`).
- [`prism/envelope.py`](prism/envelope.py) — **12-Band SE Chromatic EQ, ADSR Envelopes, Cross-Bin Enveloping, Sidechain Ducking & Multiband Compression** (`SE_TWELVE_BINS`, `EQProfile`, `ADSRCurve`, `cross_envelop_signal`, `sidechain_compress_signal`, `multiband_compress_bands`).
- [`prism/skeleton.py`](prism/skeleton.py) — **Pre-LLM Token Skeleton & On-Demand Span Hydrator** (`extract_python_skeleton`, `extract_markdown_skeleton`, `assign_relative_tiers`, `compress_skeleton`, `hydrate_spans`, `render_skeleton`).
- [`prism/hub.py`](prism/hub.py) — **Prism Hub: Local Node Broker & Hyper/tmux CLI** (`NodeBroker`, `make_http_server`, `render_hyper_workspace_script`) routing minimal multiband+sidechain compressed nodes to ephemeral Claude and Antigravity worker slots with a unified `ASK:` user-input queue.
- [`prism/wordnet_lab.py`](prism/wordnet_lab.py) & [`prism/wordnet_duolingo.py`](prism/wordnet_duolingo.py) — Real 4-language Open Multilingual Wordnet 1.4 (`omw-en`, `omw-es`, `omw-fr`, `omw-ja`) Graph Laplacian experiments comparing raw 117k taxonomies vs Duolingo Novice Core shells.
- [`notes/00-founding-experiments.md`](notes/00-founding-experiments.md) — Founding empirical experiments (Experiments 1–4 + multi-resolution scale invariance).
- [`notes/01-translation-phase-delta.md`](notes/01-translation-phase-delta.md) — Exercise #1: Measuring the spectral phase delta of a real human → translator-LLM → builder-LLM handoff.
- [`notes/02-proof-sketch-and-falsification.md`](notes/02-proof-sketch-and-falsification.md) — Free-form proof sketch (Lemmas 1–3) + the 3 decisive falsification tests.
- [`notes/03-dictionary-graph-and-prism12-language.md`](notes/03-dictionary-graph-and-prism12-language.md) — Controlled 96-concept graph invariance across EN/ES/DE and Prism-12 language spec v0.1.
- [`notes/04-real-wordnet-and-compositional-grammar.md`](notes/04-real-wordnet-and-compositional-grammar.md) — Real 347k-word 4-language WordNet results (Duolingo Novice Core breakthrough) & compositional sentence grammar.
- [`notes/05-primes-rationals-and-semantic-compression.md`](notes/05-primes-rationals-and-semantic-compression.md) — Primes as orthogonal semantic atoms, Stern–Brocot smallest-rational compression, and non-commutative continued-fraction sentences.
- [`notes/06-twelve-band-eq-and-enveloping.md`](notes/06-twelve-band-eq-and-enveloping.md) — 12-band Major/Minor SE spectrum, L-shape attenuation vs rectangular bounding boxes, ADSR temporal envelopes, and cross-bin enveloping.
- [`notes/07-skeletons-sidechaining-and-multiband.md`](notes/07-skeletons-sidechaining-and-multiband.md) — Pre-LLM Token Skeletons, relative layer ranking, multiband limiting, sidechain ducking, and exact-span hydration.
- [`tests/`](tests/) — Unit tests (`test_spectrum.py`, `test_prism12.py`, `test_grammar.py`, `test_rationals.py`, `test_envelope.py`, `test_skeleton.py`, `test_hub.py`).

## Quick Start

```python
from prism import tokenize, octave_spectrum, extract_phase_chords, compute_phase_delta

tokens = tokenize(open("example.py").read())
spec = octave_spectrum(tokens)       # Shuffled null == 1.00 across all octaves
chords = extract_phase_chords(tokens) # Phase-locked conceptual spine (zero LLM)
```

### Hyper + tmux Control Deck (Claude + Antigravity)

```bash
python3 -m prism.hub hyper --repo . --out .prism_hub/launch_hyper.sh
.prism_hub/launch_hyper.sh
```
