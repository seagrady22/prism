# How Prism Works (High-Level Guide)

> **Navigation:** [Docs Hub](README.md) · [Operator Runbook](running-and-working-with-prism.md) · [Agents & MCP](agents-and-mcp-architecture.md) · [Math & Binning](binning-and-mathematics.md) · [ASCII Fluid Lab](ascii-fluid-generator.md) · [Why C++ & Benchmarks](cpp-and-benchmarks.md) · [Glossary](glossary.md) · [Hypotheses](hypotheses-ledger.md) · [Roadmap](ROADMAP.md)

This guide explains what Prism does in plain English, using simple diagrams and everyday analogies. Wherever Prism builds on deeper mathematics or signal processing, we keep the main text light and link straight to authoritative references and our [working notes](../notes/README.md).

> **Product Core vs. Research Lab:** Prism's core compression engine and local agent hub (`prism/`) use **pure Python standard library only (zero external dependencies)**. Experimental signal-processing, rework-risk, visualization, and linguistics tools live separately in [`lab/`](../lab/README.md).

---

## 1. The Big Idea: Splitting "White Light" Before the LLM

Every raw file you send to a Large Language Model—source code, logs, JSON, or long process docs—is like **white light**: it blends completely different kinds of information into one flat stream of tokens.

- **Syntax glue** (brackets, indentation, punctuation)
- **Repeating structure** (JSON keys, log timestamps, boilerplate)
- **Values & literals** (numbers, IDs)
- **Rare domain concepts** (the actual names of functions, business rules, and bugs)

When you send raw white light straight to an LLM, the model burns context window and billing dollars rereading thousands of repetitive tokens just to locate a few lines of actual intent.

Prism acts like a **mathematical glass prism on your local CPU** (zero LLM calls): it separates those layers first so you can inspect, compress, or filter them before paying for a single model token. In [`lab/spectrum.py`](../lab/spectrum.py) and [`lab/fluid.py`](../lab/fluid.py), you can even tune the spectral resolution across **4 bands** (Classic Optical), **7 bands** (ROYGBIV), or **12 semantic prime poles** (`ENT`..`ERR`).

```mermaid
flowchart LR
    RAW["Raw Token Stream<br/>('White Light': Code, Logs, Docs)"] --> PRISM["Local CPU Prism<br/>(Zero LLM Calls)"]
    PRISM --> R["Red Band<br/>Syntax & Delimiters"]
    PRISM --> A["Amber Band<br/>Keywords & Grammar"]
    PRISM --> C["Cyan Band<br/>Numbers & Literals"]
    PRISM --> V["Violet Band<br/>Rare Domain Concepts"]

    R & A & C & V --> P1["Phase I: White Gas<br/>(Random / Unstructured Noise)"]
    R & A & C & V --> P2["Phase II: Crystal<br/>(Logs & JSON — Errors Pop Out as Defects)"]
    R & A & C & V --> P3["Phase III: Conceptual Cloud<br/>(Code & Specs — Topics Cluster by Position)"]
```

**Why this matters in practice:**
- On structured logs or JSON, normal lines repeat at a predictable rhythm; an anomaly (like a 9-line error burst) breaks that rhythm and stands out immediately without an LLM reading the log.
- On source code, rare domain concepts naturally clump together in the regions where each subsystem lives—letting Prism map a file's structure without running a heavyweight model.

