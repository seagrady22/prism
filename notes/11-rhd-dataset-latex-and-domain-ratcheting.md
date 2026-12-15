# Note 11 — Rabbit-Hole Detection (RHD), LaTeX Spectroscopy, Formalisms & Domain Ratcheting

*Date: 2026-12-10 · Status: Measured empirical study (349-ticket real repo dataset, zero private logs; Apple Silicon CPU, 0 LLM calls) · Touches: [`prism/skeleton.py`](../prism/skeleton.py) (`extract_latex_skeleton`), [`lab/spectrum.py`](../lab/spectrum.py) (LaTeX tokenization, 12-pole math mapping, `measure_carrier_payload_ringing`).*

> *"A rabbit hole is when we dump tokens into proving assumptions that are already widely accepted, or chasing completeness on inherently deep/unbounded problems. Requirements bound infinite sets down to finite acceptance criteria."*

---

## 1. Empirical RHD Dataset Findings (349 Real Tickets, Zero-Leakage Controls)

We built a labeled binary dataset from committed git history (`N = 349` tickets: `94` bounced/multi-read, `63` strict multi-bounce / `3+`-read spirals, `255` clean 1-shot landings) and ran Prism's zero-LLM CPU analyzers (`17.5 s` total, `50 ms/ticket`, `0` LLM calls). Crucially, we ran **strict zero-leakage and length-control audits** to kill two tempting confounders before drawing conclusions.

### A. Pre-Build Signal: Target Code Boundary Walls (`code_bnd`) Predict a `3.28×` Lift
Reading target source files at each ticket's **birth commit** (excluding `87` retrospective birth-on-ship entries; `N = 136` strict zero-leakage tickets with linked source code), Prism's 12-pole `BND` density produced a clean monotonic staircase (`AUC = 0.683`, 5-fold OOF `AUC = 0.640`):

| Pre-Build `code_bnd` Quartile | Tickets | Rabbit-Hole Rate (`RHD=1`) | Strict Multi-Bounce Rate |
| :--- | :---: | :---: | :---: |
| **Q1 (`3.75% – 5.79%`)** — thin walls | 34 | **67.6%** (`23/34`) | **47.1%** (`16/34`) |
| **Q2 (`5.79% – 6.99%`)** | 34 | **44.1%** (`15/34`) | **29.4%** (`10/34`) |
| **Q3 (`7.03% – 7.91%`)** | 34 | **44.1%** (`15/34`) | **26.5%** (`9/34`) |
| **Q4 (`7.94% – 15.74%`)** — strong walls | 34 | **20.6%** (`7/34`) | **17.6%** (`6/34`) |

- **Second strongest code predictor:** `code_err` (explicit existing refusal/error paths, inverted `AUC = 0.650`). Rabbit-hole targets also clustered in **`MODEL`** files (`1.36×` lift) vs. **`CONTRACT`** (`0.77×`).
- **Why pure `code_bnd` (`0.683`) beat composite `R_rework` (`0.571`):** Branching/ordering pressure (`SEP+ORD+END`) was completely flat between rabbit holes and clean landings (`8.1%` vs. `8.2%`, `AUC = 0.477`). Ordinary 48h code churn is driven by control-flow complexity; **agentic rabbit holes happen when agents and skeptics walk into thin-walled (`low BND`) code with few explicit refusals (`low ERR`)**.
- **Pre-build ticket prose alone was near-random:** Once retrospective birth-on-ship tickets were excluded (`N = 182`), pre-claim ticket prose alone achieved 5-fold OOF `AUC = 0.486` (`done_when_words = 0.575`, universal quantifiers `0.548`). The rabbit hole lives in the **collision between the requirement and thin-walled target code**.
- **Cost asymmetry (`N = 87` costed subset):** Rabbit-hole tickets carried slightly *lower* upfront estimates (`$10.00` vs. `$12.00` median) yet cost nearly `2×` as much (`$15.57` vs. `$8.39`; `1.25×` vs. `0.72×` estimate).
- **Corpus compression (`prism.skeleton`):** All 349 story files (`1.67 MB`, `~418k` raw tokens) compressed to `84 KB` (`~21k` tokens) = **`19.83×` compression** on CPU.

