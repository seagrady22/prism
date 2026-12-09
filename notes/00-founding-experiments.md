# Note 00 — Founding Experiments: Token Spectroscopy & Scale Invariance

*Date: 2026-12-08 · Status: Empirical baseline (pure NumPy + stdlib, zero LLM).*

## 1. Two Pitfalls Eliminated Immediately

1. **Naive BPE / Token-ID FFT lies.** Vocabulary indices are merge-order integers, not an ordered physical coordinate. Shuffling the ID assignment destroys structure; only *frequency rank* (a proxy for unigram surprisal $I(w) = -\log_2 P(w)$) carries real signal.
2. **Cumulative bracket nesting creates a fake $1/f^2$ spectrum.** Integrating `+1` / `-1` brackets over even *randomly shuffled* tokens produces Brownian motion (`flatness = 0.14`, fake `381×` low-frequency peak). Always benchmark every spectral observable against a **token-shuffled null control** of the exact same multiset!

## 2. Exact Permutation-Normalized Symbolic Wiener–Khinchin Spectrum

Treat every token $v$ occurring $k_v \ge 2$ times in a stream of length $N$ as a zero-mean binary indicator wave $x_v[t] = \mathbf{1}[w_t = v] - k_v / N$ (100% invariant to any token-ID permutation). Under uniform random shuffling (White Gas), the exact expected circular-DFT power at every nonzero frequency $m \ge 1$ is:

$$\mathbb{E}_{\text{perm}}\bigl[|\hat{x}_v[m]|^2\bigr] = \frac{k_v(N - k_v)}{N - 1}$$

Weighting by squared self-information $I(v)^2$ and summing within four optical bands (**Red**: syntax/delimiters/indentation, **Amber**: keywords/grammar, **Cyan**: numeric/literal values, **Violet**: rare high-IDF concepts) gives a dimensionless coherence ratio $E_c(f)$ that equals **`1.00`** everywhere under random shuffling.

## 3. Empirical Results: Three Phases of Token Matter

Measured across a 15,484-token Python module, a 4,451-token architecture prose doc, a 45-object JSON array, a 90-line server log with a 9-line mid-stream error burst, and a shuffled null control:

| Stream | 2–16 tok | 64–512+ tok | Sharpest Bragg Peak | Observed Phase |
|---|---:|---:|---:|---|
| **Shuffled Python (15.5k tok null)** | `1.00×` | `0.98–1.00×` | `1.2–1.9×` | **Phase I: White Gas** |
| **JSON Array (45 objects)** | `0.83–1.18×` | Red `0.00×` | Red `171.0×` @ `P=2.2` | **Phase II: Hyperuniform Crystal** |
| **Server Log + 9-line Error Burst** | `0.66–1.81×` | Amber `0.00×` / Violet `1.82×` | Red `118.0×` @ `P=31.0` | **Crystal + Violet Lattice Defect** |
| **Python Module (15.5k tok)** | `0.85–1.00×` | Red `6.35×` / Violet `2.34×` | Red `25.1×` | **Phase III: Conceptual Cloud** |
| **Technical Prose (4.5k tok)** | `0.94–1.03×` | Red `3.70×` / Violet `1.14×` | Surprisal `6.05×` @ `P=2.8` | **Diffuse Semantic Fluid** |

### Key Takeaways
- **X-ray crystallography for logs:** Periodic logs suppress long-wavelength power to `0.00–0.02×` (hyperuniformity) while locking onto exact line period (`P=31.0` tokens). Injecting a localized failure burst breaks hyperuniformity *only* in the long-wavelength Violet band (`1.82×`), and Violet+Cyan Jensen–Shannon flux locates the burst edges automatically.
- **English carrier wave:** Conditional surprisal $I(t) = -\log_2 P(w_t \mid w_{t-1})$ exhibits a `6.05×` peak at period `2.8` tokens on prose (vs `1.53×` shuffled)—the `function-word ↔ content-word` beat.
- **20-bin Fourier Phase-Locked Chords:** Computing only the first 20 complex FFT bins for localized Violet tokens (`low_ratio >= 2.5×`) on a 15,484-token Python module recovered **21 exact chronological subsystem chords** (~140× raw-token compression, zero AST parser, zero LLM) while yielding **`0` chords** on the shuffled null control.
- **1-to-1 vs. many-to-one boundary:** Compilers enforce near 1-to-1 symbol-to-concept binding in code/schemas/logs, so exact-token phase-locking shines. Natural prose rotates pronouns and synonyms, smearing spectral power across lexical axes—showing exactly where Prism needs a lightweight **morphological / synonym-folding lens** before the FFT.

## 4. Multi-Resolution Scale Invariance ("8-Book Series vs. Children's Novel")

Measured across a 7-month software engineering commit timeline (2,653 non-merge code commits, 1,721 canonical words):
- **Time-bin invariance:** Compressing 115 daily bins → 27 weekly bins preserves **`r = 0.951`** of the cross-band correlation matrix.
- **Vocabulary-compression invariance:** Top 5 unsupervised SVD eigen-themes explain **`75.2%`** of all 7-month variance (`Top 8`: `86.2%`). Keeping just the **Top 20 canonical words (`1.2%` of vocab)** preserves **`r = 0.889`** (`Top 80` words = `4.6%` → **`r = 0.960`**) of the entire 7-month bin-to-bin semantic recurrence matrix.
- **Translation-ringing signature:** Daily `feat → fix` cross-correlation shows an asymmetric 3-day causal ringing tail (`lag -1d: +0.29` → `0d: +0.67` → `+1d: +0.51` → `+2d: +0.44` → `+3d: +0.37`), with ~60–75% of features triggering a follow-up fix on the same files within 48 hours—pointing directly at communication impedance rather than model intelligence as the dominant loss term.
