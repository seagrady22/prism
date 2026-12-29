# Prism: Spectral Signal Processing, Physical Chemistry, and Density-Paged Periodic Prime Compression for Pre-LLM Code Intelligence

**Version:** `v0.25.0` · **Date:** December 26, 2026 · **Author:** Sean Grady ([ORCID `0009-0002-3117-3978`](https://orcid.org/0009-0002-3117-3978)) · **Repository:** [`seagrady22/prism`](https://github.com/seagrady22/prism) · **License:** MIT

> **Navigation:** [Repository README](../README.md) · [Docs Hub](README.md) · [Claims & Challenges](CLAIMS_AND_CHALLENGES.md) · [Math & Binning](binning-and-mathematics.md) · [Why C++20 & Benchmarks](cpp-and-benchmarks.md) · [SPL Dual-Kernel Integration](SPL_INTEGRATION.md) · [LLM Triad Audit](LLM_TRIAD_AUDIT.md) · [Glossary](glossary.md)

---

## Abstract

Large-context coding agents face a structural bandwidth bottleneck: shipping raw multi-file repositories into prompt windows wastes 75–95% of input tokens on low-information scaffolding, breaks provider prefix caches when files are re-ordered, and primes models with misleading human identifier names. **Prism** addresses this problem *before* tokens reach any LLM, running locally on CPU with **zero third-party runtime dependencies** (`dependencies = []` in `pyproject.toml`, 100% Python 3.10+ stdlib fallback, `0` dependency cycles across `363` `prism/**/*.py` modules) and exposing a `< 1,000`-token 7-tool stdio MCP server (`3,898 B` = `974.5` tokens compact JSON on wire).

This whitepaper unifies the **six architectural pillars** developed and empirically tested across `v0.1.0`–`v0.25.0`:

1. **Spectral Pre-LLM Compression & Byte-Locked Sessions (`v0.1.0–v0.5.0`):** 12-band Major/Minor software-engineering multiband compression, sidechain ducking, 1D/2D/3D frequency transforms (`platonic_hz`, `eidophone`, `lambdaphone`), address-only blind alpha-normalization (`blind_prime`), and byte-frozen KV-cache prefixes (`FrozenPrefixSession`) delivering **4–8×** skeleton compression with **100% exact line-span source hydration** (and byte-exact CRLF preservation in `prism_hydrate` / `pack="lossless"`).
2. **Physical-Chemical & Signal-Processing Code Spectroscopy (`v0.6.0–v0.16.0`, Tier-C Experimental Lenses):** Eleven zero-dependency deterministic lenses applying exact mathematics — Betti/Cheeger topology, Gibbs/Landauer thermodynamics, 1-WL structural isomers, Tarjan-SCC absorbing Markov kinetics, exact rational ($\mathbb{Q}$) Motzkin–Burger stoichiometry, Zwicker Bark psychoacoustic masking, cyclic-Jacobi/Kuramoto coupled resonance, 6-color FRET/NNLS protein fluorescence cytometry (`fluor`), and an 8-opcode Gor'kov acoustic-focused thermodynamic contention VM (`furnace`).
3. **Density-Paged Suspect Prime Addressing & IUPAC Periodic Atomic Table Compression (`v0.17.0`, `prism.primes`, Tier-C Experimental):** Every standalone indivisible concept (*Suspect Prime*) is ordered by operational density $\rho$ and assigned a globally coprime 2-byte prime $P = (D \ll 8) \mid L$ mapped bijectively onto the IUPAC Periodic Table ($\pi(256) = 54 = Z(\text{Xe})$). Composites carry zero string labels, compressing into prime products $M = \prod P_i^{a_i}$ and IUPAC formulas (`9.17×` compact graph / `149.86×` source compression across 305 files of `prism/`, 100% lossless round-trip).
4. **Exact-Rational `.ac` Symbolic Discovery, Capped Height-2 Glue & SPL Helix (`v0.18.0–v0.21.0`):** Exact `Fraction` conservation discovery (`prism/ac/`), 6-language pole-guarded codegen (Python, Julia, JS, C11, Fortran 2008, safe Rust), capped Height-2 `RESOLVED`/`ASK`/`ESCALATE` Glue planning (`prism/glue/`), 17 advisory Python AST boundary checks, and `90°`-offset Single/Double Helix auditing over airgapped **Sealed-Programmable Linux (`SPL`)** dual-kernel microVMs.
5. **Libc-Only C++20 & Zero-Import Standalone `.wasm` Acceleration (`v0.22.0`, `native/`):** Compiles Prism's hot paths (Python 3.10–3.15 AST lexer/parser, single-pass defect/scar scanners, Python & polyglot skeletonizers, graph import scanners, Tarjan SCC, Householder+QL `eigh`) from one libc-only C++20 source (`-fno-exceptions -fno-rtti -ffp-contract=off`) into Tier B prebuilt PyPI wheels (`macosx_11_0_arm64`, `manylinux_2_28_{x86_64,aarch64}`) plus a `1.43 MiB` 0-import `.wasm`, achieving **`4.98×–11.09×`** unprofiled speedups over optimized Python (`~130×` over baseline) with **100% parity** against `PRISM_DISABLE_NATIVE=1`.
6. **Empirical Multi-Model Agent Ergonomics & Prism Voir Dire (`v0.23.0–v0.25.0`):** Five waves of live multi-model testing across four frontier models drove zero-swallow packets, cross-file `file::sym@Lstart` AST call edges, `expand_symbol=True` + `line_numbers=True`, and AST `# guards: L...` fallback digests — lifting core line accuracy **`42.3% → 100.0%`** and internal `cli.py` accuracy **`5.8×`**. Applying Prism's own 11-pole non-`ENT` semantic spectrum and Gram-determinant orthogonality to behavioral micro-probes (`prism/jury.py`) **falsified** dropping forced Helix spin (`11/21` collapsed) while proving that **high-effort cross-family with-the-grain spin** achieves **`21/21` (`100.0%`)** verified defect recall (**`0.933` F1**, **`0.473` Jaccard**), beating a homogeneous 4-seat frontier baseline by **`+19.0pp` recall / `+0.123` F1**.

---

## 1. System Architecture & Engineering Invariants

Prism enforces a strict three-plane separation between pure-stdlib/native-accelerated analysis, optional numerical experimentation (`lab/`), and airgapped execution (`SPL`), plus an explicit **Tier A (Verified Core) vs. Tier B (Shallow Regex Extractors) vs. Tier C (Experimental Lenses)** contract documented in [`docs/CLAIMS_AND_CHALLENGES.md`](CLAIMS_AND_CHALLENGES.md):

```mermaid
flowchart LR
    SRC["Source Repo / .ac Specs / Binaries"] --> IO["Atomic FD-Pinned Walker<br/>prism/_safe_io.py"]
    IO --> ENG["Dual-Mode Engine (100% Parity)<br/>Libc-Only C++20 + 0-Import .wasm<br/>Pure Python 3.10+ Stdlib Fallback"]
    ENG --> CORE["Tier A Verified Core<br/>skeleton (# guards) · hydrate · session<br/>packet (file::sym@L) · AST defects · ac"]
    ENG --> SCI["Tier C Experimental Lenses<br/>topo · thermo · isomers · kinetics · stoich<br/>psycho · field · fluor · furnace · primes"]
    CORE --> MCP["Read-Only MCP Server (<1k tok)<br/>prism/mcp_server.py (7 tools)"]
    CORE --> JURY["Prism Voir Dire (Experimental)<br/>prism/jury.py (11-pole + max det G_S)<br/>With-the-Grain Spin Seat Matching"]
    MCP --> AGENT["Cross-Family Agents / Helix<br/>(Claude · Gemini · Codex)"]
    JURY --> AGENT
    AGENT --> SPL["Sealed-Programmable Linux (SPL)<br/>Airgapped Dual-Kernel MicroVMs"]
```

### Hard Release Invariants (CI-Enforced on Linux, macOS ARM64 & Windows, Python 3.10–3.15)

| Invariant | Gate | Enforcement |
|---|---|---|
| **Zero runtime dependencies** | `dependencies = []` in `pyproject.toml`; pure Python stdlib fallback in `prism/` | `tests/test_zero_deps.py` + isolated Tier B PyPI wheel audit |
| **Native == Pure-Python parity** | Byte/SHA-256 parity between C++20 `libprism_native` and `PRISM_DISABLE_NATIVE=1` | Dual-mode CI matrix (`14/14` jobs) + Py3.10/Py3.15 differential fuzzing |
| **Zero dependency cycles** | Strictly acyclic import graph across all `363` `prism/**/*.py` modules (`119` core/lens + `244` lazy `lang_tier*`) | `tests/` + `lab/tests/test_evolution_matrix.py` |
| **Sub-1k-token MCP schema** | Compact wire JSON `tools/list` strictly `< 1,000` tokens (`3,898 B` = `974.5` tok) | `tests/test_mcp_server.py` CI gate |
| **Atomic, FIFO-safe I/O** | `O_RDONLY \| O_NONBLOCK \| O_NOFOLLOW \| O_CLOEXEC` + `fstat(fd)` + `16 MiB` cap + `(st_dev, st_ino)` dedup | `prism/_safe_io.py` + real POSIX `os.mkfifo` tests |
| **Honest empirical ledger** | Falsified hypotheses, uncalibrated heuristics, and open gaps logged with reproducers | [`docs/CLAIMS_AND_CHALLENGES.md`](CLAIMS_AND_CHALLENGES.md) |

---

## 2. Spectral Skeletons, 12-Band EQ & Byte-Locked KV Sessions (`v0.1.0–v0.5.0`)

Traditional truncation drops tokens uniformly by byte offset, severing interface contracts alongside verbose boilerplate. Prism decomposes source files across **12 chromatic Software-Engineering bands** organized as 6 Major (implementation/narrative) / Minor (seam/contract) pairs (`prism/bands.py`). Each band $b$ passes through a piecewise multiband transfer function $C_b(r_b)$ that protects `CONTRACT` (`1.15:1`), `TYPES` (`1.20:1`), and `UNIT` (`1.50:1`) while limiting `DEVOPS` and `PROCESS` at `12:1`.

- **Lossless sparse hydration:** `prism_skeleton` emits a low-Hz addressed map (`## path` + `::symbol`), and `prism_hydrate` pulls exact source lines strictly on demand (preserving CRLF bytes in `prism_hydrate` and `pack="lossless"`; `hydrate_spans` returns 100% line-exact LF-normalized spans — see `CHG-10`). `FrozenPrefixSession` locks Turn 1's byte prefix and appends hydrated spans at the tail (`prefix_intact == True`), avoiding provider KV-cache invalidation.
- **3D Spectral Focusing:** Pure-stdlib 1D Radix-2 FFT on line complexity (`prism/platonic_hz.py`), 2D Graph Laplacian Eidophone sweeps (`prism/eidophone.py`), and $N$-Lambdaphone BM25 + graph + sibling + git co-change ranking (`prism/lambdaphone.py`).
- **Blind / Address-Only Normalization (`prism/blind_prime.py`):** Strips human-chosen filenames, function names, parameters, and local variable names to canonical addresses (`@F0`, `L1-L24`, `f0`, `v0`) while preserving keywords, primitive types, operators, and OS/IO/crypto sinks. Comparing the operational facet vector implied by a symbol's *name* against its *blind body* yields the **Name-vs-Prime Phase Delta** $\Delta\phi \in [0^\circ, 90^\circ]$, flagging lying or drifted identifiers.

---

## 3. Physical-Chemical & Signal-Processing Spectroscopy (`v0.6.0–v0.16.0`, Tier-C Experimental)

> **Scope note:** Every module below is deterministic, pure-stdlib, and unit-tested, sharing atomic FD-pinned collection via `prism/_safe_io.py` and strict finite JSON (`allow_nan=False`). As documented in [`docs/CLAIMS_AND_CHALLENGES.md`](CLAIMS_AND_CHALLENGES.md) (`CLM-08`, `CHG-06`), these 12 metaphor-framed lenses are **Tier-C experimental diagnostics**, not calibrated replacements for plain graph/AST algorithms unless proven on a head-to-head benchmark.

| Release | Module & CLI | Exact Mathematical Foundation | Diagnostic Output |
|---|---|---|---|
| `v0.6–0.8` | `binary_xray.py`, `func_chem.py`, `radiation.py` (`prism chem`) | Register-masked binary entropy, 2D Compute × Invariant Gödel formulas, Platonic transport cages, boundary decay half-life | 3D silicon geometry, English tax, boundary radiation |
| `v0.9` | `harmonics.py` (`prism topo`) | Exact Betti numbers ($\beta_0, \beta_1$), Tarjan bridges/cut-sets, Cheeger conductance, waveguide group delay | Cycles, structural cuts, dispatch latency |
| `v0.9` | `thermo.py` (`prism thermo`) | Shannon entropy, Jensen–Shannon divergence, rate-distortion planning, Gibbs free energy $\Delta G = \Delta H - T\Delta S$, Landauer erasure | Split/merge phase flips, information erasure cost |
| `v0.10` | `isomers.py` (`prism isomers`) | 1-WL Weisfeiler–Lehman graph isomorphism coloring & non-commutative chiral commutators | Gauge clones & order-flipped security isomers |
| `v0.11` | `kinetics.py` (`prism kinetics`) | Exact Tarjan-SCC absorbing Markov containment, shifted Collatz–Wielandt Perron–Frobenius BIBO stability, big-int Brandes catalysis, $W_1$ Wasserstein | Blast radius, resonant ringing, Michaelis–Menten bottlenecks |
| `v0.12` | `stoich.py` (`prism stoich`) | Exact `Fraction` RREF/nullspace, Motzkin–Burger double-description semipositive P/T conservation cones, $O(n)$ Bjorklund Euclidean rhythms | Resource acquire/release leaks & conserved invariants |
| `v0.13` | `psycho.py` (`prism psycho`) | Zwicker Bark scale, Schroeder–Atal–Hall spreading & MPEG-1 SMR masking, Fisher–Rao geodesic $4\arcsin(\frac{1}{2}\|\sqrt{p}-\sqrt{q}\|_2)$, exact `divmod` integer water-filling | Masked code hotspots, monolith crest factor/LRA, exact token budgets |
| `v0.14` | `resonance.py` (`prism field`) | Exact cyclic Jacobi symmetric eigensolver & Kuramoto phase-sync order parameter $R$ | 6-axis constructive-interference compound hotspots |
| `v0.15` | `fluor.py` (`prism fluor`) | 6-color protein fluorophores (`BFP`–`RFP`), directional preceding-guard FRET ruler $E = (1 + (r/R_0)^6)^{-1}$, column-scaled Householder-QR Lawson–Hanson NNLS unmixing | Intrinsic protein fold classification (`TOXIN_UNCAGED`, `CHAPERONE_GUARD`, etc.) & empirical formula |
| `v0.16` | `furnace.py` (`prism furnace`) | 8-opcode fuel-bounded VM: Gor'kov acoustic focusing ($\Phi$), Bjorklund `CLASH`, Wien thermal fluorescence, Feynman–Smoluchowski `RATCHET`, Pfann `SWEEP`, Gibbs `QUENCH` | Deliberate L1 contention sorting & acoustic node/antinode stream separation |

---

## 4. Density-Paged Suspect Primes & Periodic Atomic Table Compression (`v0.17.0`, Tier-C Experimental)

**Module:** [`prism/primes.py`](../prism/primes.py) · **CLI:** `prism primes` (aliases: `periodic`, `atoms`, `suspect`) · **Tests:** [`tests/test_primes.py`](../tests/test_primes.py)

### 4.1 Gauge Symmetry, Density, and the 8-Bit Xenon Alignment

Under the Fundamental Theorem of Arithmetic, $(\mathbb{Z}_{>0}, \times)$ is the free commutative monoid on the primes. Ordering indivisible concepts (*Suspect Primes*) monotonically by measured operational density $\rho$ turns bit-length into exact additive mass ($\operatorname{Mass}(M) = \log_2 M = \sum_i a_i \log_2 P_i$), gives ubiquitous leaf primitives the smallest primes (`2, 3, 5, 7, ...`), and splits a 16-bit global prime into $P = (D \ll 8) \mid L$ where $\pi(256) = 54 = Z(\text{Xe})$ closes Periods 1–5 of the IUPAC Periodic Table cleanly inside `D = 0`:

| Density Field `D` | Numeric Range | Prime Count | Prime Bounds | IUPAC Elements ($Z = \pi(P)$) | Physical / Structural Role |
|---:|---|---:|---|---|---|
| **`D = 0`** | `0..255` | **54** | `2 .. 251` | **`H` (1) .. `Xe` (54)** — *exact Period 5 Noble Gas!* | Light atomic primitives (1-byte address `L`, `D` omitted) |
| **`D = 1`** | `256..511` | **43** | `257 .. 509` | **`Cs` (55) .. `Bk` (97)** | Medium-density atoms & condensed Field-0 clusters (`1:L`) |
| **`D = 2`** | `512..767` | **38** | `521 .. 761` | **`Cf` (98) .. `Og` (118)** (`P=647`) + `Uue`.. | Heavy irreducible kernels & transuranic fission candidates (`2:L`) |
| **`D = 3`** | `768..1023` | **37** | `769 .. 1021` | Systematic IUPAC superheavies (`Z = 136..172`) | Dense subsystems / higher-order condensations (`3:L`) |
| **`D = 0..255`** | `0..65,535` | **6,542** | `2 .. 65,521` | Full 2-byte Periodic Table (`Z = 1..6,542`) | Globally coprime across all 256 density fields |

In `--mode jump` (default), density fields follow overflow-safe log-octave shells anchored to $\rho_{\text{base}}$:

$$D(u) = \left\lfloor \frac{\ln \rho(u) - \ln \rho_{\text{base}}}{\ln 4} + 10^{-12} \right\rfloor$$

### 4.2 Unlabeled Composites, Bijective Formulas & Scale-Jumping Renormalization

Only standalone Suspect Primes appear in the legend; composites carry zero string labels and compress into $M = \prod_i P_i^{a_i}$ plus canonical ascending-$Z$ IUPAC formulas (`3084 ↔ H2HeCs`) paired with source-ordered `chiral_order` tuples to preserve non-commutative isomer order. Bidirectional zoom supports:

- **Jump UP (`condense_molecule` / `auto_condense`):** Factors reused hubs by exact multiset subtraction, preserving the invariance theorem $\operatorname{expand\_to\_floor}(\text{auto\_condense}=\text{True}, c) \equiv \operatorname{expand\_to\_floor}(\text{auto\_condense}=\text{False}, c)$.
- **Jump DOWN (`fission_prime`):** Retires a split prime $p \to \prod q_j^{e_j}$ and rewrites $M' = (M / p^k)(\prod q_j^{e_j})^k$ with cycle, resurrection, and collision guards.
- **Number-theoretic hardening:** Full Baillie–PSW primality testing + $O(1)$ square-root split + bounded Brent–Pollard rho factorization (`MAX_MOLECULE_BITS = 8192`).

---

## 5. Exact-Rational `.ac`, Capped Height-2 Glue & SPL Helix (`v0.18.0–v0.21.0`)

Between `v0.18.0` and `v0.21.0`, Prism extended from static code compression into **executable specification checking and sealed multi-agent verification**:

- **Exact-Rational Acceptance Criteria (`prism/ac/`, [`docs/acceptance-criteria.md`](acceptance-criteria.md)):** Parses multi-domain `.ac` files (`parse_domains`), compiles 9 symbolic engines in exact `fractions.Fraction` arithmetic (failing closed on `float`/`NaN`/`Infinity` and duplicate JSON keys), proves 6 minimal-basis conservation classes (including constant moduli behind multi-period span gates and square/cross-ratio product invariants), separates `verified` vs. `predicted` vs. `unknown` evidence, and synthesizes standalone pole-guarded modules with conservation self-tests in **6 languages** (`Python`, `Julia`, `JavaScript`, `ISO C11`, `ISO Fortran 2008`, and `#![forbid(unsafe_code)]` `Rust 2021`).
- **Capped Height-2 Glue Planner (`prism/glue/`, [`docs/glue.md`](glue.md), experimental):** Wraps 9 local planning engines (`plan`, `refine`, `memory`, `adapt`, `bridge`, `align`, `corroborate`, `recursive`, `delegate`) behind a terminating `RESOLVED`/`ASK`/`ESCALATE` envelope (`prism glue step`) with an explicit Assumption Ledger, a static AC → Requirements Trap Registry (`prism glue traps`), an adversarial predicate boundary prober (`probe_boundaries`), and automated `RED_CALL_ADMIN` guard + `pytest` scaffolding (`prism glue scaffold`).
- **17 Python AST Boundary Checks (`prism/defects.py::scan_boundary_defects`):** Deterministic advisory leads covering `NaN` comparisons, inverted clamps, shadowed `except` handlers, PEP 765 `return`/`break` in `finally`, unraised exceptions, and duplicate branches/keys.
- **SPL Helix & Double-Helix (`prism/helix.py`, `prism/helix_spl.py`, `prism/spl_agent.py`):** Rotates code diffs against dynamic `.ac` specifications inside airgapped **Sealed-Programmable Linux (`SPL`)** dual-kernel ARM64 microVMs (`spl-linux` + `spl-witness` `#![no_std]` Rust, `7/7` kill-switch probes, zero API keys in guest RAM, audited RO `/opt/prism-pkg` overlay). In `v0.25.0`, `measure_model_shot_angle` canonicalizes `sorted(sub_sources)` before `ambisonic_bformat_encode`, eliminating list-order dipole sign flips (`Y → -Y`, e.g., `49.34°` vs. `310.66°`).

---

## 6. Libc-Only C++20 & Zero-Import Standalone `.wasm` Acceleration (`v0.22.0`)

**Source:** [`native/`](../native/) · **Loader:** [`prism/_native_loader.py`](../prism/_native_loader.py) · **Benchmarks:** [`docs/cpp-and-benchmarks.md`](cpp-and-benchmarks.md) · **Release Notes:** [`docs/release-0.22.0.md`](release-0.22.0.md)

After profiling `run_repo_xray`, we executed a gated **`A + B + C = P`** optimization sequence: first eliminating pure-Python algorithmic waste (Option A: single-pass AST walks and shared dependency graph construction), then compiling the remaining CPU-bound hot paths into a **libc-only C++20 core** while keeping `prism/` 100% pure-Python stdlib fallback (`dependencies = []`).

### 6.1 Architectural Design (`-fno-exceptions -fno-rtti -ffp-contract=off`)

- **Zero C++ standard library runtime linkage:** Avoids `libstdc++` / `libc++` ABI fragility completely. macOS wheels link strictly `/usr/lib/libSystem.B.dylib`; Linux wheels link strictly `libc` (`GLIBC <= 2.28`, `manylinux_2_28_{x86_64,aarch64}`).
- **One source → two targets:** The exact same C++20 headers compile to host shared libraries (`.dylib` / `.so`) and a self-contained **0-import standalone `.wasm`** (`1,502,656 B` = `1.43 MiB`).
- **Batch ABI boundary (never per-scalar FFI):** Flat SoA AST tape IR (`PrismAstTape`) + packed byte arenas cross the C ABI boundary once per batch across:
  1. Python 3.10–3.15 lexer, parser, and AST tape emitter (`py_lexer.hpp`, `py_parser.hpp`, `py_emit_tape.hpp`);
  2. Single-pass AST defect, tarfile, regex, and sys-exception scanners (`ast_defects.hpp`, `ast_tarfile.hpp`, `ast_regex.hpp`, `ast_sys_exc.hpp`);
  3. Python & polyglot skeletonizers (C/C++, Rust, TS/JS, Go, Zig, Markdown — `ast_skeleton.hpp`, `poly_skeleton.hpp`) with cross-Python Unicode tables;
  4. Polyglot graph import/type/symbol scanners (`graph_imports.hpp`), scar scanners (`scar_scanners.hpp`), Tarjan SCCs, and Householder+QL symmetric eigensolver (`eigh`).
- **Hardened memory & parity verification:** Verified under Release, ASan+UBSan, 8-thread TSan, **3,353 unique injected OOM sites** (`6,706` total checks across Release + ASan+UBSan, `0` leaks, clean `PRISM_ERR_NOMEM`), and `1,800`-case differential fuzzing on both Python 3.10 and Python 3.15 (`0` diffs vs. `PRISM_DISABLE_NATIVE=1`).

---

## 7. Empirical Multi-Model Ergonomics & Prism Voir Dire (`v0.23.0–v0.25.0`)

A recurring critique of pre-LLM compression tools (including our own earlier `README.md` caveat) is that **token reduction alone does not prove higher agent accuracy or task completion**. Across `v0.23.0`–`v0.25.0`, we ran **five controlled live waves** across four frontier models (**Claude Sonnet 5.5**, **Gemini Neon**, **Gemini Helium**, **Gemini Carbon**) plus **57 live Prism Voir Dire runs** across six model families to measure end-to-end accuracy, failure modes, and multi-agent recall directly.

### 7.1 Five-Wave Multi-Model Packet, Hydrate & `# guards: L...` Progression (`v0.23.0–v0.25.0`)

Each wave instrumented live agent streams with `prism/fingerprints.py`, collected structured post-task agent surveys (`excitement`, `clarity`, `helpfulness`, top friction), fixed the highest-leverage blind spot without exceeding the `< 1,000`-token MCP wire budget (`3,898 B` = `974.5` tok), and re-measured apples-to-apples:

| Metric | Wave 1 (`v0.22.0`) | Wave 2 | Wave 3 (`v0.23.0`) | Wave 4 (`v0.24.0`) | Wave 5 (`v0.25.0`) |
|---|---|---|---|---|---|
| **4k Packet Visible Events** | `256` addr-only | `49/71` (`22` swallowed) | `71/71` (`0` swallowed) | **`84/84`** (`0` swallowed, `3,943` tok) | **`84/84` + AST `# guards: L...`** (`3,962` tok) |
| **AST Call Edges / Bogus** | `0 / n/a` | `82 / 13 bogus` | `92 / 0 bogus` | **`118` (`36` cross-file `@Lstart`) / `0` bogus** | **`118` + branch-guard anchors** |
| **Core 13-Sym AST Line Accuracy** | `42.3%` | `85.4%` | `95.2%` | **`100.0%` (`31/31`)** | **`100.0%`** |
| **Expanded 39-Sym Def Accuracy** | n/a | `78.1%` | `88.1%` | **`98.6%` (`69/70`; `67/67` in-pkt)** | — |
| **Zero-Omission `cli.py` Internal Accuracy** | — | — | — | `3/29` (`10.3%`) | **`19/32` (`59.4%`, `5.8×`); `32/33` (`97.0%`, `0.03L` err) on `# guards:`** |
| **Claude Hydrate Internal Anchors** | `0/3` raw rot | — | `17/17` (`line_numbers`) | **`27/27` (`100%`, `expand_symbol`)** | **`12/12` (`100%`) `# guards:`, `-59.5%` cache** |
| **Survey Excitement (4 Models)** | `6–8/10` (Carbon timeout) | `6–9/10` | `6–9/10` | **`8–9/10` all 4 models (`5/5` clar/help)** | **Helium `8 → 9/10` (matches Carbon `9/10`)** |

**Key ergonomic discovery:** On raw multi-file reads, Claude Sonnet 5.5 failed `0/3` under context-rot (`989k–1.37M` cache tokens); with a 4k Prism packet it completed in `19.7 s` (`-76%` wall, `-92%` cache). Adding `extract_branch_guards` (`# guards: L...`, independently requested by 3 of 4 models in Wave 4) gave models exact line anchors for early returns, fallback paths, and `except` handlers without hydrating full bodies — jumping internal `cli.py` accuracy **`5.8×`** (`32/33 = 97.0%` on annotated guard lines vs. `11/37 = 29.7%` unannotated).

### 7.2 Prism Voir Dire (`prism/jury.py`, Experimental): Spectral Agent Fingerprints & With-the-Grain Juries

**Core question:** Instead of forcing identical agents into artificial Helix spin lenses, can we give candidate agents a short pre-task behavioral questionnaire (*Voir Dire*), run Prism on their responses to measure each agent's natural spectral phase, and select **4 maximally orthogonal jurors** — either replacing forced spin completely or aligning forced spin *with* each agent's natural grain?

#### Mathematical Formulation (`prism/jury.py`)

1. **Competence-Gated Behavioral Micro-Probes:** Each candidate agent $i$ answers a concise unseen probe (`VOIR_DIRE_PROBE_A` or `VOIR_DIRE_PROBE_B`) containing an objective bug-identification gate (`Q1`) plus three structured engineering-tradeoff choices (`Q2–Q4`: fix strategy, review priority, first verification instinct) and brief reasoning prose. Candidates failing `Q1` are excluded before geometry.
2. **`ENT`-Free 11-Pole Semantic Spectrum + Equal-Variance Residual Fusion:** Running Prism's 12-pole semantic extractor on short prose revealed that the `ENT` (entities/identifiers) pole absorbed **`97.5%–99.5%`** of raw L2 norm, starving the remaining 11 poles (`ACT`, `BND`, `CHG`, `END`, `ORD`, `PRT`, `REL`, `SEP`, `STA`, `TIM`, `VAL`) down to `1.1%` of fused residual variance. Dropping `ENT` yields `spectrum_11_vec` ($\mathbb{R}^{11}$), which is centered across the pool, normalized to unit Frobenius residual energy, and fused **50/50** with the centered structured decision vector `decision_vec` into `fused_vec`:
   $$\tilde{z}_i = \left[\frac{d_i - \bar{d}}{\sqrt{\frac{1}{N}\sum_j \|d_j - \bar{d}\|_2^2 + \epsilon}},\;\; \frac{s_i^{(11)} - \bar{s}^{(11)}}{\sqrt{\frac{1}{N}\sum_j \|s_j^{(11)} - \bar{s}^{(11)}\|_2^2 + \epsilon}}\right], \qquad \hat{v}_i = \frac{\tilde{z}_i}{\|\tilde{z}_i\|_2}$$
   *(Centered Log-Ratio `CLR` normalization was explicitly tested and **falsified**: `Mantel rho = -0.0749, p = 0.685`, because log-scaling sparse zero poles amplifies single-word noise.)*
3. **Competence- & Effort-Gated Orthogonal Jury Selection ($\max \det G_S$):** Over candidates passing `Q1`, `min_effort`, and `max_per_family`, `select_orthogonal_jury` maximizes the Gram determinant $\det(G_S) = \det(V_S V_S^\top) \in [0, 1]$ (exact combinatorial search for $\binom{N}{k} \le 50{,}000$; deterministic multi-start Modified Gram-Schmidt + Fedorov exchange otherwise), emitting an explicit diversity warning whenever $\det(G_S) < 0.25$.
4. **O(2)-Invariant With-the-Grain Spin Assignment (`assign_with_the_grain_seats`):** Maps the $k=4$ selected jurors onto the 4 orthogonal Helix phase angles $\{0^\circ, 90^\circ, 180^\circ, 270^\circ\}$ by anchoring PCA signs canonically to deterministic axis scores (invariant under $O(2)$ sign flips) and choosing the permutation maximizing circular phase alignment with each seat's natural lens affinity (`BOUNDARY/SECURITY`, `STATE/INVARIANT`, `RESILIENCE/PERF`, `REPRO/TEST`).
5. **Honest Permutation Nulls (`measure_phase_persistence`):** Evaluates cross-probe persistence via Mantel Spearman rank correlation and orthogonal Procrustes angular error against an **in-sample Monte Carlo permutation null** — correcting a **`+24–25°` optimistic bias** we discovered in hardcoded `90.0°` baselines at $N = 12$ (true permutation null mean is `65.0°–65.8°`).

#### Empirical Results (Phases 2 & 3 — `57` Live Runs, `21` Mechanically Verified Defects)

Target: unseen 3-file corpus (`auth_cache.py`, `ledger_store.py`, `query_router.py`, 308 lines) with 6 seeded bugs (`B1..B6`), 2 safe red herrings (`RH1`, `RH2`), and 15 additional mechanically verified defects (`U1..U15`, all checked with executable reproducer scripts):

| Arm (4 Jurors per Arm) | Frozen C1 (17) Rec / F1 | Frozen C2 (18) Rec / F1 | Expanded C4 (21) Rec / Prec / F1 | Pairwise Jaccard (C4) | Excl TP | Lead Shot Angles |
|---|---:|---:|---|---:|---:|---|
| **`Arm 2-High` (4-Family High + With-the-Grain Spin)** | **`17/17 (100%)` / `0.829`** | **`18/18 (100%)` / `0.857`** | **`21/21 (100.0%)` / `0.875` / `0.933`** | **`0.473`** *(lowest)* | **`6`** | Distinct per-seat spread |
| `Arm 1` (`4× claude-sonnet-5-5-high` + Forced Spin) | `15/17 (88.2%)` / `0.811` | `16/18 (88.9%)` / `0.842` | `17/21 (81.0%)` / `0.810` / `0.810` | `0.506` | `4` | `49.3°, 351.0°, 27.9°, 0.0°` |
| `Arm 2-Low` (`3L+1H` Prism4 + Forced Spin) | `14/17 (82.4%)` / `0.800` | `15/18 (83.3%)` / `0.833` | `15/21 (71.4%)` / `0.833` / `0.769` | `0.497` | `5` | `49.3°, 35.7°, 351.0°, 0.0°` |
| `Arm 3` (`Prism4` Diverse, **ZERO Spin — Unforced**) | `11/17 (64.7%)` / `0.759` | `11/18 (61.1%)` / `0.733` | `11/21 (52.4%)` / **`0.917`** / `0.667` | `0.718` *(collapsed)* | `5` | **`351.0° × 4` (collapsed)** |

**Three clear empirical laws from Voir Dire:**
1. **Unforced diversity cannot replace forced Helix spin (`Arm 3` falsified):** Without explicit orthogonal seat prompts, four diverse models converged on the same lead files (`351.0° × 4`, `0.718` Jaccard) and missed 10 of 21 defects.
2. **Low-effort noise mimics diversity (`Arm 2-Low` confounder):** Without a `min_effort` floor, maximizing $\det(G_S)$ preferentially selected noisy low-effort variants, costing recall on complex defects (`B3_PERF_DOS`).
3. **High-effort cross-family + with-the-grain spin dominates (`Arm 2-High`):** Real persistent family priors exist (`4/4` Claude chose `REPRO_TEST` vs. `0/8` Gemini on Probe B, Fisher $p = 0.0020$; `spectrum_11` exploratory Mantel $\rho = +0.2564, p = 0.0480$). Combining a high-effort floor (`min_effort="high"`), family diversity (`max_per_family=1`), and with-the-grain spin seat assignment hit **`21/21` (`100.0%`)** recall and **`0.933` F1** — beating 4 homogeneous high-effort Claude seats by **`+19.0pp` recall** and **`+0.123` F1**.

---

## 8. Empirical Benchmarks

### 8.1 Libc-Only C++20 Native Engine vs. Pure Python (`v0.22.0`–`v0.25.0`, Unprofiled 3-Run Medians)

All native runs verified `0` parity diffs against `PRISM_DISABLE_NATIVE=1` on Python 3.10 and Python 3.15 (`1,800` extractor fuzz cases + 6 real corpora + `3,353` injected OOMs with `0` leaks):

| Target | Pre-Opt Baseline | Opt-A Pure-Py (`P`) | Native C++20 (`libprism_native`) | Speedup vs. `P` | Speedup vs. Baseline |
|---|---:|---:|---:|---:|---:|
| **`prism-30f`** (`30` files) | `13,722.7 ms` | `1,199.1 ms` | **`105.6 ms`** | **`11.09×`** | **`~130×`** |
| **`prism-full`** (`319` files) | `~77,731 ms` *(485f)* | `4,825.9 ms` | **`531.0 ms`** | **`9.31×`** | — |
| **`pip-200f`** (`200` files) | — | `1,521.5 ms` | **`248.4 ms`** | **`5.96×`** | — |
| **`pip-700f`** (`700` files) | — | `4,433.7 ms` | **`634.7 ms`** | **`6.89×`** | — |
| **`fmt-5f`** (C++20, `103` total) | `3,895.3 ms` | `561.8 ms` | **`107.9 ms`** | **`4.98×`** | **`~36×`** |

### 8.2 Periodic Prime Compression (`v0.17.0`, Verified End-to-End Lossless)

Measured apples-to-apples against a compact short-name labeled call/concept graph (`name: ref1, ref2`). Compressed totals include the standalone Prime Legend, all `# CONDENSE` rules, and the unlabeled composite stream:

| Target | Primes (Blind-Deduped) | Unlabeled Composites | Density-Jump Condensations | Compact Graph Compression | Source Compression | `uint64` Fit | End-to-End Round-Trip |
|---|---:|---:|---:|---:|---:|---:|---|
| **Physics Equations** (`F,p,E,W,P,K`) | `6` (`0`) | `6` (`50.0%`) | `0` | `1.07×` (`16 → 15` tok) | `1.33×` | `100.0%` | **PASS** |
| **[`prism/fluor.py`](../prism/fluor.py)** (`jump`) | `13` (`0`) | `8` (`38.1%`) | `0` | **`4.36×`** (`458 → 105` tok) | **`112.44×`** | `75.0%` | **PASS** |
| **[`prism/furnace.py`](../prism/furnace.py)** (`jump`) | `24` (`0`) | `19` (`44.2%`) | `1` | **`5.43×`** (`1,054 → 194` tok) | **`132.86×`** | `100.0%` | **PASS** |
| **Full `prism/` repo** (`305` files, `1.76M` tok) | `975` (`1,296` collapsed) | `1,746` (`43.4%`) | `46` | **`9.17×`** (`107,729 → 11,751` tok) | **`149.86×`** | `67.1%` | **PASS** |

### 8.3 Foundation, Trajectory & SPL Benchmarks (`v0.1.0–v0.21.0`)

- **Skeleton Hydration (`21` flagship AI repos, `876` files, `2.94M` raw tokens):** **`5.68×` stub / `7.86×` multiband** compression with `0` span overlaps and **`100.0%`** exact line-span hydration ([`LLM_TRIAD_AUDIT.md`](LLM_TRIAD_AUDIT.md)).
- **Live Prompt & Trajectory Controls (`82,745` public rows + `32` live hermetic replays):** Proportional water-filling Nyquist budgeting (`1,400–5,000` tok) cuts cache reads **`-52.7%`** on monoliths and total input **`-21.1%`** on 5-file clusters at `100%` test parity; Watchdog Stage-2 reset cuts cache reads **`-19.9%`** ([`open-prompt-and-trajectory-benchmarks.md`](open-prompt-and-trajectory-benchmarks.md)).
- **Core Crystallization (`22dbe35..e5b1636`):** Reduced `skeleton.py` `16.0×` (`17,457 → 1,173` L), `defects.py` `13.2×`, `tag_team.py` `3.66×`, and eliminated `~21,000` net LOC while keeping `0` dependency cycles.
- **Sealed-Programmable Linux (`SPL`) Companion:** Compressing 54 pinned Linux kernel artifacts (`1.92M → 111.9k` tokens, `17.18×`) built an airgapped dual-kernel ARM64 microVM running 6 concurrent VMs in `1.0–3.8 s` with `7/7` kill-switch probes and **`1,282+` verified hash-chained ledger entries** across **`312` OSS repositories** (`255/255` consecutive shard passes, [`SPL_INTEGRATION.md`](SPL_INTEGRATION.md)).

---

## 9. Cross-Family Skeptic Verification, Falsifications & Honest Boundaries

Prism treats falsification as first-class engineering output (tracked with copy-pastable reproducers in [`docs/CLAIMS_AND_CHALLENGES.md`](CLAIMS_AND_CHALLENGES.md)):

### 9.1 Verified Falsifications & Open Gaps (Recorded Honestly)

1. **Unforced Voir Dire jurors (`Arm 3`) — FALSIFIED:** Dropping forced Helix spin collapsed coverage (`11/21`, `0.718` Jaccard, `351.0° × 4`). Forced orthogonal prompts remain mandatory.
2. **CLR normalization on sparse 12-pole prose — FALSIFIED:** `Mantel rho = -0.0749 (p = 0.685)`. Use `spectrum_11_vec` (non-`ENT`) with equal-variance residual fusion instead.
3. **Voir Dire probe & sample-size caveats (`v0.25.0`, OPEN):** `Arm 2-High` (`21/21`) was evaluated on one unseen 3-file corpus (`N=1`); recalibrated `VOIR_DIRE_PROBE_A` leaned `6/6 STATE_INVARIANT` on Q3 (`det = 0.2319 < 0.25` diversity warning fired honestly); `VOIR_DIRE_PROBE_B` selected `4/4` Gemini across element codenames; and `n=6` full high-effort persistence (`rho = +0.350, p = 0.151`) has strong single-model Carbon-high leverage (`rho = +0.879, p = 0.0075` LOO without Carbon).
4. **White-Light `A-F` security grade & trust-boundary heuristics (`CHG-01`, `CHG-02`, OPEN):** `assess_security_posture` remains an uncalibrated word-bag heuristic (renaming `x → i` flips `A` to `F`, and `.md` docs count toward `trust_boundary_files`). Rely on deterministic Python AST rules (`prism/_defects_*.py`) rather than the letter grade.
5. **Line-exact vs. CRLF byte-exact hydration (`CHG-10`):** `prism_hydrate` (MCP) and `pack="lossless"` preserve exact CRLF bytes, while the low-level helper `prism.skeleton.hydrate_spans` returns 100% exact LF-normalized line spans.
6. **Algebraic & static-analysis limits:** Raw prime products in `prism.primes` are commutative (pair with `chiral_order` or `prism.isomers` for execution order); static Python/polyglot extraction resolves direct and module-qualified calls conservatively without runtime type inference; Tier-C lenses require head-to-head benchmarks before promotion to Tier A.

---

## 10. Quick Reproduction

```bash
# Install Prism v0.25.0 from PyPI (prebuilt native wheels on macOS ARM64 & manylinux_2_28,
# pure-Python stdlib wheel everywhere else, zero runtime dependencies)
pip install prism-tokens

# 1. Native-accelerated Repo X-Ray + verify 100% pure-Python fallback parity
prism xray .
PRISM_DISABLE_NATIVE=1 prism xray .

# 2. Start the <1k-token stdio MCP server (with # guards: L..., file::sym@Lstart, expand_symbol)
prism-mcp --root .

# 3. Prism Voir Dire (behavioral micro-probes, orthogonal jury selection & persistence tests)
prism jury --help

# 4. Exact-rational .ac verification & 6-language codegen
prism ac --help

# 5. Tier-C experimental lenses (Periodic Primes, FRET, Furnace)
prism primes --equations "F=m*a; p=m*v; E=m*c^2; W=F*d; P=W/t; K=0.5*m*v^2"
prism primes prism/ --mode jump
```
