<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/seagrady22/prism/main/assets/logo/out_2d/prism-logo-2d-wordmark.svg">
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/seagrady22/prism/main/assets/logo/out_2d/prism-logo-2d-wordmark-light.svg">
    <img alt="PRISM — Crystal Dispersion Logo" src="https://raw.githubusercontent.com/seagrady22/prism/main/assets/logo/out_2d/prism-logo-2d-wordmark.svg" width="560">
  </picture>
</p>

# Prism

**Spectral code intelligence, surgical editing, and pre-LLM control — give your coding agent the whole repo without paying for the whole repo.**

[![Website](https://img.shields.io/badge/Website-prismhz.dev-00E5FF.svg)](https://prismhz.dev)
[![Whitepaper](https://img.shields.io/badge/Whitepaper-v0.17.0-0969da.svg)](https://github.com/seagrady22/prism/blob/main/docs/WHITEPAPER.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/seagrady22/prism/blob/main/LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](https://github.com/seagrady22/prism/blob/main/pyproject.toml)
[![Zero Core Deps](https://img.shields.io/badge/Core-Pure%20Python%20Stdlib-2ea44f.svg)](https://github.com/seagrady22/prism/blob/main/tests/test_zero_deps.py)
[![MCP Schema](https://img.shields.io/badge/MCP%20Tools-7%20Tools%20%3C1k%20Tokens-6f42c1.svg)](https://github.com/seagrady22/prism/blob/main/prism/mcp_server.py)
[![SPL Execution](https://img.shields.io/badge/Companion-SPL%20Dual--Kernel%20Sandbox-orange.svg)](https://github.com/seagrady22/prism/blob/main/docs/SPL_INTEGRATION.md)
[![ORCID](https://img.shields.io/badge/ORCID-0009--0002--3117--3978-A6CE39.svg)](https://orcid.org/0009-0002-3117-3978)

Prism is a zero-dependency, CPU-only **spectral code analyzer and agent control stack**. Instead of feeding a flat, undifferentiated wall of text to an LLM, Prism refracts a repository into **Hz frequency bands, optical color roles, and 12 software-engineering domains** — pairing `4–8×` smaller code maps and `100%` byte-exact source hydration with **refactoring graph intelligence**, **C++20 / native binary analysis**, **deterministic security & AI-stack audits**, **exact-rational `.ac` verification**, **live prompt/trajectory guardrails**, and airgapped dual-kernel runtime verification via companion **[Sealed-Programmable Linux (`SPL`)](#sealed-execution--runtime-verification-sealed-programmable-linux-spl)**. Every change is tested on Linux and Windows.

### Beyond Compression: What Prism Does

| Capability Pillar | What It Unlocks | Key Entry Points |
|---|---|---|
| **Spectral Token Binning & Surgical Hydration** | Separates raw tokens by Hz frequency, 7-band optical color, 12 semantic primes, and 12 engineering domains (`6` Major logic ↔ `6` Minor seams) so models alter *only* the target band and return exact changes. | [`prism/bands.py`](https://github.com/seagrady22/prism/blob/main/prism/bands.py) · [`prism/platonic_hz.py`](https://github.com/seagrady22/prism/blob/main/prism/platonic_hz.py) · `prism skeleton` · `prism_hydrate` |
| **Refactoring & Architecture Intelligence** | Spectral graph partitioning (subsystems + nodal bridges), weakest-edge cycle cuts, git-vs-code implicit-contract detection, minimal blast-cone test waves, 1-WL clone/chiral detection, name-vs-body drift, and test-first `SPL` refactors. | [`prism/eidophone.py`](https://github.com/seagrady22/prism/blob/main/prism/eidophone.py) · [`prism/build_planner.py`](https://github.com/seagrady22/prism/blob/main/prism/build_planner.py) · `prism isomers` · `prism phase-delta` · [`prism spl refactor`](https://github.com/seagrady22/prism/blob/main/docs/spl-refactor.md) |
| **C++20, Native Binaries & Hybrid Python↔C++ Apps** | C/C++/CUDA header & `#include` cone extraction, 4-tier Python→C++ promotion tagging, `.wasm`/`.dylib`/`.so`/`.o` Binary X-Ray, Three-Space Source→Asm→Binary audits, and C++20 + 0-import standalone WASM engineering. | [`prism/py_to_cpp_tagger.py`](https://github.com/seagrady22/prism/blob/main/prism/py_to_cpp_tagger.py) · [`prism/binary_xray.py`](https://github.com/seagrady22/prism/blob/main/prism/binary_xray.py) · [`docs/cpp-and-benchmarks.md`](https://github.com/seagrady22/prism/blob/main/docs/cpp-and-benchmarks.md) · `prism_binary` |
| **Deterministic Code & AI-Stack Security Audits** | Static AST/ReDoS defect scans, chiral guard-order bugs (`[guard, sink] != 0`), eval-grader scars, and dataset PII/decontamination gaps across Python, Rust, C/C++, TS/JS, Go, and more. | `prism xray --llm` · `prism_spectrum` · [`prism/defects.py`](https://github.com/seagrady22/prism/blob/main/prism/defects.py) |
| **Acceptance Criteria (`.ac`) & Periodic Primes** | Exact-rational symbolic discovery (`prism ac audit`, 9 engines, 6 conservation classes), release-contract snapshots, density-paged Periodic Table prime encoding, and 12 scientific spectroscopy lenses. | `prism ac audit` · `prism snapshot` · `prism primes` · `prism chem` / `topo` / `thermo` |
| **Live Agent Control, Helix & Sealed Execution (`SPL`)** | 4-part prompt-contract linting, trajectory rabbit-hole watchdog, counterfactual replay, self-healing `90°`-corridor multi-model Helix audits, localhost Prism Hub, and airgapped dual-kernel **[`SPL`](https://github.com/seagrady22/sealed-programmable-linux)** microVM execution with zero API keys in guest RAM. | [`prism/prompt_lint.py`](https://github.com/seagrady22/prism/blob/main/prism/prompt_lint.py) · [`prism/watchdog.py`](https://github.com/seagrady22/prism/blob/main/prism/watchdog.py) · [`prism/spl_agent.py`](https://github.com/seagrady22/prism/blob/main/prism/spl_agent.py) · [`prism/helix_spl.py`](https://github.com/seagrady22/prism/blob/main/prism/helix_spl.py) · [`SPL_INTEGRATION.md`](https://github.com/seagrady22/prism/blob/main/docs/SPL_INTEGRATION.md) |

```bash
uvx --from git+https://github.com/seagrady22/prism prism xray .     # try it without installing
pip install git+https://github.com/seagrady22/prism                 # or install it
```

These lines install the newest version from GitHub and need Git. Without Git: `pip install https://github.com/seagrady22/prism/archive/main.zip`. On Windows, write `py -m pip` if `pip` is not found.

To update, close your editor and run the `pip` line with `--force-reinstall`. Without it, pip keeps the copy you have while the version number is the same.

Real output on [`allenai/dolma`](https://github.com/allenai/dolma) (commit `669f534`, trimmed):

```text
PRISM X-RAY · allenai_dolma (400 files · 5623.2 ms · zero external deps)
1. TOKEN COMPRESSION (LOSSLESS SKELETON)
   Raw tokens        : 486,445 (2,978 symbols across 400 files)
   Stub skeleton     : 102,761 tokens (4.73x compression · 78.9% boilerplate reducible)
   Multiband (12-bin): 79,966 tokens (6.08x compression)
   Lossless hydration: 100.0% exact line-span match verified
2. ARCHITECTURE & DEPENDENCY GRAPH
   Dependency cycles : 2 cycle(s) spanning 6 module(s)
     - [2 files] src/filters.rs <-> src/shard.rs | cut: src/filters.rs -> src/shard.rs
3. DETERMINISTIC CODE & AI-STACK SCARS (13 found: 0 critical, 13 high)
   [HIGH    ] pii_regex_unescaped_backspace @ python/dolma/taggers/pii.py:62
```

Expect seconds on CPU, depending on repo size: 5.6 s here (Apple M1 Max, default 400-file sample). An earlier release took 2.68 s on a 200-file sample. "Lossless" in the output refers to hydration; the map itself omits code.

**Connect your agent** (run from your repo):

```bash
# Claude Code
claude mcp add prism -- uvx --from git+https://github.com/seagrady22/prism prism-mcp --root "$(pwd)"
# Codex
codex mcp add prism -- uvx --from git+https://github.com/seagrady22/prism prism-mcp --root "$(pwd)"
# Cursor: prints JSON for .cursor/mcp.json
prism mcp-config --client cursor --root .
# VS Code with Copilot: prints JSON for .mcp.json
prism mcp-config --client vscode --root .
# Visual Studio: prints JSON for .vs\mcp.json in the solution folder
prism mcp-config --client visualstudio --root .
```

On Windows, PowerShell needs quotes around the dashes: `claude mcp add prism "--" uvx ...`. In cmd, also write `%CD%` for `$(pwd)`. Or run `prism mcp-config` and paste the line it prints, which works in both.

`uvx` looks for the newest version at every start, so the server needs a connection to start. To work without one, install Prism with `pip` and use what `prism mcp-config` prints.

To share three folders with one Prism server, repeat `--root` for each folder you want it to read.
The generator prints the configuration and leaves your settings unchanged. With no `--root`, it uses the current directory.

```bash
prism mcp-config --client codex --root ./app --root ./library --root "./test fixtures"
```

**What it saves after hydration**, on 8 of Prism's own Python modules:

| Prompt tokens | Raw files | Prism | Net saving |
|---|---:|---:|---:|
| Turn 1: code map | 107,607 | 12,909 | 88.0% (8.34x) |
| Turn 2: map + 5 functions hydrated (+4,057) | 107,607 | 16,966 | 84.2% (6.34x) |
| **Both turns, total input** | **215,214** | **29,875** | **86.1% (7.20x)** |

Tokens are estimated as characters / 4, and prompt-cache discounts are excluded. [Reproduce it](#python-api-and-benchmark). Savings shrink as the agent hydrates more, and small files gain little. Results also vary by language: in our [21-repo audit](https://github.com/seagrady22/prism/blob/main/docs/LLM_TRIAD_AUDIT.md), Python averaged 2.28x and C 8.23x. These figures measure tokens, not agent success rate.

---

## Spectral Token Separation: Frequency (Hz), Color & Domain Mapping

Most developer tools treat a repository as a flat stream of undifferentiated text ("white light") and compress or truncate every file with a single blunt volume knob. Prism instead runs a deterministic spectral prism on your local CPU that separates a token stream along **three simultaneous axes** before a model reads or edits a single line:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/seagrady22/prism/main/assets/diagrams/prism-spectral-editing-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/seagrady22/prism/main/assets/diagrams/prism-spectral-editing-light.svg">
    <img alt="Prism Spectral Token Separation and Closed-Loop Surgical Model Editing — separating a raw token stream by Hz frequency, optical color, and 12 engineering domains so a coding model edits only the target band and returns exact changes" src="https://raw.githubusercontent.com/seagrady22/prism/main/assets/diagrams/prism-spectral-editing-dark.svg" width="100%">
  </picture>
</p>

### How Prism Characterizes Every File & Token Stream

1. **By Frequency (`Hz` / Spatial Wavelength & Platonic 4-Shell — [`prism/platonic_hz.py`](https://github.com/seagrady22/prism/blob/main/prism/platonic_hz.py), [`lab/spectrum.py`](https://github.com/seagrady22/prism/blob/main/lab/spectrum.py)):**
   - **Low-Hz (`DC` / `Dipole`, `128–512+` tokens/cycle):** module boundaries, public interfaces, narrative arcs, and cross-file architecture that rarely change mid-task and stay byte-frozen across turns.
   - **Mid-Hz (`Quadrupole`, `16–64` tokens/cycle):** classes, functions, methods, and control-flow blocks.
   - **High-Hz (`Nyquist`, `2–8` tokens/cycle):** exact statements, boundary guards, operators, and literal expressions pulled verbatim *only* for the exact symbol being edited.
   - Computed locally via pure-stdlib 1D Radix-2 FFT on line complexity density, 8 log-spaced Wiener–Khinchin spatial octaves normalized against a random-permutation null (`1.00×`), and an exact 3D Regular Icosahedron 4-shell Laplacian transform (`DC`, `Dipole`, `Quadrupole`, `Octupole/Nyquist`) across Prism's 12 bands.
2. **By Optical Color & 12 Semantic Prime Poles ([`prism/bands.py`](https://github.com/seagrady22/prism/blob/main/prism/bands.py), [`lab/fluid.py`](https://github.com/seagrady22/prism/blob/main/lab/fluid.py)):**
   - Splits every token into **7 ROYGBIV optical bands** — **Violet** (rare domain concepts), **Blue** (functions/actions), **Cyan** (types/schemas), **Green** (literals), **Amber** (keywords), **Orange** (operators), and **Red** (syntax/layout) — or **12 prime-indexed semantic poles** (`ENT`, `SET`, `BND`, `GEN`, `TRN`, `END`, `LNK`, `SEP`, `ORD`, `MAG`, `TRU`, `ERR`; primes `2..37`).
   - From those poles, Prism computes **Over-Compression Rework Risk** before Turn 1: `R_rework = (SEP + ORD + END) / (BND + 0.01)`. Files rich in branching/sequencing glue relative to explicit type/contract boundaries (`BND`) automatically loosen into `warm_contour` (preserving `assert`, `raise`, `if`, and `return` lines verbatim) or `seam_shield` instead of starving the model into a `fix → fix` loop.
3. **By Software-Engineering Domain (`12` SE Bands — [`prism/skeleton_types.py::infer_se_band`](https://github.com/seagrady22/prism/blob/main/prism/skeleton_types.py), [`prism/bands.py`](https://github.com/seagrady22/prism/blob/main/prism/bands.py)):**
   - Every file and symbol is automatically mapped by path and signature into **6 Major (implementation) ↔ 6 Minor (interface/seam) pairs**:
     - **Air / Form (`1.15:1–1.5:1`, kept crisp):** `TYPES` (↔ `MODEL`), `CONTRACT` (↔ `CONTROLLER`), `UNIT` (↔ `INTEGRATION`).
     - **Mid / Active Logic (`3:1–4:1`, focus full + 1-hop stubs):** `MODEL`, `CONTROLLER`, `VIEW`, `DOMAIN`, `ARCH`.
     - **Sub / Bulk & Ops (`8:1–12:1`, hard-limited):** `INTERACTION`, `INTEGRATION`, `DEVOPS`, `PROCESS`.

### Why This Matters for a Model: Receive → Bin → Alter → Return Exact Changes

Token reduction is only a side effect. The deeper win is **band-isolated control over how a model perceives and edits code**:

- **Structured reception instead of flat white light:** A model receiving a frequency- and domain-binned stream immediately knows which tokens are **immutable Form** (`TYPES`, `CONTRACT`, `UNIT`), which tokens are **active Solo logic** (`MODEL`, `CONTROLLER`), which symbols are **1-hop callers/callees** guarding the blast radius, and where branching rework risk (`R_rework`) is concentrated — without wasting attention wading through 4,000-line runbooks or CI YAML.
- **Surgical, band-isolated alteration:** When the model wants to modify a function (for example `engine.cpp::solve` in `[MODEL]`), it hydrates *only* that exact high-Hz span (`prism_hydrate` / `FrozenPrefixSession`) while keeping `abi.h` (`[TYPES]`), `test_engine.cpp` (`[UNIT]`), and 1-hop callers pinned in view. Unrelated bands are ducked out of the edit surface via sidechain ducking and dynamic unmasking EQ ([`prism/dsp_fx.py`](https://github.com/seagrady22/prism/blob/main/prism/dsp_fx.py)).
- **Returning only the exact changes intended:** Because every edit is anchored to an explicit addressed span inside a single characterized band — with frozen interfaces and 1-hop signatures visible throughout — the model stops hallucinating field renames, stops leaking incidental churn into adjacent domains, and returns **strictly the targeted diff** it wanted, verified afterward by blast-cone tests, `prism phase-delta`, `prism timelapse`, and test-first **[`prism spl refactor`](https://github.com/seagrady22/prism/blob/main/docs/spl-refactor.md)** inside airgapped **[`SPL`](#sealed-execution--runtime-verification-sealed-programmable-linux-spl)** microVMs.

See [`docs/binning-and-mathematics.md`](https://github.com/seagrady22/prism/blob/main/docs/binning-and-mathematics.md) for the exact transfer functions, octave equations, and rework-risk thresholds, or run `python3 -m lab.fluid --repo . --bands 7` to watch your own repo refract into color bands live in the terminal.

---

## Refactoring Intelligence & C++20 / Native App Engineering

Because Prism models code as coupled frequency graphs, domain seams, and compiled byte streams — not just text — a major focus of Prism is **safe, mechanical refactoring** and **understanding C++20, native binaries, and hybrid Python ↔ C++ applications**.

### 1. Refactoring Intelligence: Know What to Freeze, Cut, Deduplicate, or Leave Alone

| Refactoring Question | Prism Engine | What It Computes (Local CPU, Stdlib Only) |
|---|---|---|
| **Where are the real subsystem boundaries — and which bridge files must freeze first?** | **Code Eidophone** ([`prism/eidophone.py`](https://github.com/seagrady22/prism/blob/main/prism/eidophone.py)) | Solves the normalized Graph Laplacian (`L_sym u_k = λ_k u_k`) over static import/`#include`/call graphs (`Python`, `TS/JS`, `C/C++`, `Rust`, `Swift`). Vibrating lobes reveal true decoupled subsystems regardless of folder layout; **nodal lines (`|ψ_k| ≈ 0`)** pinpoint the exact load-bearing bridge files to freeze in Wave 0; edge tension ranks the 1–3 edges to cut dependency cycles. |
| **Which files share hidden implicit contracts with zero static imports?** | **Dual-Laplacian Modal Mismatch** (`analyze_modal_mismatch`) | Compares static code coupling (`L_code`) against git commit co-change coupling (`L_git`) to expose files that repeatedly break or move together without an explicit import edge. |
| **In what order should multi-ticket refactors land — and which tests actually matter?** | **Minimal-Build Wave Planner** ([`prism/build_planner.py`](https://github.com/seagrady22/prism/blob/main/prism/build_planner.py)) | Computes exact reverse transitive **Blast Cones** `B(S)` (`10–40×` smaller affected test slices), pins Nodal Spine & shared headers (`.h`/`.hpp`/`.sql`) into **Wave 0 Interface Freeze**, layers remaining tickets into disjoint topological antichain waves, and schedules risk-stratified Dorfman/Hwang group-test batches. |
| **Where are renamed structural clones or inverted security guards?** | **1-WL Isomers & Chiral Audit** ([`prism/isomers.py`](https://github.com/seagrady22/prism/blob/main/prism/isomers.py), `prism isomers`) | Runs gauge-invariant 1-WL Weisfeiler-Leman AST graph hashing to surface renamed/structural clones (`EXACT_CANON`, retrograde/contrapuntal pairs) ready for consolidation, and detects chiral parity bugs (`[guard, sink] != 0`) where a sensitive sink executes *before* its safety check. |
| **Did a function's name drift away from what its body now does?** | **Blind Normalization & Phase Delta** ([`prism/blind_prime.py`](https://github.com/seagrady22/prism/blob/main/prism/blind_prime.py), `prism phase-delta`) | Alpha-normalizes code to strip name-priming bias (`@F0`, `f0`, `v0`) and computes angular drift `Δφ` (`0°–90°`) between a symbol's name prior and its blind operational body — catching stale, drifted, or lying names during refactors. |
| **Did a past fix harden the architecture or start a bypass chain?** | **Causal Bug Timelapse** ([`prism/timelapse.py`](https://github.com/seagrady22/prism/blob/main/prism/timelapse.py), `prism timelapse`) | Walks `git log --follow` + `git blame` on diff hunks, AST-normalizes historical frames to separate real behavioral shifts from chore churn, and scores patches as `STRUCTURAL_HARDENING` vs. `DENYLIST_ACCRETION_WARNING`. |
| **How do you run candidate refactors safely before merging?** | **Test-First SPL Refactoring** ([`prism/spl_refactor.py`](https://github.com/seagrady22/prism/blob/main/prism/spl_refactor.py), [`docs/spl-refactor.md`](https://github.com/seagrady22/prism/blob/main/docs/spl-refactor.md)) | Commits a frozen temporary test set before editing, checks each candidate inside airgapped **[`SPL`](#sealed-execution--runtime-verification-sealed-programmable-linux-spl)** microVMs, and emits a clean local branch containing only the verified product change. |

Prism continuously dogfoods this refactoring stack on itself — verifying candidate patches inside airgapped `SPL` dual-kernel microVMs — evolving its core from `v0` to `v27` (`272` modules) at **`0` import cycles** and **`100%` hardening** ([`docs/PRISM_EVOLUTION_MATRIX.md`](https://github.com/seagrady22/prism/blob/main/docs/PRISM_EVOLUTION_MATRIX.md)).

### 2. Understanding C++20, Native Binaries & Hybrid Python ↔ C++ Apps

Prism treats **Modern C++20** and **compiled machine code** as first-class spectral citizens across the full lifecycle from Python prototype to C++20/WASM binary ([`docs/cpp-and-benchmarks.md`](https://github.com/seagrady22/prism/blob/main/docs/cpp-and-benchmarks.md)):

- **C / C++20 / CUDA Structural Skeletons & `#include` Cones:** Prism's zero-dep C/C++/CUDA extractor ([`prism/skeleton.py`](https://github.com/seagrady22/prism/blob/main/prism/skeleton.py)) and `#include` graph builder ([`prism/eidophone.py`](https://github.com/seagrady22/prism/blob/main/prism/eidophone.py)) map namespaces, classes, structs, templates, and header blast cones — achieving **`5.07×–9.05×`** lossless compression on real C++20 headers and **`8.23×` on C / `6.29×` on CUDA** across the 21-repo audit (including `llama.cpp` and `llm.c`).
- **Python ↔ C++ Prime Promotion Tagger ([`prism/py_to_cpp_tagger.py`](https://github.com/seagrady22/prism/blob/main/prism/py_to_cpp_tagger.py)):** Combines stdlib AST loop/arithmetic analysis with Prism's 12-pole Hermitian purity to classify every function in a Python or hybrid app into four actionable refactoring tiers:
  1. `ALREADY_NATIVE_BOUNDARY` — existing `pybind11`/`nanobind`/`Cython`/`ctypes`/`cffi` seams.
  2. `PRIME_FOR_CPP_PROMOTION` — pure compute/numeric/graph/parsing kernels worth accelerating `10×–1,000×` in C++20.
  3. `SPLIT_HYBRID_CANDIDATE` — mixed I/O + compute functions where extracting the inner compute core to C++ raises architectural purity.
  4. `STAY_PYTHON_GLUE` — dynamic orchestration/CLI/ORM code where porting to C++ would be anti-pattern theater.
- **Three-Space Analysis (Source → Assembly → Binary) & `prism_binary` ([`prism/binary_xray.py`](https://github.com/seagrady22/prism/blob/main/prism/binary_xray.py), [`lab/cpp_study.py`](https://github.com/seagrady22/prism/blob/main/lab/cpp_study.py)):** Inspects compiled **`.wasm`**, **ARM64 Mach-O `.dylib`**, **ELF `.so`**, and **`.o`** binaries directly on CPU with zero dependencies:
  - Measures **Shannon entropy ($H$)** and **4-byte harmonic lane entropy / $P_4$ crystal peaks**, masking register coloring and PC-relative offsets to reveal **`5×–40×` more unfactored duplicate composites** (such as unrolled destructors or inlined template fanout).
  - Quantifies the **BND Evaporation Law** (`12.9%` semantic boundary density in C++20 Source → `0.1%` in Assembly → `0.0%` in Binary, showing why `-O2` legally deletes UB-guarded branches like signed-overflow checks) and the **Optimization–Linkability Conservation Law** (proving why explicit `extern "C"` + zero-copy `std::span` batch seams are mandatory for safe native boundaries).
- **C++20 + 0-Import Standalone WASM Methodology & Native Engine Branch:** One single C++20 core header compiles both to SIMD/multi-threaded native libraries (`.dylib`/`.so`, hardened with ASan + UBSan + TSan) and `13–31 KB` zero-import standalone `.wasm` — delivering **`100×–2,130×`** batch speedups over pure Python with automatic fallback parity ([full benchmarks & caveats](https://github.com/seagrady22/prism/blob/main/docs/cpp-and-benchmarks.md), plus Prism's experimental libc-only C++20/WASM kernel suite on [`feat/native-engine`](https://github.com/seagrady22/prism/tree/feat/native-engine/native)).

---

## Core commands

| Command | What it does |
|---|---|
| `prism xray .` | Reports 12-band token profile, dependency cycles (with weakest cut edges), untested hubs, and risky code patterns. Add `--llm` for eval and dataset checks, `--json` for machines, or `--fail-on-critical` for CI. |
| `prism skeleton src/` | Prints a compact path-grouped, domain-tagged code map (`## path` + `::symbol`). Add `--task "..."` to focus it, `--warmth 0.55` for soft-knee `[contour]` guards, or `--blind` for address-only alpha-normalized auditing (`@F0`, `L1-L12`, `f0`, `v0`). |
| `prism focus src/ --task "..."` | Lambdaphone / spectral task focus: ranks and shapes the minimal cross-file packet around a task while locking `TYPES`/`CONTRACT`/`UNIT` seams and 1-hop callers. |
| `prism isomers src/` | Runs gauge-invariant 1-WL structural clone detection (`EXACT_CANON`, retrograde/contrapuntal pairs) and chiral commutator security audits (`[guard, sink] != 0`). |
| `prism phase-delta src/` | Measures Name-vs-Prime Phase Delta (`Δφ` in `0°–90°`), comparing each symbol's name prior against its blind alpha-normalized body to flag lying or drifted names (`--fail-on-lie`, `--json`). |
| `prism timelapse <repo> <sha>` | Traces security fixes backwards via `git log --follow` + `git blame`, AST-normalizing frames to score `STRUCTURAL_HARDENING` vs. `DENYLIST_ACCRETION_WARNING`. |
| `prism ac audit <file.ac>` | Exact-rational symbolic discovery (`v0.20.0`): compiles 9 symbolic engines, proves 6 minimal-basis conservation classes, probes empty space for poles/knees/flips, and diffs releases (`prism ac diff`). |
| `prism double-helix recurse --root .` | Self-healing & retrograde 4-agent `90°`-offset Double Helix + **[SPL](#sealed-execution--runtime-verification-sealed-programmable-linux-spl)** with `.git`-free `t-1` causal cones and `.ac` conservation Lyapunov barriers ([`prism/helix_spl.py`](https://github.com/seagrady22/prism/blob/main/prism/helix_spl.py)). |
| `prism spl refactor plan.json` | Test-first refactored branches checked in airgapped **[SPL](#sealed-execution--runtime-verification-sealed-programmable-linux-spl)** microVMs ([`docs/spl-refactor.md`](https://github.com/seagrady22/prism/blob/main/docs/spl-refactor.md)); `prism spl-agent` runs the zero-key in-VM harness over `virtio-serial` ↔ host `spl_secret_proxy` ([`prism/spl_agent.py`](https://github.com/seagrady22/prism/blob/main/prism/spl_agent.py)). |
| `prism snapshot . --out ../checks` | Generates [contract unit tests and metest goals](https://github.com/seagrady22/prism/blob/main/docs/release-snapshots.md) from Python source. |
| `prism primes src/` | Density-Paged Suspect Prime Engine (`v0.17.0`, aliases: `periodic`, `atoms`, `suspect`): maps standalone concepts to 2-byte primes `P = (D << 8) \| L` and IUPAC Periodic Table elements (`D=0` = 54 primes → `H..Xe`) while compressing composites into unlabeled prime products & formulas (`9.17×` compact graph / `149.86×` source compression across `prism/`, 100% lossless round-trip). Also accepts `--equations "F=m*a; E=m*c^2"`. |
| `prism log` / `prism hub` / `prism mcp --root .` | Error-preserving log compression (`pytest`/compiler/`git diff`), localhost token-gated ephemeral worker Hub, and the `<1k`-token 7-tool stdio MCP server. |

Additional zero-dependency scientific CLI analyzers (`v0.6.0–v0.16.0`): `prism chem`, `prism topo`, `prism thermo`, `prism kinetics`, `prism stoich`, `prism psycho`, `prism field`, `prism fluor` (FRET/NNLS fluorescence cytometry), and `prism furnace` (Gor'kov acoustic focusing & contention ratchet VM). See the **[Technical Whitepaper (`docs/WHITEPAPER.md`)](https://github.com/seagrady22/prism/blob/main/docs/WHITEPAPER.md)** for full equations and verified benchmarks.

X-Ray findings come from deterministic heuristics. Treat them as leads to review, not confirmed bugs. The dependency graph reads Python, JavaScript/TypeScript, C/C++, Rust, and Swift, and most checks read Python only. The report names the languages it did not read.

### Language coverage

Measured from [`prism/skeleton.py`](https://github.com/seagrady22/prism/blob/main/prism/skeleton.py):

- **8 core structural extractors:** Python (stdlib `ast`), TypeScript/JavaScript, Rust, Go, Zig, C/C++/CUDA, SQL, and Markdown.
- **1,246 lightweight extractors:** mostly pattern-based, covering everything from Java and Kotlin to niche config and data formats. Expect shallower structure than the core eight.
- **5,901 recognized file suffixes** in total. That counts suffixes, not languages.

### MCP tools

All 7 tool schemas fit under 1,000 tokens, and [CI](https://github.com/seagrady22/prism/blob/main/.github/workflows/ci.yml) enforces that hard ceiling.

| MCP tool | What it gives your agent |
|---|---|
| `prism_skeleton` | Address-tagged code map (supports `blind=True` address-only mode); files of 400 tokens or fewer pass through unchanged |
| `prism_hydrate` | Exact source lines by `event_ids`, line ranges (`["10-45"]`), or constants |
| `prism_session` | Byte-frozen prompt prefix, with hydrated spans appended at the tail |
| `prism_packet` | Budget-capped task packet (5 modes + `blind=True`) that protects call-graph neighbors |
| `prism_spectrum` | Token and risk profile, plus `audit="xray"`, `audit="llm"`, and `audit="phase_delta"` scanners |
| `prism_log` | Shorter `pytest`, compiler, `git diff`, and bash logs that keep the errors |
| `prism_binary` | Inspection of `.wasm`, `.dylib`, `.so`, and `.o` files |

### Lossless fallback for mixed files

[See the codec design, measured results and reproduction steps](https://github.com/seagrady22/prism/blob/main/docs/lossless-packing.md).

Use `prism_skeleton` with `{"paths":["app.py","notes.md"],"pack":"lossless"}` to combine ordinary identifiers and complete fallback text. The normal skeleton remains the default. The existing `fast` and `dense` modes still carry identifiers only.

- Each path in `fallback_files` has a complete copy of its decoded text inside `packed_ids`. Treat this string as private. Compression does not provide encryption.
- Fallback applies to files at or below `passthrough_below_tokens` (default 400), files with missing or ambiguous identifiers, and files where a name list would be as large as the text. Set the threshold to 0 to disable the small-file rule.
- Pass `path` and `packed_ids` to `prism_hydrate`. An indexed file returns the ordered identifiers. A fallback file returns its exact text in `spans[0].source`, including the final newline and original line endings. For a large fallback, specify `lines` or `allow_large: true`. A unique name or ordinal remains selectable with `event_ids`.
- The server verifies the allowed path, source digest and decoded contents before returning text. Keep the originals. The budget, file limits and blind-mode restrictions apply to all packed modes.

The stdlib functions `prism.id_codec.pack_fallback(pieces, optimize=True)` and `unpack_fallback(packet)` round-trip ordered strings, including empty strings. Length framing avoids reserved delimiters. `pack_files` and `unpack_files` handle mixed packets with per-path hashes. The new PF format is opt-in and the previous P1 packets remain readable.

### Reversible identifiers

Set `pack` on `prism_skeleton` to get a portable identifier index. The normal skeleton remains the default. The identifier-only modes index every name in each file, including small files. Omit task filters, band settings and blind mode. If the packet exceeds `max_tokens`, split the batch or raise the budget. Prism refuses partial packets.

1. Call `prism_skeleton` with `{"paths":["app.py","lib.py"],"pack":"dense"}` and keep the returned `packed_ids` string.
2. Pass that string and `"path":"app.py"` to `prism_hydrate` to list that file's identifiers. Use the canonical path from `files`.
3. Add `"event_ids":["::main"]` to fetch an exact name or `"event_ids":["@1"]` to fetch the first entry. Request at most 32 entries. For raw lines or constants use the usual unpacked call.

`fast` shares path and name prefixes, encodes numeric sequences and repeated lists, then tries DEFLATE. `dense` also tries LZMA on larger blocks. Prism chooses a representation by UTF-8 size including Base85 for compressed bytes. Model token counts depend on the tokenizer. The packet contains names, paths and source hashes. Treat it as private. Original files are required.

Hydration checks the allowed path, SHA-256 of the source bytes and ordered identifiers again. Changed sources, duplicate names and unknown selectors fail explicitly. The server never opens a path from the packet or autocorrects packed selectors. Packets work across server restarts.

For local indexes, `prism.id_codec.pack_ids(records, dense=True)` and `unpack_ids(packet)` round-trip ordered pairs of paths and identifier tuples. `decode_records(text)` reads the earlier text format. The MCP layer prepends each file's SHA-256 to its identifier tuple. Local archives can keep hashes in a separate manifest.

Cursor, VS Code with Copilot, Antigravity, Windsurf, and Claude Desktop use this JSON:

```json
{
  "mcpServers": {
    "prism": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/seagrady22/prism", "prism-mcp", "--root", "/path/to/your/repo"]
    }
  }
}
```

---

## Proof: Empirical Audit of 21 Flagship Open-Source AI Repos & 20 arXiv Papers

We ran `prism/llm_anatomy.py` across **`21` open LLM/Dataset/Eval repositories** (`OLMo`, `DeepSeek-V3/R1`, `Qwen2.5/3`, `Llama`, `Gemma`, `Mistral`, `llm.c`, `llama.cpp`, `dolma`, `datatrove`, `RedPajama`, `the-pile`, `starcoder2`, `lm-evaluation-harness`, `simple-evals`, `SWE-bench`, `LiveCodeBench`, `inspect_ai`, `evalplus`) + **`20` arXiv technical reports** (`820` PDF pages).

Full reproducible tables & commands: **[`docs/LLM_TRIAD_AUDIT.md`](https://github.com/seagrady22/prism/blob/main/docs/LLM_TRIAD_AUDIT.md)** · Verified upstream bug briefs: **[`docs/proof_points/UPSTREAM_BUG_BRIEFS.md`](https://github.com/seagrady22/prism/blob/main/docs/proof_points/UPSTREAM_BUG_BRIEFS.md)**

| Metric / Discovery | Measured Number | Concrete Evidence |
|---|---:|---|
| **Skeleton Compression, 100% Exact Hydration** (`876` files, `2.94M` raw tokens) | **`5.68×` stub / `7.86×` multiband** (`82.4%` reducible) | `0` disjoint span violations across `12,166` events; **`100.0%` exact lossless hydration**. Papers `21.11×`, YAML `13.37×`, C `8.23×`, CUDA `6.29×`, Rust `4.97×`, Python `2.28×`. |
| **`lm-evaluation-harness` Saturation** (`13,988` YAML tasks) | **`4,685` saturated (`33.49%`) vs. `74` frontier-resistant** | **`98.45%`** saturated-to-resistant ratio (`3,974` MMLU-family + `553` PIQA configs vs. `0` native `SWE-bench` / `LiveCodeBench`). |
| **Live Eval Grader Scars** (`6` eval harnesses) | **`91` verified scars** | Raw `eval(lhs)` on model output in `lm-evaluation-harness/lm_eval/tasks/longproc/metrics.py:178`; in-process `reliability_guard` `exec()` in `evalplus` & `cruxeval`; case-sensitive regex silently scoring `"no"` in `openai/simple-evals/browsecomp_eval.py:92`. |
| **Dataset Pipeline PII & Decontam Gaps** (`5` data repos) | **`0 / 5` cover all 6 core benchmarks; `5 / 5` miss secrets** | Non-raw `re.compile("(?i)\b...")` ASCII-backspace bug in `allenai/dolma/python/dolma/taggers/pii.py:62`; `datatrove` scrubs email+IP only & ships `3` synthetic-data scripts without provenance tracking. |
| **Architectural Cycles & Untested Hubs** (`6` repos) | **`15` cycles (`67` nodes), `57` untested hubs** | `inspect_ai`: `11` cycles (`54` nodes) + untested `scorer/_scorer.py` (deg `18`); `dolma`: Python + Rust cycles + `15` untested hubs; `OLMo`: `4`-node core cycle (`__init__ ↔ checkpoint ↔ model ↔ optim`). `datatrove` & `SWE-bench`: `0` cycles. |
| **Orthogonal Benchmark Voids** (`3,884` docs) | **`0 / 1,970` eval docs** | Complete eval blind spots on: stateful rollback/idempotency, accuracy-per-token Pareto, cross-file implicit-contract refactoring, multi-session drift/belief revision, and indirect prompt-injection confinement. |

---

## Prompt Linting, Trajectory Watchdog & Counterfactual Replay

Beyond static code compression and repo X-Ray, Prism includes a zero-dependency **live agent-control stack** (`prism.prompt_lint`, `prism.watchdog`, `prism.replay`) evaluated across **`82,745` public rows** (`SWE-bench Verified`, `SWE-smith`, `WildChat-1M`, `LMArena-140k` — see [`docs/open-prompt-and-trajectory-benchmarks.md`](https://github.com/seagrady22/prism/blob/main/docs/open-prompt-and-trajectory-benchmarks.md)) and **`32` live hermetic multi-model replay runs**:

```bash
# 1. Pre-flight prompt lint (4-part contract + Kolmogorov floor + prose-vocoder diff audit)
python3 -m prism.prompt_lint --file task.md --strict
python3 -m prism.prompt_lint --file task.md --diff landed.diff

# 2. Trajectory Watchdog (rabbit-hole circuit breaker + 6-line State-Packet Reset)
python3 -m prism.watchdog trajectory.json --max-turns 30 --max-stuck 2

# 3. Hermetic counterfactual prompt-token & budget replay (claude or agy backends)
python3 -m prism.replay --spec replay_spec.json --out-json results.json
```

On Windows, write `py` for `python3`.

<details>
<summary><b>Three safeguards and their measured effects</b></summary>

| Safeguard | Problem Caught in Live Replays | What Prism Enforces | Measured Effect |
|---|---|---|---|
| **1. Proportional Multi-File Nyquist Budgeting** (`prism.replay`) | Linear truncation (`rendered[:max_chars]`) below `1k` tokens (`>40×`) amputated tail files on a `5`-file (`42.4k`-tok) task, spiking fresh uncached input **`+56%`** above raw and bloating patch churn (`303` vs `257` LOC). | Water-filling per-file budget allocation guarantees every target file stays represented even under tight budgets; optimal Nyquist band sits at **`1,400–5,000` tok (`8×–30×`)**. | **`-52.7%` cache reads / `-50.2%` peak context** on a `34.3k`-tok monolith (`14.2×` map) and **`-21.1%` total input** on a `42.4k`-tok 5-file cluster at `100%` test parity. |
| **2. Watchdog Checkpoint Gate & State-Packet Reset** (`prism.watchdog`, `prism.replay`) | On `3,013` `SWE-smith` runs (`1.34B` tok), **`66.4%`** of compute burned on failures after resolve rate peaked at `11–20` turns; yet resetting an agent at Turn `10` *before its first edit* (`diff == 0`) discarded `81k` tokens of cold-read state and failed (`0` edits). | **`should_reset(has_diff=...)`** defers pure turn-cap resets during healthy zero-diff read phases (up to a `1.5×` hard ceiling), fires immediately once edits exist or stalls hit (`stuck >= 2` / `novelty < 22%`), strips placeholder tool steps from Line 2, and injects a balanced Prism skeleton into Stage 2. | **`-19.9%` cache reads**, **`-15.7%` total input**, and **`-12.1%` peak context** on live Stage-2 reset recovery (`178/178` tests passing). |
| **3. Signal-Dense Prompt Contract & Kolmogorov Floor** (`prism.prompt_lint`) | Omitting a single accounting boundary invariant caused **3 independent frontier models** to fail the exact same regression test (`177/178`); over-compressing a `5`-file spec into telegraphic `181`-tok shorthand triggered **`+472k` extra cache reads (`3,470×` penalty)** and `5` failures (`173/178`). | Scores all 4 slots (**Anchor**, **Passband**, **Boundary Invariants**, **De-Esser**), awards full boundary credit to **explicit positive *or* negative phrasing** (ablation proved boundary semantics, not the word `"Never"`, drives `178/178` compliance), and warns when `>=4`-file prompts dip below the `~190`-tok Kolmogorov floor. | **`178/178`** cross-family pass parity (fewest turns & lowest cache reads with explicit positive bounds) and **`100%` 70-day longitudinal test parity** when public interface Anchors are named. |

</details>

---

## Sealed Execution & Runtime Verification: Sealed-Programmable Linux (`SPL`)

Use [`prism spl refactor`](https://github.com/seagrady22/prism/blob/main/docs/spl-refactor.md)
to commit a temporary test set before editing and check each candidate in SPL.
When both the frozen and retained checks pass, Prism creates a local branch
containing only the product change and removes the temporary refs.

Prism compresses and scans code **before** an LLM sees it; our companion project **[Sealed-Programmable Linux (`SPL`)](https://github.com/seagrady22/sealed-programmable-linux)** runs untrusted repos, tests, and multi-agent patches **after** — inside airgapped dual-kernel ARM64 microVMs with **zero API keys inside guest RAM**.

- **Origin ("the real test of Prism"):** Built by compressing **54 pinned artifacts spanning 43 Linux flavors** (`1.92M -> 111.9k` lossless tokens, `17.18×`) over `prism-mcp`, falsifying 11 naive Kconfig gaps, and building one split-privilege flavor for `512 MiB–4 GiB` AI-agent microVMs.
- **Two-Kernel Architecture:** **Kernel A (`spl-linux`, Linux `6.12.122` LTS)** enforces `MODULES=n`, a `security/policy_seal` LSM, `BPF-LSM` credential Stopband, allowlisted `sched_ext`, Landlock ABI v3, `-nic none`, and one-way `seal=1`; **Kernel B (`spl-witness`, `112.6 KiB` `#![no_std]` safe Rust)** sits outside Linux to verify policy chains and physical DRAM snapshots (**Live Prism `SPL-LIVE-V2`**: `9` pinned kernel `.text` pages / `36 KiB` across `BP1`, jittered `BP_MID_ASYNC`, and `BP2`). Runs cross-platform on Linux (`x86_64` TCG / `aarch64` KVM experimental), macOS Apple Silicon (HVF), and WSL2.
- **Triad + 6-Set Parallel Proof & Audited `/opt/prism-pkg` Overlay:** Runs `6` concurrent airgapped ARM64 HVF VMs in **`1.0–3.8 s` wall**, mounts Prism's crystallized **72-file Core+Lenses overlay** (`3.2 MiB`, `0` `lang_tier*` bloat) read-only at `/opt/prism-pkg` under EL1 Landlock (spending **`0 / 256`** of a job's untrusted input-file budget on Prism), enforces **`7/7` kill-switch probes** (`43–62 ms` det+kill, `0.006–0.011 ms` secret-proxy revoke), and logs every run to a SHA-256 hash-chained forensic ledger (**`1,282+`** verified entries across **`312` OSS repos**, **`255/255`** consecutive shard passes). Paired with Prism's default **`--runner triad`** (Gemini + Claude + GPT-6.3 Astra), this pipeline has verified **`36` real upstream OSS fixes** (including `flet-dev/flet#7204`, `hls4ml#1682`, `geemap#2960`, `mealie#9507`, `ipython`, `trio`, `pipenv`, `panel`, `skypilot`, `bentoml`, `sqlfluff`, `keras`, `pdm`) — and fixed Prism & SPL defects themselves *with* SPL.

Full architecture, honest baseline trade-offs (`Image.fcbase` vs. `Image.spl`), `/opt/prism-pkg` overlay setup, and commands: **[`docs/SPL_INTEGRATION.md`](https://github.com/seagrady22/prism/blob/main/docs/SPL_INTEGRATION.md)**. Coming from one of our upstream OSS PRs? Read our 5-gate verification bar and 10-second local scanner guide in **[`docs/OSS_CONTRIBUTION_WORKFLOW.md`](https://github.com/seagrady22/prism/blob/main/docs/OSS_CONTRIBUTION_WORKFLOW.md)**.

---

## How Prism Works (Plain English)

```mermaid
flowchart LR
    A["Your Repo<br/>(code · config · docs)"] --> B["1. Low-Hz Skeletonizer<br/>(Pure Python Stdlib · CPU only)"]
    B --> C["2. 12-Band Spectral Mixer<br/>Platonic 4-Shell · 1D FFT ·<br/>Eidophone Graph Laplacian"]
    C --> D["3. Append-Only Spectral Session<br/>Low-Hz Map Stable ·<br/>1-Hop Callers Protected"]
    D --> E["Coding Agent / Model"]
    E -- "Requests exact event_ids" --> F["4. High-Hz Sparse Hydrator<br/>(100% Byte-Exact Source Lines)"]
    F --> E
```

1. **Low-Hz skeletons + sparse High-Hz hydration (`prism.skeleton`, `prism.bands`):** Prism separates code into 12 engineering bands (6 antipodal Major/Minor pairs) so interface seams (`TYPES`, `CONTRACT`, `UNIT`) stay sharp while repetitive scaffolding compresses hard. Exact implementation lines are pulled only as sparse impulses on demand.
2. **Three-dimensional frequency analysis (`prism.platonic_hz`, `prism.eidophone`, `prism.lambdaphone`):** Pure-stdlib 1D Radix-2 FFT on line complexity density, 2D Graph Laplacian Eidophone sweeps (`L_sym u_k = lambda_k u_k`) for natural subsystems and nodal bridges, and a 3D Regular Icosahedron 4-shell Platonic Harmonic Transform (`DC`, `Dipole`, `Quadrupole`, `Octupole/Nyquist`) over Prism's 12 chromatic bands.
3. **Architecture-agnostic transport (with optional Transformer cache adapter):** Because the Low-Hz skeleton stays byte-stable and High-Hz hydrated spans append strictly to the tail (`FrozenPrefixSession`, `prefix_intact=True`), Prism reduces raw bandwidth on *any* model — and as a bonus on today's Transformer APIs, avoids busting provider prefix caches.

### Python API and Benchmark

Run this from a clone of the repo to reproduce the savings table. Exact counts will move as those files change.

```python
from pathlib import Path
from prism import FrozenPrefixSession, extract_file_skeleton

names = ["cli", "mcp_server", "bands", "llm_anatomy", "autocomplete", "eidophone", "log_filter", "watchdog"]
sources = {f"prism/{n}.py": Path(f"prism/{n}.py").read_text(encoding="utf-8") for n in names}
events = [ev for path, src in sources.items() for ev in extract_file_skeleton(src, path)]

session = FrozenPrefixSession(events, sources)
t1 = session.turn_one()
t2 = session.append_delta(hydrate_ids=(
    "prism/cli.py::run_repo_xray", "prism/cli.py::render_mcp_config",
    "prism/cli.py::format_xray_report", "prism/cli.py::main",
    "prism/bands.py::multiband_compress_bands",
))
raw = sum(map(len, sources.values())) // 4
print(raw, t1.total_prompt_tokens, t2.total_prompt_tokens)
assert t2.prefix_intact
```

Older whole-repo and cache-cost measurements are in [Why C++ & Benchmarks](https://github.com/seagrady22/prism/blob/main/docs/cpp-and-benchmarks.md) and [Why Prism](https://github.com/seagrady22/prism/blob/main/docs/why-prism.md).

---

## Repository Layout: Clean Product Core vs. Research Lab

| Directory | Runtime Dependencies | What Lives Here |
|---|---|---|
| [`prism/`](https://github.com/seagrady22/prism/blob/main/prism/) | **None (Python 3.10+ stdlib only)** | Crystallized **Crystal Center + Hydrated Peripherals** production core (`v0.20.0`, `0` import cycles): 6-file spine (`skeleton.py`, `skeleton_types.py`, `bands.py`, `_numeric.py`, `_safe_io.py`, `_lang_common.py`), modular analyzers (`defects.py` + `_defects_*`, `tag_team.py` + `_tag_team_*`, `mcp_server.py`, `security_gate.py`, `cli.py`, `hub.py`, `prompt_lint.py`, `watchdog.py`, `replay.py`, `timelapse.py`, `llm_anatomy.py`, `log_filter.py`, `binary_xray.py`, `blind_prime.py`, `build_planner.py`, `py_to_cpp_tagger.py`, `helix.py`, `helix_spl.py`, `helix_self_heal.py`, `spl_agent.py`, `spl_refactor.py`), 12 scientific lenses (`primes.py`, `furnace.py`, `fluor.py`, `resonance.py`, `psycho.py`, `stoich.py`, `kinetics.py`, `isomers.py`, `thermo.py`, `harmonics.py`, `func_chem.py`, `radiation.py`, `platonic_hz.py`, `eidophone.py`, `lambdaphone.py`, `dsp_fx.py`), and lazy O(1) polyglot peripherals (`lang_builtin.py`, `lang_registry.py`, `skeleton.pyi`, `lang_tier*.py`). Enforced by [`tests/test_zero_deps.py`](https://github.com/seagrady22/prism/blob/main/tests/test_zero_deps.py). |
| [`scripts/`](https://github.com/seagrady22/prism/blob/main/scripts/) | Optional (`pypdf` for PDF ingest) | Open-access corpus crawlers & reproducible benchmark runners (`llm_corpus_ingest.py`, `run_llm_anatomy_audit.py`, `oss_corpus_crawler.py`). |
| [`docs/`](https://github.com/seagrady22/prism/blob/main/docs/) | — | [**OSS Contribution Workflow & Crystal Architecture (`OSS_CONTRIBUTION_WORKFLOW.md`)**](https://github.com/seagrady22/prism/blob/main/docs/OSS_CONTRIBUTION_WORKFLOW.md) · [**Technical Whitepaper (`WHITEPAPER.md`)**](https://github.com/seagrady22/prism/blob/main/docs/WHITEPAPER.md) · [**Full Docs Hub (`docs/README.md`)**](https://github.com/seagrady22/prism/blob/main/docs/README.md): [**SPL Dual-Kernel Integration (`SPL_INTEGRATION.md`)**](https://github.com/seagrady22/prism/blob/main/docs/SPL_INTEGRATION.md), [Operator Runbook](https://github.com/seagrady22/prism/blob/main/docs/running-and-working-with-prism.md), [Math & Binning](https://github.com/seagrady22/prism/blob/main/docs/binning-and-mathematics.md), [Why C++ & Benchmarks](https://github.com/seagrady22/prism/blob/main/docs/cpp-and-benchmarks.md), [Hypotheses Ledger (`H-01`..`H-15`)](https://github.com/seagrady22/prism/blob/main/docs/hypotheses-ledger.md), [`DEFENSIVE_PRIMITIVES.md`](https://github.com/seagrady22/prism/blob/main/docs/DEFENSIVE_PRIMITIVES.md), [`LLM_TRIAD_AUDIT.md`](https://github.com/seagrady22/prism/blob/main/docs/LLM_TRIAD_AUDIT.md), [`open-prompt-and-trajectory-benchmarks.md`](https://github.com/seagrady22/prism/blob/main/docs/open-prompt-and-trajectory-benchmarks.md), [`how-prism-works.md`](https://github.com/seagrady22/prism/blob/main/docs/how-prism-works.md), [`ROADMAP.md`](https://github.com/seagrady22/prism/blob/main/docs/ROADMAP.md). |
| [`lab/`](https://github.com/seagrady22/prism/blob/main/lab/) | Optional (`pip install -e ".[lab]"`) | Experimental NumPy / WordNet research sandbox: FFT spectroscopy, soft-saturation envelopes, rework-risk knob simulator, ASCII fluid visualizer, C++ 3-Space & 6-Domain studies, `libticket`, `libagreement` ([`lab/README.md`](https://github.com/seagrady22/prism/blob/main/lab/README.md)). |
| [`notes/`](https://github.com/seagrady22/prism/blob/main/notes/) | — | Chronological engineering notes, honest negative results, and falsification experiments ([`notes/README.md`](https://github.com/seagrady22/prism/blob/main/notes/README.md)). |

---

## Extending Prism & Contributing

Prism is MIT-licensed and designed to be extended cleanly without external dependencies:

- **Add a language extractor:** Reuse shared span/mask helpers from [`prism/_lang_common.py`](https://github.com/seagrady22/prism/blob/main/prism/_lang_common.py), implement a disjoint `(start_line, end_line)` extractor returning `tuple[SkeletonEvent, ...]` with `100%` lossless hydration (see [`prism/lang_whitepaper.py`](https://github.com/seagrady22/prism/blob/main/prism/lang_whitepaper.py)), register it in [`prism/lang_registry.py`](https://github.com/seagrady22/prism/blob/main/prism/lang_registry.py), and keep [`prism/skeleton.pyi`](https://github.com/seagrady22/prism/blob/main/prism/skeleton.pyi) synced.
- **Add a deterministic Stage-1 scar scanner:** Add AST/precision-guarded checks under [`prism/defects.py`](https://github.com/seagrady22/prism/blob/main/prism/defects.py) (`prism/_defects_*.py`) or [`prism/llm_anatomy.py`](https://github.com/seagrady22/prism/blob/main/prism/llm_anatomy.py) with regression tests for both true positives and false-positive boundaries.
- **Add an eval/dataset benchmark plugin:** Hook `prism xray --llm --json` into GitHub Actions, `inspect_ai`, `lm-evaluation-harness`, `datatrove`, or `dolma` pipelines.
- **Came from an upstream OSS PR?** See our verification bar and local reproduction commands in **[`docs/OSS_CONTRIBUTION_WORKFLOW.md`](https://github.com/seagrady22/prism/blob/main/docs/OSS_CONTRIBUTION_WORKFLOW.md)**.

```bash
# Run full test suite (including the zero-dependency guard)
git clone https://github.com/seagrady22/prism.git && cd prism
pip install -e ".[dev]"
pytest -q
```

Logo sources and usage are in the [brand kit](https://github.com/seagrady22/prism/blob/main/assets/logo/DESIGN_BRIEF.md).

All changes arrive via Pull Request from a fork with maintainer review (`@seagrady22`, [ORCID `0009-0002-3117-3978`](https://orcid.org/0009-0002-3117-3978)) and passing CI. See [**CONTRIBUTING.md**](https://github.com/seagrady22/prism/blob/main/CONTRIBUTING.md), [**CITATION.cff**](https://github.com/seagrady22/prism/blob/main/CITATION.cff), and [**LICENSE**](https://github.com/seagrady22/prism/blob/main/LICENSE).
