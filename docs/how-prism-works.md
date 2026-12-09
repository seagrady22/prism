# How Prism Works (High-Level Guide)

This guide explains what Prism does in plain English, using simple diagrams and everyday analogies. Wherever Prism builds on deeper mathematics or signal processing, we keep the main text light and link straight to authoritative references and our [empirical notes](../notes/).

---

## 1. The Big Idea: Splitting "White Light" Before the LLM

Every raw file you send to a Large Language Model—source code, logs, JSON, or long process docs—is like **white light**: it blends completely different kinds of information into one flat stream of tokens.

- **Syntax glue** (brackets, indentation, punctuation)
- **Repeating structure** (JSON keys, log timestamps, boilerplate)
- **Values & literals** (numbers, IDs)
- **Rare domain concepts** (the actual names of functions, business rules, and bugs)

When you send raw white light straight to an LLM, the model burns context window and billing dollars rereading thousands of repetitive tokens just to locate a few lines of actual intent.

Prism acts like a **mathematical glass prism on your local CPU** (pure Python + NumPy, zero LLM calls): it separates those layers first so you can inspect, compress, or filter them before paying for a single model token.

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
- On source code, rare domain concepts naturally clump together in the regions where each subsystem lives—letting Prism map a file's structure without even running a heavyweight model.

