# Prism

**Open-source, CPU-only pre-LLM token compression, code skeleton hydration, and prompt-stream diagnostics — built to help reduce LLM token spend without a data center.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)
[![Zero LLM Overhead](https://img.shields.io/badge/Pre--LLM-CPU%20Only%20(Stdlib)-2ea44f.svg)](docs/how-prism-works.md)
[![Contributions: PR Approval Required](https://img.shields.io/badge/Contributions-Approved%20PRs%20Only-orange.svg)](CONTRIBUTING.md)

> **Looking for a practical, open-source way to cut unnecessary LLM context bloat?**
> Prism pre-processes codebases and documentation locally on your CPU in milliseconds—sending your model a structured, address-tagged **Token Skeleton** instead of whole raw files, then hydrating **only the exact line ranges** it asks to edit.

---

## The Problem: Why Token Spend Spirals

When you paste folders, long docs, or multi-turn transcripts into a coding assistant or LLM workflow, you pay repeatedly for three kinds of waste:

1. **Rectangular context dumps:** Pulling in entire directories and 10,000-token process docs when the task only touches two functions.
2. **Flat truncation that hurts the wrong things:** Naive context trimming cuts vital type definitions and API contracts at the same rate as repetitive boilerplate.
3. **Silent prompt drift and rework loops:** When handoff prompts bury technical intent under workflow boilerplate, agents misread the goal and burn extra turns fixing avoidable mistakes.

Prism treats raw token streams like **white light**—passing them through a lightweight local filter to separate structure, contracts, concepts, and noise *before* an LLM spends a single token.

---

## How Prism Works (High Level)

```mermaid
flowchart LR
    A["Raw Repo & Docs<br/>(Full 'White Light' Context)"] --> B["1. Pre-LLM Skeletonizer<br/>(Local CPU, ~38 ms, 0 LLM cost)"]
    B --> C["2. 12-Band Mixer<br/>Multiband Compression +<br/>Sidechain Ducking"]
    C --> D["Compact Token Skeleton<br/>(Focus = Full | Rest = Stubs/Addresses)"]
    D --> E["LLM / Coding Agent<br/>(Reasons on Small Map)"]
    E -- "Requests exact event IDs" --> F["3. Exact-Span Hydrator<br/>(100% Lossless file:L1-L2)"]
    F --> E
```

1. **Skeletonize locally (`prism.skeleton`):** Parse Python (stdlib AST, every top-level statement + class methods with decorators and leading comments), Markdown (skipping fenced code blocks), TypeScript/JavaScript, Rust, and SQL DDL into compact, address-tagged cards (`file::symbol (L10-L42)`), ranked by relative novelty or `--task` lexical relevance.
2. **Mix & compress by engineering band (`prism.bands`):** Like a studio mixing console, Prism splits context into 12 software-engineering bands (types, contracts, unit tests, core logic, docs, DevOps). Bloated low-priority docs hit a hard limiter while interfaces stay crisp. When a high-priority focus item or failing test fires, **sidechain ducking** drops background files to compact stubs or addresses while protecting 1-hop call-graph neighbors at `[stub]`.
3. **Keep KV caches warm & hydrate on demand (`FrozenPrefixSession`):** Freeze Turn-1 skeleton bytes `0..len(prefix)` and append deduplicated `+HYDRATE` / `+FOCUS_CUE` / `+DELTA_NOTE` deltas strictly to the tail so provider prompt caches stay warm across multi-turn loops.

> **New to the concepts behind Prism?** Read our plain-English visual walkthrough with diagrams and links to the underlying math: [**How Prism Works →**](docs/how-prism-works.md)

---

## Measured Example: Prism Running on Its Own Repo

Below is a live, reproducible CPU benchmark running `prism.skeleton` and `prism.hub` directly on this repository (`27` Python & Markdown files, `62,805` estimated raw tokens, measured locally in **`~38 ms`** with zero LLM calls):

| Workflow Mode | Input Tokens Sent | vs. Raw Files | Reduction | What the LLM Sees |
|---|---:|---:|---:|---|
| **Raw repo dump** (27 `.py` + `.md` files) | `62,805` | `1.00×` | `0.0%` | Every byte of every file |
| **Default Multiband Skeleton** | `12,651` | **`4.96×`** | **`79.9%`** | 46 high-novelty symbols full, 93 stubs, 21 addresses |
| **Sidechain-Ducked Skeleton** (1 key function) | `6,383` | **`9.84×`** | **`89.8%`** | Key function 100% lossless + 54 stubs + 105 addresses |
| **Sidechain Skeleton + 2 Hydrated Functions** | `7,149` | **`8.79×`** | **`88.6%`** | 3 exact lossless functions + full navigable repo map |
| **5-File Feature Node (`prism.hub`, ducked)** | `2,657` *(from 19,594)* | **`7.37×`** | **`86.4%`** | Task packet + 1-hop neighbor notes + lossless focus |

> **Honest engineering note on real-world savings:** Actual dollar savings depend on your model, prompt structure, and provider **prompt caching**. Use `prism.FrozenPrefixSession` to freeze Turn-1 skeleton bytes as a stable prefix and append newly hydrated spans at the **tail of the prompt** rather than reshuffling the skeleton every turn. `prism.skeleton` parses **Python, Markdown, TypeScript/JavaScript, Rust, and SQL DDL** out of the box with zero third-party dependencies (full multi-language Tree-sitter support is on our collaboration roadmap).

---

## Architecture at a Glance

Prism is organized into a **zero-dependency stdlib core (`prism/`)** plus optional research experiments in **`lab/`** (NumPy, with `scipy` and `wn` strictly optional for WordNet research):

```mermaid
flowchart TD
    subgraph L1["Layer 1: Token Spend Reduction & Local Orchestration"]
        SK["prism/skeleton.py<br/>AST & Heading Skeleton + Lossless Hydrator"]
        EN["lab/envelope.py<br/>12-Band EQ, ADSR, Multiband & Sidechain"]
        HB["prism/hub.py<br/>Local HTTP Node Broker + Hyper/tmux Deck"]
        EN --> SK --> HB
    end

    subgraph L2["Layer 2: Token Spectroscopy & Prompt Diagnostics"]
        SP["lab/spectrum.py<br/>Permutation-Normalized FFT & Phase-Delta Gate"]
    end

    subgraph L3["Layer 3: Experimental Semantic Compression Research"]
        GB["lab/graph_basis.py<br/>Graph Laplacian 12-Pole Basis"]
        LN["lab/lang.py & grammar.py<br/>Prism-12 Cross-Lingual Clauses"]
        RT["lab/rationals.py<br/>Prime-Rational & Continued-Fraction Algebra"]
        WN["lab/wordnet_lab.py & wordnet_duolingo.py<br/>4-Language WordNet Benchmarks"]
        GB --> LN --> RT
        GB -.-> WN
    end
```

### Quick Map of Modules & Research Notes

| Area | Modules | Purpose | Deep Dive |
|---|---|---|---|
| **Pre-LLM Token Compression** | [`prism/skeleton.py`](prism/skeleton.py), [`prism/bands.py`](prism/bands.py) | 12-band multiband limiting, sidechain ducking, relative ranking, exact-span hydration | [How Prism Works](docs/how-prism-works.md) · [Note 06](notes/06-twelve-band-eq-and-enveloping.md) · [Note 07](notes/07-skeletons-sidechaining-and-multiband.md) |
| **Local Agent Node Broker** | [`prism/hub.py`](prism/hub.py) | Zero-MCP localhost HTTP/JSON broker + 4-pane Hyper/tmux deck for ephemeral Claude & Antigravity workers | [How Prism Works](docs/how-prism-works.md#4-ephemeral-worker-nodes-prism-hub) |
| **Token Spectroscopy & Drift** | [`lab/spectrum.py`](lab/spectrum.py) | Permutation-normalized frequency spectra, phase-locked concept chords, prompt phase-delta gate | [Note 00](notes/00-founding-experiments.md) · [Note 01](notes/01-translation-phase-delta.md) · [Note 02](notes/02-proof-sketch-and-falsification.md) |
| **Semantic Basis *(Research)*** | [`lab/graph_basis.py`](lab/graph_basis.py), [`lab/lang.py`](lab/lang.py), [`lab/grammar.py`](lab/grammar.py), [`lab/rationals.py`](lab/rationals.py) | Cross-lingual 12-concept Graph Laplacian basis, SVO/SOV grammar, prime-rational & continued-fraction encodings | [Note 03](notes/03-dictionary-graph-and-prism12-language.md) · [Note 04](notes/04-real-wordnet-and-compositional-grammar.md) · [Note 05](notes/05-primes-rationals-and-semantic-compression.md) |

---

## Quick Start

### Install Locally

```bash
git clone https://github.com/seagrady22/prism.git
cd prism
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

### 1. Compress Code & Docs Before Sending to an LLM

```python
from pathlib import Path
from prism import (
    extract_python_skeleton,
    extract_markdown_skeleton,
    compress_skeleton,
    render_skeleton,
    hydrate_spans,
)

py_src = Path("lab/envelope.py").read_text()
md_src = Path("notes/07-skeletons-sidechaining-and-multiband.md").read_text()

events = (
    extract_python_skeleton(py_src, "lab/envelope.py")
    + extract_markdown_skeleton(md_src, "notes/07-skeletons-sidechaining-and-multiband.md")
)

# Sidechain-duck background symbols while keeping the active function 100% full
compressed = compress_skeleton(
    events,
    sidechain_key_ids=("lab/envelope.py::sidechain_compress_signal",),
)
print(f"{compressed.raw_total_tokens:,} -> {compressed.compressed_total_tokens:,} tok ({compressed.compression_ratio:.2f}x)")

# Render compact skeleton prompt for the LLM
sources = {"prism/bands.py": py_src, "notes/07-skeletons-sidechaining-and-multiband.md": md_src}
prompt_skeleton = render_skeleton(compressed, sources)

# Later, hydrate ONLY the exact line ranges the LLM asks to edit (100% lossless)
spans = hydrate_spans(events, sources, ["prism/bands.py::multiband_compress_bands"])
```

### 2. Inspect Token Structure & Prompt Drift (Zero LLM, `lab` extra)

```python
from lab.spectrum import tokenize, octave_spectrum, extract_phase_chords, compute_phase_delta

tokens = tokenize(open("prism/hub.py").read())
spec = octave_spectrum(tokens)        # Shuffled white-noise control == 1.00 across all bands
chords = extract_phase_chords(tokens) # Low-frequency phase-locked concept clusters

delta = compute_phase_delta(human_intent_text, relayed_prompt_text)
print(f"Rotation: {delta.channel_rotation_deg} deg | SNR shift: {delta.signal_to_overhead_db_a} -> {delta.signal_to_overhead_db_b} dB")
```

### 3. Launch the Local Prism Hub (Claude Code + Antigravity Control Deck)

```bash
python3 -m prism.hub hyper --repo . --out .prism_hub/launch_hyper.sh
.prism_hub/launch_hyper.sh
```

---

## Documentation & Underlying Math

We intentionally keep top-level explanations simple and link directly to formal references where helpful:

- [**How Prism Works (Visual Guide & Math Links)**](docs/how-prism-works.md) — High-level diagrams explaining white-light token separation, 12-band multiband/sidechain mixing, prompt phase-delta diagnostics, and links to the formal math (Wiener–Khinchin, FFT, Graph Laplacian, Orthogonal Procrustes, Jensen–Shannon divergence, Stern–Brocot trees, and continued fractions).
- [**Research Notes (`notes/00`–`07`)**](notes/) — Reproducible empirical findings, honest boundaries, and our [3 falsification tests](notes/02-proof-sketch-and-falsification.md).

---

## Contributing & Collaboration

Prism is MIT-licensed open source, and we actively welcome **research collaborations, joint benchmarks, and integrations** with adjacent open-source projects (multi-language AST/Tree-sitter parsers, repo-mappers, CLI output compressors, and local multi-agent orchestrators).

**Contribution policy (PR-approved only):**
- **No unapproved direct contributions:** All changes must go through a Pull Request from a fork and receive explicit **maintainer review and approval** (`@seagrady22`) before merging into `main`.
- **Propose before coding big changes:** Please open a [Proposal](https://github.com/seagrady22/prism/issues/new?template=proposal.yml) or [Collaboration](https://github.com/seagrady22/prism/issues/new?template=collaboration.yml) issue first so we can align on scope before you invest time in a PR.

See [**CONTRIBUTING.md**](CONTRIBUTING.md) for the full review workflow and test requirements.

---

## License

[MIT](LICENSE)