### B. Mid-Flight Drift & A Real `compute_phase_delta` Length Confounder Caught
- **Confounder caught:** On raw unclipped execution logs, `intent_preservation_pct` falsely scored `AUC = 0.883` (`0.929` strict) *higher* on rabbit holes purely because 5-round stories grow `5×` longer and cover more of `text_a`'s vocabulary.
- **Length-controlled to the exact first 120 words of execution (`N = 162`):** `intent_preservation_pct` flipped to the true physical direction (**lower** on RHD: `26.6%` vs. `30.3%`), and three genuine Round-1 drift signals emerged:
  1. **Process/workflow swell (`clip_proc_delta`):** `+9.1%` on rabbit holes vs. `-1.4%` on clean landings (`10.5`-point gap, `AUC = 0.643`).
  2. **Lexical JSD divergence (`clip_jsd`):** `0.678` vs. `0.636` bits (`AUC = 0.626`).
  3. **Signal-to-Overhead SNR shift (`clip_snr_delta`):** `-0.2 dB` vs. `+1.6 dB` (`AUC = 0.617`).

---

## 2. LaTeX Spectroscopy, Carrier-vs-Payload Ringing & Six-Formalism Benchmark

Testing whether replacing Markdown story/spec logs with LaTeX, Typed Python, Typed Functional ($\lambda_\to$), Untyped $\lambda$-calculus, or Pure Type-3 Regex improves RHD detection revealed two distinct mechanisms:

1. **Wrapping variable-length English prose in LaTeX does *not* induce octave ringing** (`violet` mid-octave unchanged at `0.97–1.09`, `1.17×` token overhead) — variable paragraph strides smear Fourier harmonics into white noise regardless of syntax. *(Both formats already showed a **low-frequency `512+` macro-coherence drop** on spirals: `ENT 512+` `1.61` Clean vs. `1.36` RHD; `TRU 512+` `1.23` vs. `1.04`.)*
2. **Fixed-cadence symbolic frames + LaTeX-aware Prism (`measure_carrier_payload_ringing`) cleanly separate cyclic rabbit holes from convergent multi-step work:**

### Part A — Spec Boundary Strength (Same 2 Real Specs Encoded in 6 Formalisms)

| Formalism | Est. Tokens | Sem. Tokens | Prism `BND%` | `TRU+MAG%` | `R_rew` | Expresses Arithmetic & Exhaustiveness? |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Typed Functional / $\lambda_\to$** *(Haskell/Lean ADT)* | 150 | **76** | **32.9%** | 11.8% | **0.00** | Yes — strongly normalizing & exhaustive |
| **Typed Python** *(`Literal` + `@dataclass` + `assert`)* | 209 | 106 | **26.4%** | **14.1%** | 0.10 | Yes — directly executable in `pytest` |
| **LaTeX Math** *(`\forall`, `\in`, `\notin`, `\vdash`)* | 174 | 89 | 18.0% | 13.5% | 0.41 | Yes — symbolic, exposes unbounded $D = \Sigma^*$ |
| **English Markdown** *(baseline)* | 149 | 97 | 10.3% | 6.2% | 0.18 | Fuzzy prose — no type/exhaustiveness wall |
| **Pure Type-3 Regex** *(DFA / RE2 subset)* | **74** | **50** | 10.0% | 8.0% | 0.73 | **No** — finite tag grammar only (decidable $O(n)$) |
| **Untyped Lambda Calculus** *(pure `(lambda ...)`)* | 81 | 53 | **3.8%** | 5.7% | 0.00 | Turing-complete — admits $\Omega = (\lambda x.\,x\,x)(\lambda x.\,x\,x)$ |

### Part B — Fixed-Cadence 6-Round Ringing Separation (Rabbit Hole vs. Convergent Real Chain)