> **Want the math?**
> Prism avoids fragile raw token-ID math by turning each word into an indicator wave normalized against a **randomly shuffled null control** (`1.00×` everywhere = random noise):
> - [Discrete Fourier Transform (DFT) / FFT](https://en.wikipedia.org/wiki/Fast_Fourier_transform) — splits sequences into short-range vs. long-range waves.
> - [Wiener–Khinchin theorem](https://en.wikipedia.org/wiki/Wiener%E2%80%93Khinchin_theorem) — connects a sequence's repetition patterns to its frequency power spectrum.
> - [Self-information (Surprisal / IDF)](https://en.wikipedia.org/wiki/Information_content) — weights rare, meaningful concepts higher than repetitive glue tokens.
> - **Prism source & data:** [`prism/spectrum.py`](../prism/spectrum.py) · [Note 00 — Founding Experiments](../notes/00-founding-experiments.md)

---

## 2. Cutting Token Spend: The Studio Mixing Console

Most context compressors treat a repository like a single volume slider: if a prompt is too big, they truncate files or summarize everything equally. That breaks coding tasks because **a 30-line type interface is far more important than a 5,000-line deployment checklist**, and lossy summaries destroy exact variable names.

Prism borrows four battle-tested ideas from **audio mixing and arrangement**:

1. **12-Band Software Engineering EQ (6 Major ↔ 6 Minor pairs):** Every implementation layer has a matching lightweight boundary/interface layer. Instead of dumping a whole folder (drawing a giant rectangular box around an L-shaped problem), Prism can keep the active implementation at `1.0` (full), neighboring interfaces at `0.2` (1-line stubs), and unrelated domains at `0.0` (muted).
2. **Multiband Compression:** Each engineering band gets its own token budget and compression ratio. High-value seams (`TYPES`, `CONTRACT`, `UNIT`) stay crisp (`1.15:1`–`1.5:1`), core code compresses moderately (`3:1`–`4:1`), and giant documentation/process monoliths (`PROCESS`, `DEVOPS`) hit a hard limiter (`8:1`–`12:1`).
3. **Sidechain Ducking:** Just like a DJ's voice automatically lowers the background music on a radio track, when a high-priority transient fires (a failing test, seam bug, or user correction), Prism automatically "ducks" competing background files down to stubs or addresses so the critical code stays 100% lossless and unmistakable.
4. **ADSR Lifetime Envelopes:** What an agent needs changes over a task's lifetime—broad architecture early (*Attack*), focused code + unit tests in the middle (*Sustain*), and integration + DevOps gates at the end (*Release*).

```mermaid
flowchart TD
    FILES["Repo Files (.py & .md)"] --> PARSE["AST & Heading Parser<br/>(Creates Address-Tagged Skeleton Cards)"]
    PARSE --> BANDS["12 Engineering Bands"]

    subgraph MIXER["Multiband Compressor Rack"]
        HI["High / Air Band (1.15:1 - 1.5:1)<br/>TYPES · CONTRACT · UNIT<br/>(Keep crisp)"]
        MID["Mid Band (3:1 - 4:1)<br/>MODEL · CONTROLLER · VIEW · DOMAIN · ARCH<br/>(Focus full, stub neighbors)"]
        LOW["Sub / Low Band (8:1 - 12:1)<br/>PROCESS · DEVOPS · INTEGRATION · INTERACTION<br/>(Hard limit giant docs)"]
    end

    BANDS --> HI & MID & LOW
    KEY["Sidechain Key Trigger<br/>(Failing Test / Focus Symbol / User Answer)"] -. "Ducks non-key bands<br/>to stub/addr" .-> MIXER
    MIXER --> OUT["Compact Token Skeleton<br/>(3x - 10x Fewer Tokens)"]
```

### The Two-Pass Workflow: Reason on the Skeleton, Hydrate Exact Spans

Rather than guessing which full files an LLM will edit, Prism sends a lightweight **navigable map** first and hydrates exact line ranges only when requested:

```mermaid
sequenceDiagram
    participant CPU as Prism (Local CPU)
    participant LLM as LLM / Coding Agent

    Note over CPU: ~38 ms locally, 0 LLM tokens spent
    CPU->>LLM: Pass 1: Compact Token Skeleton (stable prefix)<br/>[MODEL:full] focus_fn (L10-L45)<br/>[MODEL:stub] helper_a (L47-L80): def helper_a(x: int) -> str<br/>[ARCH:addr] docs/runbook.md#deploy (L1-L320)

    LLM-->>CPU: "I understand the layout. Hydrate helper_a (L47-L80)."

    Note over CPU: Slice exact lines from disk (100% lossless)
    CPU->>LLM: Pass 2: Append Exact Hydrated Span (L47-L80)
    LLM-->>CPU: Clean, exact patch (no hallucinated signatures)
```

> **Practical tip for Prompt Caching:** Modern LLM APIs discount repeated prompt prefixes heavily. Keep the compressed **Token Skeleton** as a frozen, stable prefix and append newly hydrated spans at the end of the turn so you get *both* smaller context size and high KV-cache hit rates.

> **Want the math & audio engineering concepts?**
> - [Dynamic range & multiband compression](https://en.wikipedia.org/wiki/Dynamic_range_compression#Multiband_compression) and [Sidechaining / Ducking](https://en.wikipedia.org/wiki/Dynamic_range_compression#Side-chaining)
> - [ADSR Envelope](https://en.wikipedia.org/wiki/Envelope_(music)) — Attack, Decay, Sustain, Release gain shaping over time.
> - [Amplitude modulation & sidebands](https://en.wikipedia.org/wiki/Amplitude_modulation) — the signal-processing basis for Prism's Cross-Bin Enveloping (`Env(A) * B`).
> - [Abstract Syntax Tree (AST)](https://en.wikipedia.org/wiki/Abstract_syntax_tree) — exact, lossless code parsing in Python's standard library.
> - **Prism source & data:** [`prism/envelope.py`](../prism/envelope.py) · [`prism/skeleton.py`](../prism/skeleton.py) · [Note 06](../notes/06-twelve-band-eq-and-enveloping.md) · [Note 07](../notes/07-skeletons-sidechaining-and-multiband.md)

---

## 3. Catching Prompt Drift Before Burning Build Turns

A huge hidden source of LLM token spend isn't prompt length—it's **rework loops** (`build → fix → fix`).

In multi-step workflows (Human → Planner/Prompt Template → Builder Agent), good intent often gets distorted before the builder even starts:
- **Axis ambiguity:** Two people use the same phrase (e.g., *"analyze token spikes"*) to mean different things (billing spikes over clock time vs. word patterns inside a file).
- **Governance drowning out intent:** Wrapping a creative feature request inside 500 lines of *"NEVER do X / DO NOT touch Y / follow steps 1–12"* flips the prompt's energy from generative problem-solving to defensive paralysis.

Prism's `compute_phase_delta(origin, relayed)` measures that distortion in milliseconds on CPU across 5 optical channels—flagging severe rotation or signal-to-noise drops *before* an agent spends expensive build turns going in the wrong direction.

```mermaid
flowchart LR
    H["Human Origin Intent<br/>(High Signal / Generative)"] --> T["Planner / Repo Prompt Template"]
    T --> R["Relayed Handoff Prompt"]
    H --> G["Pre-Flight Phase-Delta Gate<br/>(prism.spectrum.compute_phase_delta)"]
    R --> G
    G -- "Aligned (angle < 45 deg,<br/>healthy SNR)" --> B["Builder Agent<br/>(Clean First-Shot Run)"]
    G -- "Drifted (angle > 45 deg or<br/>polarity flipped)" --> FIX["Flag Mismatch Early<br/>(0 Build Tokens Wasted)"]
```

> **Want the math?**
> - [Cosine similarity & angle between vectors](https://en.wikipedia.org/wiki/Cosine_similarity) — measures channel rotation $\theta$ ($0^\circ$ = aligned, $90^\circ$ = completely orthogonal).
> - [Signal-to-noise ratio (dB)](https://en.wikipedia.org/wiki/Signal-to-noise_ratio) — measures core technical signal vs. workflow/guardrail overhead.
> - [Jensen–Shannon divergence](https://en.wikipedia.org/wiki/Jensen%E2%80%93Shannon_divergence) — symmetric, bounded (0–1 bits) measure of how much vocabulary shifted between two texts.
> - [Cross-spectral phase lag](https://en.wikipedia.org/wiki/Spectral_density#Cross-spectral_density) — detects whether key concepts moved from the front of a prompt to the back (or inverted).
> - **Prism source & data:** [`prism/spectrum.py`](../prism/spectrum.py) · [Note 01 — Translation Phase Delta](../notes/01-translation-phase-delta.md) · [Note 02 — Proof Sketch & Falsification Tests](../notes/02-proof-sketch-and-falsification.md)

---

## 4. Ephemeral Worker Nodes: Prism Hub

Long-running agent chat threads accumulate stale tool outputs, failed attempts, and obsolete file reads—multiplying input token cost on every single turn.

**Prism Hub (`prism/hub.py`)** runs a tiny, zero-dependency local HTTP/JSON broker (`127.0.0.1:8765`) paired with a 4-pane Hyper/tmux Control Deck for **Claude Code** and **Antigravity** workers. It answers only local clients holding the token it writes to `.prism_hub/hub-<port>.token` on each start, refuses web pages (any `Origin`, or a Host other than `127.0.0.1`/`localhost`), and never runs a command sent to it over HTTP:

```mermaid
flowchart LR
    USER["Human Developer<br/>(Control Deck Pane)"] --> BROKER["Prism Local Node Broker<br/>(127.0.0.1:8765 · Stdlib HTTP)"]
    REPO["Local Repo Files"] --> SKEL["Pre-LLM Multiband +<br/>Sidechain Compressor"]
    SKEL --> BROKER

    BROKER -- "Minimal Packet +<br/>1-Hop Neighbor 'found' Notes" --> W1["Ephemeral Worker Pane<br/>(Claude CLI)"]
    BROKER -- "Minimal Packet +<br/>1-Hop Neighbor 'found' Notes" --> W2["Ephemeral Worker Pane<br/>(Antigravity CLI / SDK)"]

    W1 & W2 -- "Blocked? Emit 'ASK: ...'" --> Q["Unified Human Ask Queue"]
    Q --> USER
    USER -- "Answer (Sidechain Priority)" --> BROKER
```

- **Fresh context per node:** Workers wake up with only their pre-compressed Token Skeleton + concise 1-hop findings from prerequisite nodes—never a 200k-token chat history.
- **Unified `ASK:` queue:** When a worker needs a human judgment call, it outputs `ASK: <question>` and stops. Your answer gets injected at sidechain priority so the node resumes cleanly.

---

## 5. The Research Frontier: Language-Invariant Bases & Prime Rationals

Beyond practical pre-LLM code compression (Layers 1–2), Prism also includes an experimental research track exploring whether natural language itself can be projected into a **compact, language-independent mathematical representation**:

```mermaid
flowchart LR
    DICT["Multilingual Word Graphs<br/>(EN · ES · FR · JA WordNets)"] --> PRUNE["k-Core Pruning<br/>(Strip Rare Species Twigs,<br/>Keep Everyday 'Novice Core')"]
    PRUNE --> BASIS["12-Concept Spectral Basis<br/>(Graph Laplacian Standing Waves)"]
    BASIS --> GRAM["Directed Clauses (Prism-12)<br/>Subject --[Predicate]--> Object<br/>(SVO & Japanese SOV)"]
    BASIS --> PRIME["Prime-Rational Algebra<br/>Irreducible Primes = Atoms<br/>gcd = Lossless Cancellation"]
```

In plain terms:
- **Graph Spectral Basis (`prism/graph_basis.py`, `prism/wordnet_duolingo.py`):** Words in English, Spanish, French, and Japanese share almost zero spelling—yet everyday conversational words connect to one another in remarkably similar webs. Once rare taxonomy twigs (like obscure Latin beetle species) are pruned out of real 4-language Open Multilingual Wordnets, the lowest "standing waves" of each language's word graph align **`2.8×`–`3.4×` above random chance**, even between English and Japanese (`0.10%` shared spellings).
- **Directed Compositional Grammar (`prism/grammar.py`):** Bags of words can't tell *"prism splits light"* from *"light splits prism"*. Prism-12 binds Subject, Predicate, and Object into a directional clause so both SVO (`EN/ES/FR`) and SOV (`JA`) sentences map to the exact same structure and flag role-swaps cleanly.
- **Prime-Rational Semantic Algebra (`prism/rationals.py`):** Ordinary decimal numbers only measure *size* (`12` and `13` look close). Factoring positive fractions into **prime numbers** treats each prime (`2, 3, 5, 7, ...`) as an indivisible semantic atom—so multiplying opposite concepts automatically cancels them via `gcd` reduction, noisy ratios snap to their simplest fraction via the Stern–Brocot tree, and ordered sentences encode reversibly as finite continued fractions.

> **Want the higher-level math?**
> - [Graph Laplacian & spectral clustering](https://en.wikipedia.org/wiki/Laplacian_matrix) — extracts the smooth "standing waves" of a dictionary/thesaurus graph.
> - [k-Core decomposition](https://en.wikipedia.org/wiki/Degeneracy_(graph_theory)#k-Cores) — peels away sparse outer twigs to expose the dense conversational core.
> - [Orthogonal Procrustes problem](https://en.wikipedia.org/wiki/Orthogonal_Procrustes_problem) — finds the optimal rigid rotation aligning two languages' spectral spaces.
> - [Eigenvalue perturbation (Davis–Kahan)](https://en.wikipedia.org/wiki/Eigenvalue_perturbation) — explains why removing 15% of words barely moves the underlying spectral basis.
> - [Fundamental Theorem of Arithmetic](https://en.wikipedia.org/wiki/Fundamental_theorem_of_arithmetic) — guarantees unique, lossless prime-factor chords.
> - [Tenney height](https://en.wikipedia.org/wiki/Tenney_height) — measures exact bit complexity $\log_2(a \cdot b)$ of a reduced fraction.
> - [Stern–Brocot tree](https://en.wikipedia.org/wiki/Stern%E2%80%93Brocot_tree) & [Continued fractions](https://en.wikipedia.org/wiki/Continued_fraction) — snap noisy ratios to provably simplest fractions and encode non-commutative ordered sequences reversibly via [Euclid's algorithm](https://en.wikipedia.org/wiki/Euclidean_algorithm).
> - **Prism source & data:** [Note 03](../notes/03-dictionary-graph-and-prism12-language.md) · [Note 04](../notes/04-real-wordnet-and-compositional-grammar.md) · [Note 05](../notes/05-primes-rationals-and-semantic-compression.md)

---

## 6. Honest Boundaries & Open Questions

We aim to keep Prism grounded in reproducible measurements rather than hype:

1. **Language support today:** `prism/skeleton.py` currently parses **Python** (stdlib `ast`) and **Markdown** (headings). Extending to TypeScript, JavaScript, Rust, and Go via optional Tree-sitter extractors is a top roadmap item.
2. **Real-world benchmark falsification:** Compression ratios on context size are already measured (`3×`–`10×`), and our [3 falsification tests](../notes/02-proof-sketch-and-falsification.md) spell out the downstream LLM accuracy and rework-turn benchmarks needed to prove end-to-end quality parity.
3. **Research vs. production boundary:** Layers 1–2 (`skeleton`, `envelope`, `hub`, `spectrum`) are immediately usable utilities. Layer 3 (`graph_basis`, `lang`, `grammar`, `rationals`) is exploratory mathematical linguistics—exciting, testable, and intentionally kept modular.

Interested in benchmarking, extending language parsers, or collaborating on research? Check out [CONTRIBUTING.md](../CONTRIBUTING.md) or open a [Collaboration Issue](https://github.com/seagrady22/prism/issues/new?template=collaboration.yml).
