# Semantic Mathematics & The Practicality of Understanding Prism Binning

> **Navigation:** [Docs Hub](README.md) · [How Prism Works](how-prism-works.md) · [Operator Runbook](running-and-working-with-prism.md) · [Agents & MCP](agents-and-mcp-architecture.md) · [ASCII Fluid Lab](ascii-fluid-generator.md) · [Why C++ & Benchmarks](cpp-and-benchmarks.md) · [Glossary](glossary.md) · [Roadmap](ROADMAP.md)

Every heuristic in Prism is backed by an explicit mathematical transform — mostly borrowed from [digital signal processing](https://en.wikipedia.org/wiki/Digital_signal_processing), [audio dynamics processing](https://en.wikipedia.org/wiki/Dynamic_range_compression), and [information theory](https://en.wikipedia.org/wiki/Information_theory) — and **every transform answers a practical engineering question**.

This guide walks through both halves:
- **Part I:** The exact hyperlinked mathematics inside [`prism/bands.py`](../prism/bands.py), [`prism/skeleton.py`](../prism/skeleton.py), [`lab/spectrum.py`](../lab/spectrum.py), [`lab/envelope.py`](../lab/envelope.py), and [`lab/cpp_study.py`](../lab/cpp_study.py).
- **Part II:** **The practicality of understanding Prism binning** — how reading your bins prevents rework loops, exposes rabbit holes and dark-matter parameters, catches Markdown ringing, and predicts C++/WASM performance before you write code.

---

## Part I — Hyperlinked Mathematical Foundations

### 1. 12-Band Semantic Binning & Piecewise Multiband Compression

**Source:** [`prism/bands.py`](../prism/bands.py) · **Math foundation:** [Multiband Dynamic Range Compression](https://en.wikipedia.org/wiki/Dynamic_range_compression#Multiband_compression) & [Piecewise Linear Transfer Functions](https://en.wikipedia.org/wiki/Piecewise_linear_function)

Flat context truncation multiplies every file by the same factor — crushing a 40-line interface contract just as hard as a 4,000-line deployment runbook. Prism instead partitions a codebase into **12 chromatic Software-Engineering bands** arranged as **6 Major / Minor pairs** (`SE_MAJOR_MINOR_PAIRS`):
- **Major bands (Solo space):** implementation bodies, views, architecture prose, glue, operations.
- **Minor bands (Form & Seams):** data types, public API contracts, unit invariants, domain rules, integration boundaries.

For each band $b$ with raw token load $r_b \ge 0$, threshold $\tau_b$, compression ratio $\rho_b \ge 1$, and hard ceiling $\text{ceil}_b$, the dry multiband transfer function (`multiband_compress_bands`) is:

$$C_b(r_b) = \min\!\left(\text{ceil}_b,\; \begin{cases} r_b & \text{if } r_b \le \tau_b \\ \operatorname{round}\!\left(\tau_b + \dfrac{r_b - \tau_b}{\rho_b}\right) & \text{if } r_b > \tau_b \end{cases}\right)$$

#### Default 12-Band Rack (`DEFAULT_MULTIBAND_RACK`)

| Register | Band | Role | Pair Partner | Threshold $\tau_b$ | Ratio $\rho_b$ | Ceiling $\text{ceil}_b$ | Practical Behavior |
|---|---|---|---|---:|---:|---:|---|
| **Air (Form)** | `CONTRACT` | Minor (Seam) | `CONTROLLER` | `3,000` | `1.15:1` | `8,000` | Almost untouched — protects API/ABI boundaries |
| **Air (Form)** | `TYPES` | Minor (Seam) | `MODEL` | `3,000` | `1.20:1` | `8,000` | Preserves schemas, enums, dataclasses, structs |
| **Air (Form)** | `UNIT` | Minor (Seam) | `VIEW` | `4,000` | `1.50:1` | `10,000` | Protects unit assertions and invariant checks |
| **Mid** | `DOMAIN` | Minor (Seam) | `ARCH` | `4,000` | `3.00:1` | `10,000` | Keeps core domain rules legible |
| **Mid** | `MODEL` | Major (Impl) | `TYPES` | `6,000` | `3.00:1` | `16,000` | Moderate squeeze on large business-logic bodies |
| **Mid** | `CONTROLLER` | Major (Impl) | `CONTRACT` | `6,000` | `3.50:1` | `16,000` | Keeps route/orchestration structure, trims bulk |
| **Mid** | `VIEW` | Major (Impl) | `UNIT` | `5,000` | `3.50:1` | `14,000` | Compresses repetitive templates/markup |
| **Mid** | `ARCH` | Major (Docs) | `DOMAIN` | `3,000` | `4.00:1` | `8,000` | Summarizes architecture narratives to map level |
| **Sub (Limiter)** | `INTERACTION` | Major (Glue) | `INTEGRATION` | `2,500` | `8.00:1` | `6,000` | Heavy compression on wiring/glue boilerplate |
| **Sub (Limiter)** | `INTEGRATION` | Minor (Glue) | `INTERACTION` | `2,500` | `8.00:1` | `6,000` | Heavy compression on integration harnesses |
| **Sub (Limiter)** | `DEVOPS` | Major (Ops) | `PROCESS` | `1,500` | `12.00:1` | `3,500` | Brickwall limiter on CI/Docker/deploy scripts |
| **Sub (Limiter)** | `PROCESS` | Minor (Ops) | `DEVOPS` | `1,000` | `12.00:1` | `2,500` | Brickwall limiter on verbose process runbooks |

---

### 2. Soft-Knee tanh Saturation & Warm Contours (`[contour]`)

**Source:** [`lab/envelope.py::soft_saturate_bands`](../lab/envelope.py), [`prism/skeleton.py::extract_warm_contour`](../prism/skeleton.py) · **Math foundation:** [Hyperbolic Tangent Saturation](https://en.wikipedia.org/wiki/Hyperbolic_functions) & [Soft-Knee Audio Compression](https://en.wikipedia.org/wiki/Dynamic_range_compression#Hard_and_soft_knees)

Hard-knee compression creates a cliff: an entry is either `[full]` (expensive) or `[stub]` (a one-line signature that drops every guard clause inside the function body). Setting `--warmth` $w \in (0, 1]$ rounds off that cliff using a monotone $\tanh$ saturation curve with drive $d \in [0.25, 4.0]$:

$$u_b = \frac{r_b \cdot d}{\text{ceil}_b}, \qquad S_b^{\text{soft}}(r_b) = \min\!\big(r_b,\; \text{ceil}_b \tanh(u_b)\big)$$

$$S_b(r_b; w) = \operatorname{round}\!\Big((1 - w)\,C_b(r_b) + w\,S_b^{\text{soft}}(r_b)\Big)$$

The **harmonic glow** — how deeply band $b$ is engaging soft-knee compression (which drives both the `[contour]` tier and the orange/gold warmth halo in `lab/fluid.py`) — is:

$$G_b = \operatorname{clamp}_{[0,1]}\!\left(\left(1 - \frac{\tanh(u_b)}{u_b}\right)(0.35 + 0.65w)\right)$$

Because $\lim_{u \to 0} \frac{\tanh u}{u} = 1$, bands well below their ceiling have $G_b \approx 0$ (linear pass-through), while saturated bands glow smoothly toward $1$ and promote medium-ranked functions into **`[contour]`** — a deterministic 4th resolution tier that keeps exact `assert`, `raise`, boundary `if`, SQL `CONSTRAINT`, and `return` lines plus `# glue: <->` call-graph edges verbatim.

---

### 3. Log-Spaced Octave Binning & Permutation-Normalized Wiener–Khinchin Spectrum

**Source:** [`lab/spectrum.py::octave_spectrum`](../lab/spectrum.py), [`lab/spectrum.py::extract_phase_chords`](../lab/spectrum.py) · **Math foundation:** [Wiener–Khinchin Theorem](https://en.wikipedia.org/wiki/Wiener%E2%80%93Khinchin_theorem), [Discrete Fourier Transform (FFT)](https://en.wikipedia.org/wiki/Fast_Fourier_transform), [Hypergeometric / Random-Permutation Variance](https://en.wikipedia.org/wiki/Hypergeometric_distribution), and [Self-Information](https://en.wikipedia.org/wiki/Information_content)

To measure *where* structure lives across spatial scales in a token stream of length $n$ (without being fooled by raw word frequency), Prism represents every token type $t$ appearing $k$ times ($2 \le k < n$) at indices $I_t \subset \{0, \dots, n-1\}$ as a zero-mean indicator signal:

$$x_t[i] = \mathbf{1}_{i \in I_t} - \frac{k}{n}, \qquad X_t(f) = \operatorname{rFFT}(x_t)(f)$$

Under the exact random-permutation null hypothesis (a uniformly shuffled "white gas" of the exact same multiset of tokens), every non-DC Fourier bin has exact expected power:

$$E_{\text{null}}(t) = \frac{k(n - k)}{n - 1}$$

Weighting each token by its squared self-information $w_t = -\log_2(k/n)$, the normalized power of band $b$ over a log-spaced spatial period octave $[p_{\text{lo}}, p_{\text{hi}})$ (corresponding to frequency $f \in [1/p_{\text{hi}}, 1/p_{\text{lo}})$) is:

$$P_b(p_{\text{lo}}, p_{\text{hi}}) = \frac{\sum_{f \in [1/p_{\text{hi}},\, 1/p_{\text{lo}})} \sum_{t \in b} w_t^2\, |X_t(f)|^2}{\sum_{f \in [1/p_{\text{hi}},\, 1/p_{\text{lo}})} \sum_{t \in b} w_t^2\, E_{\text{null}}(t)}$$

Prism bins spatial wavelengths into **8 log-spaced octaves**:

| Octave Bin (tokens/cycle) | What Lives at This Spatial Scale |
|---|---|
| `2-4` | Local syntactic pairs, delimiters, alternating formatting (`| col | col |`, `a, b`) |
| `4-8` | Expressions, function arguments, short call chains |
| `8-16` | Statements, guard clauses, list rows |
| `16-32` | Short helper functions, Markdown list groups |
| `32-64` | Medium methods, control-flow blocks |
| `64-128` | Classes, cohesive domain sections |
| `128-512` | Module-level architecture, multi-section prose |
| `512+` | Document-wide narrative arcs & phase-locked **Violet conceptual chords** (`extract_phase_chords`) |

**Key property:** A randomly shuffled token stream scores **`1.00×`** across every band and every octave. Values **`> 1.00×`** prove genuine spatial clustering at that wavelength; values **`< 1.00×`** prove anti-clustering (periodic repulsion).

---

### 4. 12-Pole Semantic Primes & Rework Risk ($R_{\text{rework}}$)

**Source:** [`lab/spectrum.py::assess_rework_risk`](../lab/spectrum.py), [`lab/knobs.py::REWORK_KNOB_PRESETS`](../lab/knobs.py) · **Math foundation:** [Prime Number Indexing](https://en.wikipedia.org/wiki/Prime_number) & [Spectral Ratio Classifiers](https://en.wikipedia.org/wiki/Spectral_density)

Beyond the 4-band optical split and 7-band ROYGBIV split, Prism's 12-band semantic microscope maps tokens onto **12 prime-indexed semantic poles** (`p2` through `p37`), separating structural seams from branching/ordering glue:
- **High-risk branching/ordering poles:** `SEP` (separators/branching), `ORD` (ordering/sequencing), `END` (terminators/exits).
- **Anchoring boundary pole:** `BND` (explicit structural boundaries — type annotations, scopes, explicit contracts, LaTeX definitions).
- **Invariant / verification poles:** `MAG` (magnitude/quantity bounds) and `TRU` (truth/assertion checks).

Before compressing a slice, Prism predicts its **Over-Compression Rework Risk**:

$$R_{\text{rework}} = \frac{\text{SEP} + \text{ORD} + \text{END}}{\text{BND} + 0.01}$$

| Slice Family | `low` Tier | `elevated` Tier | `high` Tier | Recommended Starting Preset |
|---|---:|---:|---:|---|
| **Backend (`.py`, `.rs`, `.sql`, `.cpp`)** | $R < 0.75$ | $0.75 \le R < 1.35$ | $R \ge 1.35$ | `lean_pocket` → `warm_contour` / `seam_shield` → `decompressed_focus` / `surgical_duck` |
| **Frontend (`.ts`, `.tsx`, `.js`, `.jsx`)** | $R < 0.30$ | $0.30 \le R < 0.60$ | $R \ge 0.60$ | Calibrated tighter because JSX/TS syntax carries higher intrinsic `BND` density |

Prism also raises a **`mag_tru_deficit`** flag whenever a slice has $n \ge 40$ tokens and $\text{MAG} + \text{TRU} < 0.055$, warning that the code contains very few explicit bounds or assertions and therefore needs higher seam protection.

#### The 5 Rework-Adaptive Presets (`REWORK_KNOB_PRESETS`)

1. **`lean_pocket`** — High compression for low-risk, well-bounded slices (`R` low).
2. **`seam_shield`** — Keeps `TYPES`/`CONTRACT`/`UNIT` boosted while compressing implementation bodies.
3. **`warm_contour`** — Engages soft-knee warmth (`[contour]`) so verbatim guard/assert/return lines survive inside compressed bodies.
4. **`decompressed_focus`** — Loosens ceilings globally on high-risk slices to prevent an `8×` `fix → fix` loop.
5. **`surgical_duck`** — Hard sidechain ducks non-focus files to `[addr]` while keeping the exact failing target + 1-hop neighbors lossless.

---

### 5. Sidechain Ducking, Cross-Bin Enveloping & Note-09 Rhythmic Pumping

**Source:** [`lab/envelope.py`](../lab/envelope.py), [Note 09](../notes/09-improv-and-tempo.md) · **Math foundation:** [Envelope Detector (Attack/Release IIR Filter)](https://en.wikipedia.org/wiki/Envelope_detector), [Amplitude Modulation & Sidebands](https://en.wikipedia.org/wiki/Amplitude_modulation), and [Decibel Gain Reduction](https://en.wikipedia.org/wiki/Decibel)

#### Sidechain Gain Curve (`sidechain_compress_signal`)
Given a priority transient key $k_i$ (failing test, seam violation, user correction), threshold $\tau$, ratio $\rho$, attack $\alpha_{\text{atk}}$, release $\alpha_{\text{rel}}$, and floor $g_{\text{floor}}$:

$$d_i = \max\!\left(g_{\text{floor}},\; \frac{1}{1 + \rho \max(0, |k_i| - \tau)}\right)$$

$$g_i = g_{i-1} + \alpha_i(d_i - g_{i-1}), \qquad \alpha_i = \begin{cases} \alpha_{\text{atk}} & d_i < g_{i-1} \text{ (fast duck)} \\ \alpha_{\text{rel}} & d_i \ge g_{i-1} \text{ (smooth recovery)} \end{cases}$$

$$\text{Peak Duck (dB)} = 20 \log_{10}\!\left(\min_i g_i\right)$$

#### Cross-Bin Enveloping (`cross_envelop_signal`)
Instead of flat concatenation $A + B$ (mass $= 2.0$, zero cross-frequency interaction), Prism extracts the low-pass Fourier contour $\operatorname{Env}(A)$ (bottom 20% of `rFFT` bins) and modulates carrier $B$:

$$y[n] = \big((1 - \delta) + \delta\,\widehat{\operatorname{Env}}(A)[n]\big)\,B[n]$$

By the [convolution theorem](https://en.wikipedia.org/wiki/Convolution_theorem), time-domain multiplication generates emergent sideband frequencies $f_{\text{carrier}} \pm f_{\text{env}}$ while discarding 80% of $A$'s raw high-frequency clutter (in prose: `compose_enveloped_handoff` injects `DOMAIN` invariants as a behavioral contour sculpting `VIEW`, without dumping `DOMAIN` raw code).

#### Note-09 Rhythmic Pumping with Form Exemption (`RHYTHMIC_PUMP_PATTERNS`)
Five musical pumping patterns (`bar_breathing`, `ghost_key`, `fast_triage`, `slow_refactor`, `polyrhythmic`) modulate Major implementation pads on a 16th-note bar grid while pinning `FORM_MINOR_BANDS` (`TYPES`, `CONTRACT`, `UNIT`) at or above `form_floor` (`0.88–0.95`) — *improv soloing happens inside fixed harmonic Form*.

---

### 6. KV-Cache Prefix Amortization Economics

**Source:** [`prism/skeleton.py::FrozenPrefixSession`](../prism/skeleton.py) · **Math foundation:** [Amortized Cost Analysis](https://en.wikipedia.org/wiki/Amortized_analysis)

Let $T_0$ be Turn-1 skeleton tokens, $\Delta_t$ be new hydrated tokens appended on Turn $t$, $c_w = 1.25$ be the prompt cache-write multiplier, and $c_r = 0.10$ be the cached-read multiplier:

$$\text{Cost}_{\text{frozen}}(\text{Turn } t \ge 2) = c_r \cdot \left(T_0 + \sum_{j=2}^{t-1} \Delta_j\right) + 1.0 \cdot \Delta_t$$

$$\text{Cost}_{\text{naive}}(\text{Turn } t \ge 2) = c_w \cdot \left(T_0 + \sum_{j=2}^{t} \Delta_j\right)$$

Re-sorting or re-compressing Turn 1 breaks byte identity (`prefix_sha256`), flipping the entire prefix from $0.10\times$ back to $1.25\times$ — a **$12.5\times$ per-token penalty**. On Prism's own 44-file repo, Turn 2 (`+617` hydrated tokens) costs **`2,457` cached-equivalent tokens** at `1.0×` uncached delta weight (`9.67×` win vs. `23,770` naive; `9.10×` if the new delta also pays `1.25×` cache-write weight).

---

### 7. Shannon Entropy ($H$) & Period-4 Crystal Peak ($P_4$)

**Source:** [`lab/cpp_study.py`](../lab/cpp_study.py), [Note 13](../notes/13-cpp-asm-binary-case-study.md) · **Math foundation:** [Shannon Entropy](https://en.wikipedia.org/wiki/Entropy_(information_theory)) & [Power Spectral Density (Periodogram)](https://en.wikipedia.org/wiki/Spectral_density)

To inspect compiled machine code and WebAssembly binaries across Space 1 (Source) → Space 2 (Assembly) → Space 3 (Binary), Prism measures two byte-stream invariants on the raw `.text` / `.wasm` bytes:

$$H = -\sum_{b=0}^{255} p_b \log_2 p_b \in [0, 8]\text{ bits/byte}, \qquad P_4 = \frac{\operatorname{PSD}(f = 0.25\text{ cyc/byte})}{\operatorname{median}(\operatorname{PSD})}$$

- **High $H$ ($\to 6.5+$ bits/byte):** dense, non-repetitive information packing (optimizer removed boilerplate).
- **High $P_4$:** strong 4-byte fixed-width crystal periodicity (ARM64 fixed 32-bit instructions, or massive untyped Cython `PyObject*` boilerplate templates).
- **Low $P_4 \approx 1.0\times$:** variable-length [LEB128](https://en.wikipedia.org/wiki/LEB128) instruction encoding (Standalone `.wasm`), where fixed 4-byte cadence disappears completely.

---

## Part II — The Practicality of Understanding Prism Binning

Math is only useful if it changes what you do on Tuesday afternoon. Here is **what understanding Prism's two binning axes (12-Band Semantic Binning + Spatial Octave Binning) unlocks in practice**:

### Practical Win 1: Avoiding the Over-Compression Tax (`OVER_COMP_TAX!`)

**The trap:** You compress a 20,000-token context to 4,000 tokens (`5×` ratio), celebrate, and then watch the agent break a subtle edge case and burn **32,000 tokens** across 4 repair turns (`fix → fix → fix`).

**How binning prevents it:**
- Inspect `lab.knobs risk` before Turn 1. If $R_{\text{rework}}$ is `elevated` or `high` (lots of `SEP`/`ORD`/`END` branching relative to `BND` contracts), **do not run `lean_pocket`**.
- Switch to **`warm_contour`** (`--warmth 0.55`) or **`seam_shield`**: you still save `3×–4×` on boilerplate bodies, while `TYPES`, `CONTRACT`, `UNIT`, and verbatim guard lines stay intact so the agent gets the patch right on Turn 1.
- *Empirical proof from a 7-day 207-ticket production replay:* tickets with `elevated`/`high` $R_{\text{rework}}$ had **`85.5%–85.7%`** follow-up rates vs. **`77.6%`** for `low` — a real **`+8.1` percentage-point signal** telling you *before you spend tokens* where extra seam fidelity pays back.

### Practical Win 2: Keeping Form Fixed While Compressing Implementation

**The trap:** An agent edits a `CONTROLLER` route or `MODEL` method, but its truncated prompt dropped the `TYPES` dataclass or `CONTRACT` schema 200 lines up, so it hallucinates a field name.

**How binning prevents it:**
- Because Prism bins `TYPES` (`1.20:1`), `CONTRACT` (`1.15:1`), and `UNIT` (`1.50:1`) separately from `MODEL` (`3.0:1`), `ARCH` (`4.0:1`), and `PROCESS` (`12.0:1`), **your contracts stay intact automatically** while massive runbooks and unrelated views collapse to `[addr]`.
- You never have to hand-curate "remember to include `types.py` and `schema.sql`" — the 12-band rack encodes that architectural hierarchy structurally.

### Practical Win 3: Spotting Markdown Ringing & Writing Higher-Signal Specs (Note 11)

**The trap:** Long Markdown design docs burn thousands of tokens while agents still miss invariants buried in bullet prose.

**How octave binning reveals why:**
- Running `octave_spectrum` on Markdown vs. LaTeX specifications ([Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md)) exposed **carrier/payload ringing**: Markdown tables, horizontal rules, and nested bullet lists inject strong periodic `2-4` and `4-8` carrier harmonics (`SEP` noise) that drown out the semantic payload.
- Moving formal specs into typed **LaTeX environments** (`\begin{definition}`, `\begin{theorem}`, `\begin{equation}`) routes them cleanly into `TYPES`, `CONTRACT`, and `UNIT` bands with sharp `BND` anchors (`extract_latex_skeleton` is now shipped in `prism/skeleton.py`), eliminating prose ambiguity before an agent ever enters a rabbit hole.

### Practical Win 4: Detecting Rabbit Holes & Dark-Matter Parameters Early

**The trap:** An agent burns 50k tokens trying to "prove" or handle an unbounded input domain (`dict[str, Any]`, open stringly-typed units, unratcheted edge cases).

**How binning exposes it:**
- In Prism's 12-pole microscope, **dark-matter parameters** and **unbounded primitives** show up as weak `BND` + `mag_tru_deficit` (high branching logic trying to compensate for missing types!).
- **The practical fix (Domain Ratcheting):** Instead of defending against an infinite type set in prose or branching code, scan the actual dataset, ratchet the input to a closed typed tuple/enum (`TYPES`/`CONTRACT`), and expand the tagged set *only* when a real exception parameter appears.

### Practical Win 5: Diagnosing Real Compiled Binaries (Python vs. Cython vs. C++20 vs. WASM)

**The trap:** Developers assume "compiling Python with Cython" automatically gives C++ performance.

**How $P_4$ and $H$ binning caught a `0.98×` slowdown immediately:**
- Untyped Cython on a production rate-conversion kernel compiled to **`77,960 B`** with **`P4 = 701.8×`** (a monstrous 4-byte crystal of repetitive `PyObject*` refcount/type-check boilerplate) and ran **slower** than pure Python (`0.98×`).
- Ratcheting types dropped `P4` and sped it up **`376×`** (`1.77 ms`); native C++20 compressed the entire kernel to **`1,020 B`** (`P4 = 7.56×`).
- The exact same spectral lens distinguishes fixed-width ARM64 binaries (`P4 = 60–138×`) from variable-length LEB128 standalone `.wasm` (`P4 = 0.76–0.98×`), proving objectively when compiler optimization actually eliminated overhead vs. merely relocating it.

---

### Quick Practical Decision Matrix

| What You Observe in Prism Bins | What It Actually Means | Immediate Engineering Action |
|---|---|---|
| `PROCESS` / `DEVOPS` > 40% of raw tokens | Repo dump is dominated by docs/CI boilerplate | Run default 12-band skeleton (`12:1` limiter collapses them safely) |
| `R_rework >= 1.35` (`high`) or `mag_tru_deficit` | High branching / low explicit boundary contracts | Use `--warmth 0.55` (`warm_contour`) or `surgical_duck`; add a mechanical gate |
| `2-4` / `4-8` octave ringing in a spec doc | Markdown formatting noise drowning invariants | Rewrite core invariants in crisp typed contracts or LaTeX `\begin{definition}` / `\begin{theorem}` |
| Compiled binary shows `P4 > 200×` (e.g., Cython) | Compiler emitted repetitive dynamic-dispatch boilerplate | Ratchet static types (`cdef` / C++20 `enum`/`span`) or move to native C++20 |
| `prefix_intact == False` on Turn 2 | Context was re-sorted/re-rendered, busting KV cache | Switch to `FrozenPrefixSession.append_delta()` so Turn 1 stays byte-locked |

---

## Part III — Density-Paged Suspect Primes & Periodic Atomic Table (`v0.17.0`)

**Source:** [`prism/primes.py`](../prism/primes.py) · **Full formal writeup:** [`docs/WHITEPAPER.md`](WHITEPAPER.md)

Every standalone indivisible concept (*Suspect Prime* — leaf function, cyclic SCC nucleus, equation variable, or dense kernel) is ordered by operational density $\rho$ and assigned a globally coprime 2-byte prime $P = (D \ll 8) \mid L$ mapped bijectively onto the IUPAC Periodic Table via $Z = \pi(P)$:

- **Exact 8-bit Xenon Closure:** Field `D = 0` (`0..255`) contains exactly $\pi(256) = 54$ primes (`2..251`), closing Period 5 at **Xenon (`Xe`, $Z = 54$)**. Field `D = 1` (`256..511`, `43` primes) maps to `Cs..Bk`, Field `D = 2` (`512..767`, `38` primes) completes Period 7 (`Cf..Og` at `P = 647`) plus bijective base-10 IUPAC superheavies (`Uue` = 119+), and `D = 0..255` provides **6,542 globally coprime primes** (`2..65,521`).
- **Additive Molar Mass & Unlabeled Composites:** Composites carry **zero string labels**, compressing directly into prime products $M = \prod_i P_i^{a_i}$ and strictly bijective canonical IUPAC formulas (`3084 ↔ H2HeCs`) with additive molar mass $\log_2 M = \sum_i a_i \log_2 P_i$ and source-ordered `chiral_order`.
- **Log-Octave Density Shells & Renormalization:** `--mode jump` assigns density shell $D(u) = \lfloor (\ln \rho(u) - \ln \rho_{\text{base}})/\ln 4 + 10^{-12} \rfloor$; `condense_molecule` / `auto_condense` promotes reused multi-atom clusters UP into higher fields via exact multiset subtraction, while `fission_prime` splits primes DOWN with iterative `expand_to_floor` preserving exact `gcd`/`lcm` across mixed density fields.