> **Want the math?**
> Prism avoids fragile raw token-ID math by turning each word into an indicator wave normalized against a **randomly shuffled null control** (`1.00×` everywhere = random noise):
> - [Discrete Fourier Transform (DFT) / FFT](https://en.wikipedia.org/wiki/Fast_Fourier_transform) — splits sequences into short-range vs. long-range waves.
> - [Wiener–Khinchin theorem](https://en.wikipedia.org/wiki/Wiener%E2%80%93Khinchin_theorem) — connects a sequence's repetition patterns to its frequency power spectrum.
> - [Self-information (Surprisal / IDF)](https://en.wikipedia.org/wiki/Information_content) — weights rare, meaningful concepts higher than repetitive glue tokens.
> - **Prism source & notes:** [`lab/spectrum.py`](../lab/spectrum.py) · [`lab/fluid.py`](../lab/fluid.py) · [Note 00 — Founding Experiments](../notes/00-founding-experiments.md)

---

## 2. Cutting Token Spend: The Studio Mixing Console (`prism/`)

Most context compressors treat a repository like a single volume slider: if a prompt is too big, they truncate files or summarize everything equally. That breaks coding tasks because **a 30-line type interface is far more important than a 5,000-line deployment checklist**, and lossy summaries destroy exact variable names.

Prism's zero-dependency core (`prism/bands.py`, `prism/skeleton.py`) borrows four battle-tested ideas from **audio mixing and arrangement**:

1. **12-Band Software Engineering EQ (6 Major ↔ 6 Minor pairs):** Every implementation layer (`MODEL`, `CONTROLLER`, `VIEW`, `INTEGRATION`, `DOMAIN`, `PROCESS`) has a matching lightweight boundary/interface layer (`TYPES`, `CONTRACT`, `INTERACTION`, `UNIT`, `ARCH`, `DEVOPS`). Instead of drawing a giant rectangular box around an L-shaped problem, Prism keeps the active code full, neighboring seams stubbed, and unrelated domains notched out.
2. **Multiband Compression (`prism/bands.py`):** Each engineering band gets its own token budget and compression ratio. High-value seams (`TYPES`, `CONTRACT`, `UNIT`) stay crisp (`1.15:1`–`1.5:1`), core code compresses moderately (`3:1`–`4:1`), and giant documentation/process monoliths (`PROCESS`, `DEVOPS`) hit a hard limiter (`8:1`–`12:1`).
3. **Sidechain Ducking + 1-Hop Call-Graph Guards (`prism/skeleton.py`):** Just like a DJ's voice automatically lowers the background music on a radio track, when a high-priority transient fires (a failing test, focus symbol, or user correction), Prism ducks competing background files down to stubs or addresses—while automatically protecting **1-hop callers and callees** (`extract_call_edges`) at `[stub]` so edits don't break surrounding interfaces.
4. **ADSR Lifetime Envelopes (`lab/envelope.py`):** What an agent needs changes over a task's lifetime—broad architecture early (*Attack*), focused code + unit tests in the middle (*Sustain*), and integration + DevOps gates at the end (*Release*).

```mermaid
flowchart TD
    FILES["Polyglot Repo Files<br/>(.py · .md · .ts/.js · .rs · .sql)"] --> PARSE["Zero-Dep Extractor<br/>(Every Statement, Method, Decorator,<br/>Comment & Heading -> Address Cards)"]
    PARSE --> BANDS["12 Engineering Bands (prism/bands.py)"]

    subgraph MIXER["Multiband Compressor Rack"]
        HI["High / Air Band (1.15:1 - 1.5:1)<br/>TYPES · CONTRACT · UNIT<br/>(Keep crisp)"]
        MID["Mid Band (3:1 - 4:1)<br/>MODEL · CONTROLLER · VIEW · DOMAIN · ARCH<br/>(Focus / --task full, neighbors stubbed)"]
        LOW["Sub / Low Band (8:1 - 12:1)<br/>PROCESS · DEVOPS · INTEGRATION · INTERACTION<br/>(Hard limit giant docs)"]
    end

    BANDS --> HI & MID & LOW
    KEY["Sidechain Key Trigger<br/>(Failing Test / Focus Symbol / User Cue)"] -. "Ducks non-key bands;<br/>1-hop call guards stay [stub]" .-> MIXER
    MIXER --> OUT["Compact Token Skeleton<br/>(4x - 8x+ Fewer Tokens)"]
```

### Keeping Provider Prompt Caches Warm (`FrozenPrefixSession`)

Modern LLM APIs heavily discount repeated prompt prefixes (`~0.10×` cache reads vs. `1.25×` cache writes). If you reshuffle or re-compress a skeleton on every turn, you bust the KV cache and lose much of your savings.

`prism.FrozenPrefixSession` solves this by **freezing Turn-1 skeleton bytes `0..len(prefix)`** and appending deduplicated `+HYDRATE`, `+FOCUS_CUE`, and `+DELTA_NOTE` blocks strictly to the tail:

```mermaid
sequenceDiagram
    participant CPU as Prism (Local CPU, Stdlib Only)
    participant LLM as LLM / Coding Agent

    Note over CPU: Milliseconds locally, 0 LLM tokens spent
    CPU->>LLM: Turn 1 (Frozen Prefix — cached once)<br/>[MODEL:full] focus_fn (L10-L45)<br/>[MODEL:stub] caller_fn (L47-L80) [1-hop call guard]<br/>[ARCH:addr] docs/runbook.md#deploy (L1-L320)

    LLM-->>CPU: "Hydrate helper_a (L82-L115)."

    Note over CPU: Prefix bytes 0..N stay 100% identical
    CPU->>LLM: Turn 2 (Cached Prefix @ 0.10x + Append-Only Tail)<br/># +HYDRATE file::helper_a (L82-L115) [100% lossless]
    LLM-->>CPU: Clean, exact patch (no hallucinated signatures)
```

> **Want the math & audio engineering concepts?**
> - [Dynamic range & multiband compression](https://en.wikipedia.org/wiki/Dynamic_range_compression#Multiband_compression) and [Sidechaining / Ducking](https://en.wikipedia.org/wiki/Dynamic_range_compression#Side-chaining)
> - [ADSR Envelope](https://en.wikipedia.org/wiki/Envelope_(music)) — Attack, Decay, Sustain, Release gain shaping over time.
> - [Amplitude modulation & sidebands](https://en.wikipedia.org/wiki/Amplitude_modulation) — basis for Cross-Bin Enveloping (`Env(A) * B`).
> - [Abstract Syntax Tree (AST)](https://en.wikipedia.org/wiki/Abstract_syntax_tree) — exact, lossless Python parsing in the standard library.
> - **Prism source & notes:** [`prism/bands.py`](../prism/bands.py) · [`prism/skeleton.py`](../prism/skeleton.py) · [Note 06](../notes/06-twelve-band-eq-and-enveloping.md) · [Note 07](../notes/07-skeletons-sidechaining-and-multiband.md)

---

## 3. Avoiding the Over-Compression Tax: Prompt Drift, Rework Risk & Tempo (`lab/`)

Cutting Turn-1 tokens is only half the battle. A hidden multiplier on LLM spend is **rework loops (`build → fix → fix`)** caused by either **prompt drift** or **squeezing high-risk code too tightly**.

Prism's `lab/` modules explore four complementary safeguards:

1. **Prompt Phase-Delta Gate (`lab.spectrum.compute_phase_delta`):** Measures channel rotation $\theta$, signal-to-overhead SNR drop (dB), and generative-vs-prohibitive polarity flip between a human's origin intent and a relayed prompt template—catching drift *before* spending build turns.
2. **12-Pole Structural Rework Risk (`lab.spectrum.assess_rework_risk` & `lab.knobs risk`):** Classifies semantic tokens into 12 conceptual poles and computes $R_{\text{rework}} = (\text{SEP} + \text{ORD} + \text{END}) / (\text{BND} + 0.01)$ (branching, temporal ordering, and cutoff drops divided by explicit boundary/schema walls). Before compressing blindly, `lab.knobs risk` compares 4 explicit strategies:
   - `lean_pocket`: strong boundaries → compress aggressively (`4×`–`8×`), fast tier.
   - `seam_shield`: elevated risk → loosen `TYPES`/`CONTRACT`/`UNIT` while squeezing docs harder.
   - `decompressed_focus`: high-risk monolith → compress *less* on active logic to avoid `6×`–`8×` rework blowups.
   - `surgical_duck`: active `fix → fix` ringing → laser sidechain onto the failing symbol + 1-hop callers + high tier.
3. **U-Curve Expert Routing & Live Knob Deck (`lab.knobs`):** Routes **high-tier** reasoning at the edges (*Attack* to frame the problem, cross-family *Release* skeptic to verify) and **fast-tier** execution in the middle (*Sustain*), with FrugalGPT-style cascade escalation on failures and gate-verified `OVER_COMP_TAX` detection.
4. **Visual Cueing & Bounded Improv ([Note 08](../notes/08-synthesthesia-and-bidirectional-visual-cueing.md), [Note 09](../notes/09-improv-and-tempo.md)):**
   - **Bias-free attention pointers:** Pointing to a bin coordinate (`action: "focus_only"`, `hypothesis: null`) directs the model to raw hydrated lines without priming confirmation bias.
   - **Bounded improvisation & tempo:** Locking `Minor` seam bands and mechanical walls as the fixed "key signature" gives agents genuine freedom to improvise inside `Major` implementation code—regulated by bar-level verification pulses so sessions stay in the pocket rather than rushing into thrash loops.

```mermaid
flowchart LR
    SLICE["Code Slice & Prompt"] --> DRIFT["Phase-Delta Gate<br/>(lab.spectrum.compute_phase_delta)"]
    SLICE --> RISK["12-Pole Rework Risk<br/>R = (SEP+ORD+END)/(BND+0.01)"]
    RISK --> PRESET{"Adaptive Knob Preset<br/>(lab.knobs risk)"}
    PRESET -- "Low risk" --> LP["lean_pocket<br/>Compress hard · fast tier"]
    PRESET -- "Elevated risk" --> SS["seam_shield<br/>Boost TYPES/CONTRACT/UNIT"]
    PRESET -- "High risk" --> DF["decompressed_focus<br/>Open active logic to prevent rework"]
    PRESET -- "Ringing loop" --> SD["surgical_duck<br/>Sidechain key + 1-hop guards + high tier"]
```

> **Want the math?**
> - [Cosine similarity & vector angle](https://en.wikipedia.org/wiki/Cosine_similarity) — channel rotation $\theta$ ($0^\circ$ = aligned, $90^\circ$ = orthogonal).
> - [Signal-to-noise ratio (dB)](https://en.wikipedia.org/wiki/Signal-to-noise_ratio) — technical signal vs. workflow/guardrail overhead.
> - [Jensen–Shannon divergence](https://en.wikipedia.org/wiki/Jensen%E2%80%93Shannon_divergence) — symmetric, bounded (0–1 bits) lexical shift measure.
> - [Cross-spectral phase lag](https://en.wikipedia.org/wiki/Spectral_density#Cross-spectral_density) — detects spatial reordering or inversion of concepts.
> - **Prism source & notes:** [`lab/spectrum.py`](../lab/spectrum.py) · [`lab/knobs.py`](../lab/knobs.py) · [Note 01](../notes/01-translation-phase-delta.md) · [Note 02](../notes/02-proof-sketch-and-falsification.md) · [Note 08](../notes/08-synthesthesia-and-bidirectional-visual-cueing.md) · [Note 09](../notes/09-improv-and-tempo.md)

---

## 4. Ephemeral Worker Nodes: Hardened Prism Hub (`prism/hub.py`)

Long-running agent chat threads accumulate stale tool outputs, failed attempts, and obsolete file reads—multiplying input token cost on every turn.

**Prism Hub (`prism/hub.py`)** runs a zero-dependency local HTTP/JSON broker (`127.0.0.1:8765`) paired with a mouse-enabled Hyper/tmux Control Deck for **Claude Code** and **Antigravity** workers.

**Built-in localhost security model (verified by [`tests/test_hub_security.py`](../tests/test_hub_security.py)):**
- Generates a fresh private bearer token (`0600`) at `.prism_hub/hub-<port>.token` on every launch and cleans it up on shutdown.
- Binds strictly to loopback (`127.0.0.1`), refuses browser `Origin` headers and foreign `Host` headers even with a token, enforces JSON-only size-capped requests, confines all file paths inside the repo (refusing symlinks & sensitive files like `.env`), and **never executes arbitrary commands sent over HTTP**.

```mermaid
flowchart LR
    USER["Human Developer<br/>(Hyper/tmux Control Deck)"] --> BROKER["Prism Local Node Broker<br/>(127.0.0.1 · Token-Gated Stdlib HTTP)"]
    REPO["Local Repo Files"] --> SKEL["Pre-LLM Multiband +<br/>Sidechain Compressor"]
    SKEL --> BROKER

    BROKER -- "Minimal Packet +<br/>1-Hop Neighbor 'found' Notes" --> W1["Ephemeral Worker Pane<br/>(Claude CLI)"]
    BROKER -- "Minimal Packet +<br/>1-Hop Neighbor 'found' Notes" --> W2["Ephemeral Worker Pane<br/>(Antigravity CLI / SDK)"]

    W1 & W2 -- "Blocked? Emit 'ASK: ...'" --> Q["Unified Human Ask Queue"]
    Q --> USER
    USER -- "Answer (Sidechain Priority)" --> BROKER
```

---

## 5. The Research Frontier: Language-Invariant Bases & Prime Rationals (`lab/`)

Beyond practical pre-LLM code compression, `lab/` also explores whether natural language itself can be projected into a **compact, language-independent mathematical representation**:

```mermaid
flowchart LR
    DICT["Multilingual Word Graphs<br/>(EN · ES · FR · JA WordNets)"] --> PRUNE["k-Core Pruning<br/>(Strip Rare Species Twigs,<br/>Keep Everyday 'Novice Core')"]
    PRUNE --> BASIS["12-Concept Spectral Basis<br/>(Graph Laplacian Standing Waves)"]
    BASIS --> GRAM["Directed Clauses (Prism-12)<br/>Subject --[Predicate]--> Object<br/>(SVO & Japanese SOV)"]
    BASIS --> PRIME["Prime-Rational Algebra<br/>Irreducible Primes = Atoms<br/>gcd = Lossless Cancellation"]
```

In plain terms:
- **Graph Spectral Basis (`lab/graph_basis.py`, `lab/wordnet_duolingo.py`):** Once rare taxonomy twigs (like obscure Latin beetle species) are pruned out of real 4-language Open Multilingual Wordnets, the lowest "standing waves" of each language's word graph align **`2.8×`–`3.4×` above random chance**, even between English and Japanese (`0.10%` shared spellings).
- **Directed Compositional Grammar (`lab/grammar.py`):** Binds Subject, Predicate, and Object into directional clauses so both SVO (`EN/ES/FR`) and SOV (`JA`) sentences map to the exact same structure and detect role-swaps (`"prism splits light"` vs. `"light splits prism"`).
- **Prime-Rational Semantic Algebra (`lab/rationals.py`):** Treats each prime (`2, 3, 5, 7, ...`) as an indivisible semantic atom—so multiplying opposite concepts automatically cancels them via `gcd`, noisy ratios snap to their simplest fraction via the Stern–Brocot tree, and ordered sentences encode reversibly as finite continued fractions.

> **Want the higher-level math?**
> - [Graph Laplacian & spectral clustering](https://en.wikipedia.org/wiki/Laplacian_matrix) — extracts smooth "standing waves" of a lexical graph.
> - [k-Core decomposition](https://en.wikipedia.org/wiki/Degeneracy_(graph_theory)#k-Cores) — peels sparse outer twigs to expose the dense conversational core.
> - [Orthogonal Procrustes problem](https://en.wikipedia.org/wiki/Orthogonal_Procrustes_problem) — finds the optimal rigid rotation aligning two spectral spaces.
> - [Eigenvalue perturbation (Davis–Kahan)](https://en.wikipedia.org/wiki/Eigenvalue_perturbation) — explains why removing 15% of words barely moves the underlying spectral basis.
> - [Fundamental Theorem of Arithmetic](https://en.wikipedia.org/wiki/Fundamental_theorem_of_arithmetic), [Tenney height](https://en.wikipedia.org/wiki/Tenney_height), [Stern–Brocot tree](https://en.wikipedia.org/wiki/Stern%E2%80%93Brocot_tree), [Continued fractions](https://en.wikipedia.org/wiki/Continued_fraction), and [Euclid's algorithm](https://en.wikipedia.org/wiki/Euclidean_algorithm).
> - **Prism notes:** [Note 03](../notes/03-dictionary-graph-and-prism12-language.md) · [Note 04](../notes/04-real-wordnet-and-compositional-grammar.md) · [Note 05](../notes/05-primes-rationals-and-semantic-compression.md)

---

## 6. Honest Boundaries & Open Questions

We aim to keep Prism grounded in reproducible measurements rather than hype:

1. **Language support today:** Prism ships **8 core structural extractors** (Python via stdlib `ast`, TypeScript/JavaScript, Rust, Go, Zig, C/C++/CUDA, SQL, and Markdown in `prism/lang_builtin.py`) plus **1,246 lightweight pattern-based extractors** covering **5,901 recognized file suffixes** dispatched lazily in O(1) via `prism/lang_registry.py` and shared helpers in `prism/_lang_common.py` — all with zero third-party dependencies. Extending core extractors with optional full-AST Tree-sitter adapters remains an open collaboration track.
2. **Real-world benchmark falsification:** Compression ratios (`4×`–`8×+`) and Turn-2 KV-cache preservation (`9.67×` cache win) are measured locally; end-to-end downstream accuracy and rework-turn trajectories are tracked empirically in [Open Prompt & Trajectory Benchmarks](open-prompt-and-trajectory-benchmarks.md), [Note 02](../notes/02-proof-sketch-and-falsification.md), and [Note 09](../notes/09-improv-and-tempo.md).
3. **Crystal Center vs. Hydrated Peripherals vs. Lab boundary:** `prism/` is strictly pure Python 3.10+ stdlib (`0` dependency cycles), organized as a compact 6-file Crystal Spine (`skeleton.py`, `skeleton_types.py`, `bands.py`, `_numeric.py`, `_safe_io.py`, `_lang_common.py`), modular analyzers and 12 scientific lenses (`72` Core+Lenses files total), and lazy outer polyglot packs (`lang_tier*.py`). Everything in `lab/` and `notes/` is exploratory R&D — testable and intentionally decoupled. See [OSS Contribution Workflow & Crystal Architecture](OSS_CONTRIBUTION_WORKFLOW.md).

Interested in benchmarking, adding language extractors, or collaborating on research? Check out [CONTRIBUTING.md](../CONTRIBUTING.md) or open a [Collaboration Issue](https://github.com/seagrady22/prism/issues/new?template=collaboration.yml).
