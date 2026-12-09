# Note 03 — Dictionary-Thesaurus Graph Invariance & Prism-12 Language Spec (v0.1)

*Date: 2026-12-08 · Code: `prism/graph_basis.py`, `prism/lang.py` · Tests: `tests/test_prism12.py`.*

## 1. The Stretching Principle ("2 Different Structures, 2 Meanings")

When the same underlying meaning is forced into two different structural containers (for example, a semantic graph metaphor stretched into a formal mathematical proof, or into a defensive compliance checklist), **the stretching itself is the phase distortion**.

To stop silent stretching, a common token-fundamental language must separate:
1. **The Invariant Conceptual Base** (low-frequency standing waves of the lexical neighborhood graph), from
2. **Explicit Structural / Phase Modifiers** (independent axis, scale/resolution, and generative vs. prohibitive polarity).

## 2. Dictionary + Thesaurus Node Graph Experiment

We built a 96-concept controlled dictionary-thesaurus graph across **English (`en`)**, **Spanish (`es`)**, and **German (`de`)** with **0.0% shared surface tokens** across languages, plus realistic 18% cross-lingual edge jitter and a perturbed English graph (`-15%` words deleted, `+14` brand-new neighbor synonyms attached).

For each language *independently* (zero cross-lingual supervision), we computed the lowest **12 non-trivial eigenvectors** of its normalized Graph Laplacian $L = I - D^{-1/2} A D^{-1/2}$ and measured orthogonal Procrustes subspace alignment:

| Comparison | Surface Token Overlap | 12-Dim Procrustes $R^2$ | Mean Concept Cosine | Max-Stretch Concept |
|---|---:|---:|---:|---|
| `EN` vs `EN_perturbed` (`-15%` words, `+14` synonyms) | `74.5%` | **`0.8923`** | **`0.9463`** | `c_shift` (`60.6°`) |
| `EN` vs `ES` (Spanish, `+18%` topology jitter) | **`0.0%`** | **`0.9696`** | **`0.9848`** | `c_node` (`36.6°`) |
| `EN` vs `DE` (German, `+18%` topology jitter) | **`0.0%`** | **`0.8712`** | **`0.9356`** | `c_spark` (`57.8°`) |

*Honest boundary:* This experiment validates the mechanism on a controlled 96-concept multilingual graph. The next real-world milestone is running the exact same Laplacian spectrum over an uncurated dictionary+thesaurus (e.g., Open Multilingual Wordnet across EN / ES / DE / JA) to inspect the natural eigenvalue spectrum and locate real untranslatable idioms (maximum $\Delta_{\text{stretch}}$).

## 3. Prism-12 Language Specification (v0.1)

Prism-12 represents any concept or utterance as a compact chord across **12 Fundamental Primitives** (4 triads × 3 poles), paired with explicit phase modifiers:

| Triad | Primitives | Meaning |
|---|---|---|
| **Being** | `ENT` · `SET` · `BND` | Entity/Node · System/Field · Boundary/Structure |
| **Change** | `GEN` · `TRN` · `END` | Create/Emit · Transform/Flow · Stop/Cut |
| **Relation** | `LNK` · `SEP` · `ORD` | Link/Cause · Split/Filter · Order/Time/Scale |
| **Quality** | `MAG` · `TRU` · `ERR` | Magnitude/Cost · Truth/Signal · Error/Drift |

### Wire Syntax

```text
P12[@<axis> ~<scale> <mode> | <BASE>:<weight> ...]
```

- **Axis:** `@tok` (token stream) · `@graph` (node topology) · `@time` (wall-clock / timeline) · `@event` (general)
- **Scale:** `~1` micro · `~2` meso · `~3` macro
- **Mode:** `+gen` generative/exploratory · `=spec` descriptive/exact · `-bnd` prohibitive/defensive

### Live Cross-Lingual & Stretch Output

- **English →** `P12[@tok ~2 =spec | SEP:0.60 TRU:0.56 MAG:0.32 TRN:0.28 ORD:0.22]`
- **Spanish (0% shared surface tokens) →** `P12[@tok ~2 =spec | SEP:0.60 TRU:0.56 MAG:0.32 TRN:0.28 ORD:0.22]` (`base_angle = 0.4°`)
- **German (0% shared surface tokens) →** `P12[@tok ~2 =spec | SEP:0.61 TRU:0.56 MAG:0.32 TRN:0.28 ORD:0.22]` (`base_angle = 0.5°`)
- **Structural stretch measured live:**
  - *Semantic frame → Formal math-proof frame:* **`47.3°`** (`ORD +0.47`, `ENT -0.36`, `SEP -0.24`, `axis_mismatch=True`)
  - *Semantic frame → Defensive guardrail frame:* **`70.8°`** (`END +0.69`, `LNK -0.45`, `ENT -0.41`, `TRU -0.38`)