| Formalism | RHD Carrier / Payload Peak | RHD Repeat% | RHD Ring? | Conv. Carrier / Payload Peak | Conv. Repeat% | Conv. Ring? |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **LaTeX Symbolic Frames** (`\round{k} \domain{...}`) | `22.0×` / `6.2×` | **100.0%** | `True` | `22.0×` / **`0.0×`** | **0.0%** | **`False`** |
| **Typed FP Positional** (`Round k AstGuard ...`) | `5.3×` / `6.4×` | 100.0% | `True` | `5.3×` / `6.4×` | 16.7% | `False` |
| **Untyped S-Expr** (`(round k (...))`) | `9.0×` / `6.3×` | 100.0% | `True` | `9.0×` / `6.3×` | 16.7% | `False` |
| **Structured Markdown** (`- Round k: ...`) | `6.1×` / `6.3×` | 100.0% | `True` | `6.1×` / `6.3×` | 37.5% | `False` |
| **Typed Python Kwargs** (`RoundEvent(domain=...)`) | `19.8×` / `6.1×` | 100.0% | `True` | `19.8×` / `6.1×` | **58.3%** | **`True` (FP!)** |

- **Key lexical finding:** LaTeX's `\` command prefix creates an unambiguous firewall between the structural carrier (`\round`, `\domain`, `\fault`) and the semantic payload (`ast_guard` vs. `corliss_sand`), whereas Python keyword argument names (`domain=`, `target=`, `fault=`) look lexically identical to domain identifiers and bleed into the payload channel.
- **Lambda calculus takeaway:** *Untyped* $\lambda$-calculus (`BND = 3.8%`) is Turing-complete and undecidable (admitting infinite $\Omega$ loops); **Simply-Typed / Strongly-Normalizing $\lambda_\to$** (`BND = 32.9%`, `R_rew = 0.00`) bans $\Omega$ and makes omitted cases compile-time errors.

---

## 3. Regex Pre-Typing vs. Zero-Regex Positional Space & Closed-World Domain Ratcheting

Testing an 11-rule pure-regex pre-typer against a **zero-regex positional syntactic+semantic vector space** (`lag ±1..3` neighbor geometry around each variable) across `148` zero-leakage code slices (`15,788` distinct Python variables):

- **Positional space agreement:** **`14,050 / 15,788` (`89.0%`)** globally (`90.9%–93.8%` on core billing modules) — confirming that local type information is already encoded geometrically in positional token neighborhoods without writing regex rules.
- **Dark-matter residual (`rx_unresolved_rate`):** Variables neither explicitly annotated nor locally inferable were **`3.8×` higher on rabbit-hole code** (`12.9%` vs. `3.4%`, `AUC = 0.591`), directly pinpointing the exact untyped parameters at the center of real historical spirals (`unit`, `from_unit`, `to_unit`, `lunch_seconds`, `pieces`, `roster`).
- **The `100%`-typed Python plot twist:** Nominal AST annotation coverage (`ast_typed_rate`) was U-shaped (`AUC = 0.520`; `Q4 = 100%` typed jumped back up to `45.9%` RHD), because annotating open-world prose or unbounded numbers as `text: str` ($\Sigma^*$) or `qty: float` (`NaN`/`1e308`) satisfies a type checker without creating a finite boundary wall — whereas Prism's `code_bnd` (`0.680`) and positional finite-literal checks (`pos_lit_rate`, `0.600`) capture actual **finite-domain walls**.

### Resulting Practice: Closed-World Domain Ratcheting
1. **Scan existing real data** (read-only) for the exact finite set, bounded range, or conversion tuples that actually occur.
2. **Cap & tag at the entry boundary** (`Literal`, `Enum`, frozen `@dataclass`, finite lookup table) — loud visible exception in batch/build code, tag-and-quarantine alert on live user doors.
3. **Expand only when a real input trips the tag** — never pre-build speculative algebra for unseen elements of $\Sigma^*$ or IEEE-754 extremes (`1e308`, `NaN`).

---

## 4. Open Leads to Revisit
- Length-normalizing `intent_preservation_pct` in `lab/spectrum.py:compute_phase_delta` and exposing a dedicated **Wall-Deficit (`low BND + low ERR`)** score alongside `R_rework`.
- Building a tiny `libticket` prototype: tickets as compiled typed values in a functional DAG with its own unit-test lib rather than prose parsed by regexes.
- Running a read-only **Black-Hole Census** over legacy Python subpackages (`code_bnd` + positional dark-matter + Cython `-a` yellow heatmap) to prioritize high-leverage ratchets.
