# Prism

**Open-source, zero-dependency, CPU-only pre-LLM token compression, polyglot code skeletons, KV-cache frozen prefixes, and local agent brokerage — built to explore practical ways to reduce LLM token spend without a data center.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)
[![Zero Core Deps](https://img.shields.io/badge/Core-Pure%20Python%20Stdlib-2ea44f.svg)](tests/test_zero_deps.py)
[![Tests](https://img.shields.io/badge/Tests-117%20Passing-2ea44f.svg)](.github/workflows/ci.yml)
[![Contributions: PR Approval Required](https://img.shields.io/badge/Contributions-Approved%20PRs%20Only-orange.svg)](CONTRIBUTING.md)

> **Looking for a practical, open-source way to cut unnecessary LLM context bloat?**
> Prism pre-processes codebases and docs locally on your CPU in milliseconds—sending your model a compact, address-tagged **Token Skeleton** across Python, Markdown, TypeScript/JS, Rust, and SQL, keeping provider **KV prompt caches frozen**, and hydrating **only the exact line ranges** it asks to edit.

---

## Why Token Spend Spirals (And What We're Learning)

When you feed raw folders, long docs, or multi-turn transcripts into coding assistants, spend spirals for four reasons—and our experiments turned up two counterintuitive traps along the way:

1. **Rectangular context dumps:** Pulling whole directories and 10k-token process docs when a task touches two functions.
2. **Flat truncation breaks interfaces:** Trimming every file equally crushes tiny type/contract seams right alongside repetitive boilerplate.
3. **The KV-Cache Churn Trap:** Re-sorting or re-compressing a skeleton every turn busts provider prompt caches (`0.10×` reads vs. `1.25×` cache writes), erasing token savings unless the Turn-1 skeleton stays **byte-frozen** and edits append strictly to the tail.
4. **The Over-Compression Tax:** Blindly squeezing high-branching, thin-boundary code `4×` on Turn 1 can trigger an `8×` `fix → fix` rework loop. Knowing *when to loosen seams or isolate surgically* matters as much as compression ratio.

---

## How Prism Works (High Level)

```mermaid
flowchart LR
    A["Raw Repo & Docs<br/>(.py .md .ts .js .rs .sql)"] --> B["1. Pre-LLM Skeletonizer<br/>(Pure Python Stdlib · 0 LLM Cost)"]
    B --> C["2. 12-Band Mixer<br/>Multiband Compression +<br/>Sidechain Ducking +<br/>1-Hop Call-Graph Guards"]
    C --> D["3. FrozenPrefixSession<br/>Turn-1 Bytes Locked (KV Cache Warm)<br/>Focus = Full | Callers = Stub | Rest = Addr"]
    D --> E["LLM / Coding Agent<br/>(Reasons on Compact Map)"]
    E -- "Requests exact event IDs" --> F["4. Append-Only Exact-Span Hydrator<br/>(100% Lossless file:L1-L2 at Tail)"]
    F --> E
```

1. **Polyglot zero-dep skeletonizer (`prism.skeleton`):** Extracts every Python top-level statement, class, method, decorator, and leading comment via stdlib AST—plus Markdown (skipping fenced code blocks), TypeScript/JavaScript, Rust, and SQL DDL—into compact, address-tagged cards ranked by relative novelty or `--task` lexical relevance.
2. **12-Band engineering mixer (`prism.bands`):** Splits context into 12 software-engineering bands (`TYPES`, `CONTRACT`, `UNIT` stay crisp; giant `PROCESS`/`DEVOPS` docs hit a hard limiter). When a focus symbol or failing test fires, **sidechain ducking** drops background files to compact stubs/addresses while **1-hop call-graph guards** (`extract_call_edges`) keep immediate callers and callees visible at `[stub]`.
3. **Frozen-prefix KV cache & exact-span hydration (`FrozenPrefixSession`):** Locks Turn-1 skeleton bytes `0..len(prefix)` and appends deduplicated `+HYDRATE` / `+FOCUS_CUE` / `+DELTA_NOTE` deltas strictly to the tail so provider KV prompt caches stay warm across multi-turn sessions.

> **New to the ideas behind Prism?** Read our plain-English visual walkthrough with diagrams and links to the underlying math: [**How Prism Works →**](docs/how-prism-works.md)

---

## Measured Example: Prism Running on Its Own Unified Repo

Live, reproducible local CPU benchmark running `prism.skeleton` and `prism.hub` across all **44 tracked Python & Markdown files** in this repository (`143,281` estimated raw tokens, `676` extracted entries — **`228 ms`** extraction, **`4.7 ms`** compression, **zero LLM calls, zero third-party deps**):

| Workflow Mode | Prompt Tokens | vs. Raw Files | Reduction | What the LLM Sees |
|---|---:|---:|---:|---|
| **Raw repo dump** (44 `.py` + `.md` files) | `143,281` | `1.00×` | `0.0%` | Every byte of every file |
| **Default Multiband Skeleton** | `33,028` | **`4.34×`** | **`76.9%`** | 86 high-novelty entries full, 540 stubs, 50 addresses |
| **Task-Filtered (`--task`)** | `30,217` | **`4.74×`** | **`78.9%`** | Top 5 task-matching entries full, 661 stubs, 10 addresses |
| **Sidechain Duck + 41 1-Hop Call Guards** | `18,400` | **`7.79×`** | **`87.2%`** | Key function 100% lossless + callers/callees at `[stub]` |
| **FrozenPrefix Turn 2 (+2 Hydrated Spans)** | `19,016` *(617 new)* | **`7.53×`** | **`86.7%`** | `prefix_intact=True`: `2,457` cached-equiv cost vs. `23,770` naive re-render (**`9.67×` cache win**) |
| **5-File Feature Node (`prism.hub`, ducked)** | `5,580` *(from 29,425)* | **`5.27×`** | **`81.0%`** | Task packet + 1-hop neighbor notes + lossless focus |

> **Honest boundary:** Token counts above use Prism's `UTF-8 bytes / 4` estimator and measure input context size—not guaranteed dollar savings on every workflow. Pair `FrozenPrefixSession` with real mechanical verification gates so aggressive compression never trades Turn-1 tokens for multi-turn rework (see our [Over-Compression Tax & Rework Risk lab](lab/README.md) and [3 falsification tests](notes/02-proof-sketch-and-falsification.md)).

---

## Architecture: Clean Core vs. Research Lab

We intentionally split Prism into a **zero-dependency product core (`prism/`)** and a clearly bounded **experimental research sandbox (`lab/`)**:

```mermaid
flowchart TD
    subgraph CORE["prism/ — Zero-Dependency Product Core (Python Stdlib Only)"]
        BN["prism/bands.py · keys.py<br/>12-Band SE Rack & 4-Key Transposition (Code/Process/Ledger/Silicon)"]
        SK["prism/skeleton.py · recursive.py<br/>Polyglot Skeleton, Depth-2 Hermitian Synergy & FrozenPrefixSession"]
        FX["prism/synth.py · dsp_fx.py<br/>Reiss–McPherson FX (Anti-Alias, Soft-Knee, Unmask, M/S, Vocoder, Granular, Doppler, IR)"]
        IO["prism/mcp_server.py · hub.py · log_filter.py · binary_xray.py<br/>7-Tool Blue-Team MCP Server (<1k tok schema), Log Compressor & SSA Binary X-Ray"]
        BN --> SK --> FX --> IO
    end

    subgraph LAB["lab/ — Optional Research Sandbox (NumPy / Optional WordNet)"]
        SP["lab/spectrum.py<br/>4 / 7 / 12-Band FFT Spectroscopy, Phase Delta & Rework Risk"]
        EN["lab/envelope.py<br/>ADSR Envelopes, Cross-Bin Modulation & Sidechain Curves"]
        KN["lab/knobs.py<br/>Live Knob Deck, U-Curve Routing & Rework Strategy Simulator"]
        FL["lab/fluid.py<br/>4 / 7 / 12-Band Truecolor ASCII Fluid Lab"]
        SM["lab/graph_basis.py · lang.py · grammar.py · rationals.py<br/>WordNet Graph Laplacian, Prism-12 & Prime Rationals"]
        EN --> KN
        SP --> KN
        SP --> FL
        EN --> FL
    end

    SK -. "Consumed by (never reverse)" .-> KN
    SK -. "Visualized by" .-> FL
```

### What's New & What We're Actively Learning

| Milestone / Learning | Where It Lives | Key Takeaway |
|---|---|---|
| **Zero-Dependency Core Split** | [`prism/`](prism/), [`tests/test_zero_deps.py`](tests/test_zero_deps.py) | `prism/` runs on bare Python 3.10+ stdlib (NumPy & SciPy blocked in CI guard). Research lives cleanly in [`lab/`](lab/README.md). |
| **Polyglot Skeleton + Frozen KV Cache** | [`prism/skeleton.py`](prism/skeleton.py) | Full Python AST statements/methods/decorators + Markdown, TS/JS, Rust, SQL; `--task` relevance; 1-hop call-graph guards; byte-frozen `FrozenPrefixSession`. |
| **Blue-Team Local Hub Hardening** | [`prism/hub.py`](prism/hub.py), [`tests/test_hub_security.py`](tests/test_hub_security.py) | Per-launch private bearer token (`0600`), browser `Origin`/foreign `Host` refusal, zero arbitrary commands over HTTP, repo path confinement, sensitive-file filter. Rust prototype archived to `archive/hub-rs` to avoid doubling the security surface. |
| **12-Pole Rework Risk & Adaptive Presets** | [`lab/spectrum.py`](lab/spectrum.py), [`lab/knobs.py`](lab/knobs.py) | Measures $R_{\text{rework}} = (\text{SEP}+\text{ORD}+\text{END})/(\text{BND}+0.01)$ and compares 4 strategies (`lean_pocket`, `seam_shield`, `decompressed_focus`, `surgical_duck`) so `4×` compression doesn't turn into `8×` fix→fix loops. |
| **Live Agent Knob Deck & U-Curve Routing** | [`lab/knobs.py`](lab/knobs.py), [`skills/prism/SKILL.md`](skills/prism/SKILL.md) | Lets Claude & Antigravity adjust 12-band EQ, route `high → fast → high` (cross-family skeptic), detect gate-verified `OVER_COMP_TAX`, and rank sessions by Problem/Solution/Human-Intuition. |
| **4 / 7 / 12-Band ASCII Fluid Lab** | [`lab/fluid.py`](lab/fluid.py) | Live truecolor terminal fluid physics rendering 4-band Optical, 7-band ROYGBIV, and 12-Pole Prime Chambers (`p2..p37`), multiband pistons, and sidechain ducking. |
| **Visual Cueing & Bounded Improv Notes** | [Note 08](notes/08-synthesthesia-and-bidirectional-visual-cueing.md), [Note 09](notes/09-improv-and-tempo.md) | Bias-free spatial attention pointers (*"point here, don't prime a hypothesis"*) and musical tempo/improv (*Minor seams = fixed form; Major code = solo space; anti-rush governor*). |
| **7-Tool MCP Server, 4 Keys, Hermitian Synergy & Reiss–McPherson FX** | [`prism/mcp_server.py`](prism/mcp_server.py), [`prism/dsp_fx.py`](prism/dsp_fx.py), [Note 10](notes/10-reiss-mcpherson-dsp-and-hermitian-prism.md) | Zero-dep `<1,000`-tok MCP server (`prism_skeleton`, `prism_hydrate`, `prism_session`, `prism_spectrum`, `prism_packet`, `prism_log`, `prism_binary`), 4-Key transposition, pure-stdlib `24×24` Hermitian Jacobi Synergy, Additive Duality, and the full Reiss & McPherson DSP FX chain (`Anti-Alias`, `Unmask EQ`, `Lookahead Soft-Knee`, `Mid/Side`, `Vocoder + Ring-Diff`, `Granular`, `Doppler`, `Comb Notch`, `Repo IR`). |

---

## Quick Start

### Install Locally

```bash
git clone https://github.com/seagrady22/prism.git
cd prism
python3 -m venv .venv && source .venv/bin/activate

# Core product only (zero third-party runtime dependencies)
pip install -e ".[dev]"

# Optional: include research lab (NumPy) + WordNet experiments (SciPy + wn)
pip install -e ".[dev,lab]"
pytest -v
```

### 1. One-Line CLI Skeleton (Zero Dependencies)

```bash
# Compress files or directories with optional --task focus
python3 -m prism prism/ --task "sidechain ducking and frozen prefix"
```

### 2. Python API: Frozen-Prefix KV Cache + Exact-Span Hydration

```python
from pathlib import Path
from prism import (
    FrozenPrefixSession,
    extract_file_skeleton,
    hydrate_spans,
)

files = ["prism/skeleton.py", "prism/bands.py", "notes/07-skeletons-sidechaining-and-multiband.md"]
sources = {p: Path(p).read_text(encoding="utf-8") for p in files}
events = [ev for p, src in sources.items() for ev in extract_file_skeleton(src, p)]

# Turn 1: lock the sidechain-ducked skeleton as a byte-frozen KV-cache prefix
session = FrozenPrefixSession(
    events,
    sources,
    sidechain_key_ids=("prism/skeleton.py::compress_skeleton",),
)
t1 = session.turn_one()
print(f"Turn 1: {t1.total_prompt_tokens:,} tok (prefix={t1.prefix_sha256})")

# Turn 2: append exact lossless spans strictly to the tail (KV prefix stays 100% intact!)
t2 = session.append_delta(hydrate_ids=("prism/bands.py::multiband_compress_bands",))
print(f"Turn 2: +{t2.appended_delta_tokens:,} delta tok | prefix_intact={t2.prefix_intact} | cache_win={t2.cache_savings_ratio:.2f}x")
```

### 3. Launch the Local Prism Hub (Claude Code + Antigravity Control Deck)

```bash
python3 -m prism.hub hyper --repo . --out .prism_hub/launch_hyper.sh
.prism_hub/launch_hyper.sh
```

> Using Claude Code or Antigravity? Drop in the model-agnostic [`/prism` skill](skills/prism/SKILL.md).

### 4. Try the Research Lab (`pip install -e ".[lab]"`)

```bash
# Compare 4 rework-risk knob strategies on a slice before compressing blindly
python3 -m lab.knobs risk --files prism/skeleton.py prism/hub.py prism/bands.py

# Watch your repo flow through a live 4-, 7-, or 12-band ASCII Fluid Prism (press `b` to switch bands)
python3 -m lab.fluid --repo . --scene prism --bands 12
```

---

## Documentation, Lab & Working Notes

- [**How Prism Works (Visual Guide & Math Links)**](docs/how-prism-works.md) — Simple, high-level walkthrough with diagrams and outbound links to formal math (Wiener–Khinchin, FFT, Dynamic Range/Sidechain Compression, ADSR, Cosine/JS Divergence, Graph Laplacian, Orthogonal Procrustes, Stern–Brocot Trees, Continued Fractions).
- [**Research Lab (`lab/README.md`)**](lab/README.md) — Guide to the experimental NumPy/WordNet modules (spectroscopy, rework risk, live knob deck, fluid visualizer, Prism-12, prime rationals).
- [**Working Notes (`notes/00`–`10`)**](notes/README.md) — Chronological engineering logs, honest negative results, and falsifiable hypotheses (through [Note 10 — Reiss & McPherson DSP, 4-Key Transposition, Binary SSA DAG & Hermitian Synergy](notes/10-reiss-mcpherson-dsp-and-hermitian-prism.md)).
- [**Open Roadmap (`docs/ROADMAP.md`)**](docs/ROADMAP.md) — Self-contained tickets (`PRISM-001` 2-pane ASCII Monitor, `PRISM-003` Reverse-Prism `POST /cue`, and archived `PRISM-002` rationale).

---

## Contributing & Collaboration

Prism is MIT-licensed open source, and we actively welcome **research collaborations, joint benchmarks, and integrations** with adjacent open-source tools (multi-language AST/Tree-sitter parsers, repo-mappers, CLI output compressors, token dashboards, and local agent orchestrators).

**Contribution policy (PR-approved only):**
- **No unapproved direct contributions:** All changes must arrive via a Pull Request from a fork and receive explicit **maintainer review and approval** (`@seagrady22`) plus passing CI before merging into `main`.
- **Propose before coding big changes:** Please open a [Proposal](https://github.com/seagrady22/prism/issues/new?template=proposal.yml) or [Collaboration](https://github.com/seagrady22/prism/issues/new?template=collaboration.yml) issue first so we can align on scope.

See [**CONTRIBUTING.md**](CONTRIBUTING.md) for full review guidelines.

---

## License

[MIT](LICENSE)
