# Prism: Spectral Signal Processing, Physical Chemistry, and Density-Paged Periodic Prime Compression for Pre-LLM Code Intelligence

**Version:** `v0.17.0` · **Date:** December 17, 2026 · **Author:** Sean Grady ([ORCID `0009-0002-3117-3978`](https://orcid.org/0009-0002-3117-3978)) · **Repository:** [`seagrady22/prism`](https://github.com/seagrady22/prism) · **License:** MIT

> **Navigation:** [Repository README](../README.md) · [Docs Hub](README.md) · [OSS Contribution Workflow](OSS_CONTRIBUTION_WORKFLOW.md) · [Math & Binning](binning-and-mathematics.md) · [How Prism Works](how-prism-works.md) · [SPL Dual-Kernel Integration](SPL_INTEGRATION.md) · [LLM Triad Audit](LLM_TRIAD_AUDIT.md) · [Glossary](glossary.md)

---

## Abstract

Large-context coding agents face a structural bandwidth bottleneck: shipping raw multi-file repositories into prompt windows wastes 75–95% of input tokens on low-information scaffolding, breaks provider prefix caches when files are re-ordered, and primes models with misleading human identifier names. **Prism** addresses this problem *before* tokens reach any LLM, running entirely locally on CPU with **zero third-party runtime dependencies** (100% Python 3.10+ standard library, zero dependency cycles) and exposing a `< 1,000`-token 7-tool stdio MCP server (`983.0` tokens on wire).

This whitepaper unifies the three architectural pillars developed across `v0.1.0`–`v0.17.0`:

1. **Spectral Pre-LLM Compression & Byte-Locked Sessions (`v0.1.0–v0.5.0`):** 12-band Major/Minor software-engineering multiband compression, sidechain ducking, 1D/2D/3D frequency transforms (`platonic_hz`, `eidophone`, `lambdaphone`), address-only blind alpha-normalization (`blind_prime`), and byte-frozen KV-cache prefixes (`FrozenPrefixSession`) delivering **4–8×** skeleton compression with **100% exact line-span source hydration**.
2. **Physical-Chemical & Signal-Processing Code Spectroscopy (`v0.6.0–v0.16.0`):** Eleven zero-dependency deterministic lenses applying exact mathematics — Betti/Cheeger topology, Gibbs/Landauer thermodynamics, 1-WL structural isomers, Tarjan-SCC absorbing Markov kinetics, exact rational ($\mathbb{Q}$) Motzkin–Burger stoichiometry, Zwicker Bark psychoacoustic masking, cyclic-Jacobi/Kuramoto coupled resonance, 6-color FRET/NNLS protein fluorescence cytometry (`fluor`), and an 8-opcode Gor'kov acoustic-focused thermodynamic contention VM (`furnace`).
3. **Density-Paged Suspect Prime Addressing & IUPAC Periodic Atomic Table Compression (`v0.17.0`, `prism.primes`):** Every standalone indivisible concept (*Suspect Prime* — leaf function, irreducible SCC nucleus, equation variable, or atomic kernel) is ordered by operational density $\rho$ and assigned a globally coprime 2-byte prime $P = (D \ll 8) \mid L$ mapped bijectively onto the IUPAC Periodic Table, exploiting the exact alignment $\pi(256) = 54 = Z(\text{Xe})$ (Periods 1–5 closed at Noble Gas Xenon). **Composites carry zero string labels**, compressing directly into prime products $M = \prod P_i^{a_i}$ and bijective IUPAC formulas (`3084 ↔ H2HeCs`), with scale-jumping renormalization (`condense_molecule` / `fission_prime`) and floor-normalized `gcd`/`lcm` algebra. Across all 305 files of Prism's own codebase (`1.76M` source tokens), this achieves **9.17×** compact graph compression (**149.86×** source compression), **1,296** blind-deduplicated leaves, **43.4%** unlabeled composites, and **100% verified end-to-end lossless round-trip**.

---

## 1. System Architecture & Engineering Invariants

Prism enforces a strict three-plane separation between pure-stdlib analysis, optional numerical experimentation, and airgapped execution:

```mermaid
flowchart LR
    SRC["Source Repo / Equations / Binaries"] --> IO["Atomic FD-Pinned Walker<br/>prism/_safe_io.py"]
    IO --> SKEL["Low-Hz Skeletonizer & 12-Band EQ<br/>prism/skeleton.py · prism/bands.py"]
    IO --> SCI["Scientific Spectroscopy Stack<br/>topo · thermo · isomers · kinetics · stoich<br/>psycho · field · fluor · furnace"]
    IO --> PRIME["Density-Paged Suspect Primes<br/>prism/primes.py (P = D<<8 | L -> H..Og+)"]
    SKEL --> MCP["Read-Only MCP Server (<1k tok)<br/>prism/mcp_server.py (7 tools)"]
    PRIME --> COMP["Standalone Prime Legend<br/>+ Unlabeled Composite Stream"]
    MCP --> AGENT["Coding Agents / Triad Swarm<br/>(Claude · Gemini · GPT-6.3 Astra)"]
    AGENT --> SPL["Sealed-Programmable Linux (SPL)<br/>Airgapped Dual-Kernel MicroVMs"]
```

### Hard Release Invariants (CI-Enforced on Python 3.10–3.13)

| Invariant | Gate | Enforcement |
|---|---|---|
| **Zero core dependencies** | `dependencies = []` in `pyproject.toml`; pure Python stdlib in `prism/` | `tests/test_zero_deps.py` + isolated wheel metadata audit |
| **Zero dependency cycles** | Strictly acyclic import graph across all `prism/*.py` modules | `lab/tests/test_evolution_matrix.py` |
| **Sub-1k-token MCP schema** | Compact JSON `tools/list` wire strictly `< 1,000` tokens (`3,932` chars = `983.0` tok) | `prism/mcp_server.py` + release gate |
| **Atomic, FIFO-safe I/O** | `O_RDONLY \| O_NONBLOCK \| O_NOFOLLOW \| O_CLOEXEC` + `fstat(fd)` + `16 MiB` cap + `(st_dev, st_ino)` dedup | `prism/_safe_io.py` + real POSIX `os.mkfifo` tests |
| **Cross-family skeptic audit** | Independent read-only audits by Claude Opus & Codex GPT-6.3 Astra before every minor release | `prism/tag_team.py --readonly` + regression tests |

---

## 2. Spectral Skeletons, 12-Band EQ & Byte-Locked KV Sessions (`v0.1.0–v0.5.0`)

Traditional truncation drops tokens uniformly by byte offset, severing interface contracts alongside verbose boilerplate. Prism decomposes source files across **12 chromatic Software-Engineering bands** organized as 6 Major (implementation/narrative) / Minor (seam/contract) pairs (`prism/bands.py`). Each band $b$ passes through a piecewise multiband transfer function $C_b(r_b)$ that protects `CONTRACT` (`1.15:1`), `TYPES` (`1.20:1`), and `UNIT` (`1.50:1`) while limiting `DEVOPS` and `PROCESS` at `12:1`.

- **Exact line-span sparse hydration:** `prism_skeleton` emits a low-Hz addressed map (`## path` + `::symbol`), and `prism_hydrate` pulls exact source line spans strictly on demand (`pack="lossless"` preserves original CRLF and trailing newlines). `FrozenPrefixSession` locks Turn 1's byte prefix and appends hydrated spans at the tail (`prefix_intact == True`), eliminating provider KV-cache invalidation.
- **3D Spectral Focusing:** Pure-stdlib 1D Radix-2 FFT on line complexity (`prism/platonic_hz.py`), 2D Graph Laplacian Eidophone sweeps (`prism/eidophone.py`), and $N$-Lambdaphone BM25 + graph + sibling + git co-change ranking (`prism/lambdaphone.py`).
- **Blind / Address-Only Normalization (`prism/blind_prime.py`):** Strips human-chosen filenames, function names, parameters, and local variable names to canonical addresses (`@F0`, `L1-L24`, `f0`, `v0`) while preserving keywords, primitive types, operators, and OS/IO/crypto sinks. Comparing the operational facet vector implied by a symbol's *name* against its *blind body* yields the **Name-vs-Prime Phase Delta** $\Delta\phi \in [0^\circ, 90^\circ]$, flagging lying or drifted identifiers.

---

## 3. Physical-Chemical & Signal-Processing Spectroscopy (`v0.6.0–v0.16.0`)

Every module below lives as a pure-stdlib leaf in `prism/`, sharing atomic FD-pinned collection via `prism/_safe_io.py` and finite strict JSON output (`allow_nan=False`).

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

## 4. Density-Paged Suspect Primes & Periodic Atomic Table Compression (`v0.17.0`)

**Module:** [`prism/primes.py`](../prism/primes.py) · **CLI:** `prism primes` (aliases: `periodic`, `atoms`, `suspect`) · **Tests:** [`tests/test_primes.py`](../tests/test_primes.py)

### 4.1 Core Insight: Gauge Symmetry, Density, and the 8-Bit Xenon Alignment

Under the Fundamental Theorem of Arithmetic, the multiplicative monoid $(\mathbb{Z}_{>0}, \times)$ is the free commutative monoid on the primes. Any permutation of prime labels assigned to indivisible units (*Suspect Primes*) is an exact algebraic isomorphism (**gauge symmetry**).

However, **physically** every prime $p$ represents **1 indivisible unit of volume** carrying $\log_2 p$ bits of mass. Ordering Suspect Primes monotonically by measured operational density $\rho$ (irreducible `zlib`/Shannon bits + control/operator complexity per unit) yields three simultaneous laws:

1. **Exact Additive Molar Mass:** For any composite molecule $M = \prod_i P_i^{a_i}$, bit-length is no longer an arbitrary hash — it is additive physical mass:
   $$\operatorname{Mass}(M) = \log_2 M = \sum_i a_i \log_2 P_i$$
2. **Automatic Huffman Packing:** Tiny, ubiquitous leaf primitives (`mov`, `cmp`, getters, guards) receive the smallest primes (`2, 3, 5, 7, ...`), keeping high-fan-in composite integers compact, while rare dense kernels receive heavier primes.
3. **2-Byte Density-Paged Fields & Exact Noble-Gas Closure (`P = (D << 8) | L`):**
   Splitting a 16-bit global prime into an 8-bit **density field** $D = P \gg 8$ and an 8-bit **local slot** $L = P \mathbin{\&} \text{0xFF}$ aligns **exactly** with the IUPAC Periodic Table via $Z = \pi(P)$:

| Density Field `D` | Numeric Range | Prime Count | Prime Bounds | IUPAC Elements ($Z = \pi(P)$) | Physical / Structural Role |
|---:|---|---:|---|---|---|
| **`D = 0`** | `0..255` | **54** | `2 .. 251` | **`H` (1) .. `Xe` (54)** — *exact Period 5 Noble Gas!* | Light atomic primitives (1-byte address `L`, `D` omitted) |
| **`D = 1`** | `256..511` | **43** | `257 .. 509` | **`Cs` (55) .. `Bk` (97)** | Medium-density atoms & condensed Field-0 clusters (`1:L`) |
| **`D = 2`** | `512..767` | **38** | `521 .. 761` | **`Cf` (98) .. `Og` (118)** (`P=647`) + `Uue`.. | Heavy irreducible kernels & transuranic fission candidates (`2:L`) |
| **`D = 3`** | `768..1023` | **37** | `769 .. 1021` | Systematic IUPAC superheavies (`Z = 136..172`) | Dense subsystems / higher-order condensations (`3:L`) |
| **`D = 0..255`** | `0..65,535` | **6,542** | `2 .. 65,521` | Full 2-byte Periodic Table (`Z = 1..6,542`) | Globally coprime across all 256 density fields |

Because every $(D, L)$ address is a **real global prime** (not a per-field reset to `2..251`), primes across `D = 0`, `D = 1`, `D = 2`, ... are **mutually coprime**, allowing cross-density `gcd`, `lcm`, and divisibility checks in a single integer without collision. Prime density naturally thins (`54 → 43 → 38 → 37 → 35 ...`) by the Prime Number Theorem, matching the real Periodic Table and codebase mass distributions.

In `--mode jump` (default), density field assignment uses overflow-safe log-octave shells anchored to the corpus's atomic baseline $\rho_{\text{base}}$:

$$D(u) = \left\lfloor \frac{\ln \rho(u) - \ln \rho_{\text{base}}}{\ln 4} + 10^{-12} \right\rfloor$$

Every 4× increase in irreducible structural mass jumps up one density shell (`D = 0 → D = 1 → D = 2`), while overflowing a full field automatically spills into `D + 1`. In `--mode pack`, primes pack lightest-to-heaviest starting at `D = 0` (`H..Xe`) for maximum 1-byte occupancy before spilling into `D = 1`.

### 4.2 Unlabeled Composites & Strictly Bijective Periodic Formulas

**Key design rule:** *Only standalone indivisible concepts (Suspect Primes) carry entries in the Periodic Table legend. Composites carry zero string labels.*

- Every composite function, derived equation, or call subgraph compresses purely into its prime product $M = \prod_i P_i^{a_i}$ and canonical ascending-$Z$ IUPAC formula (`encode_periodic_formula` $\leftrightarrow$ `parse_periodic_formula`), e.g.:
  - $3084 = 2^2 \cdot 3 \cdot 257 \;\Longleftrightarrow\;$ `H2HeCs`
  - Physics equations `F = m*a`, `E = m*c^2`, `W = F*d` with `H=2:m`, `Li=5:a`, `B=11:d`, `C=13:c` compress unlabeled composites directly to `HLi` (`10`), `HC2` (`338`), `HLiB` (`110`), with $\gcd(F, E) = \text{H} = 2$ (`m`).
- For $Z \ge 119$, systematic IUPAC symbols (`Uue`, `Ubn`, ..., `Unbq`) form an exact bijective base-10 encoding over 10 disjoint letters (`n,u,b,t,q,p,h,s,o,e`) of length $\ge 3$, guaranteed never to collide with any 1- or 2-letter standard symbol (`H..Og`).
- Because prime multiplication is commutative ($2 \cdot 3 = 3 \cdot 2$), every composite pairs its compositional integer $M$ with a source-ordered `chiral_order` tuple of first-appearance primes so order-sensitive isomers remain distinguishable.
- Standalone leaves are deduplicated via **blind operational equivalence** (`alpha_normalize_source` while preserving unresolved external call targets so `mylib.alpha(u)` and `mylib.beta(u)` never falsely merge).

### 4.3 Scale-Jumping Renormalization & Floor-Normalized Algebra

Because indivisibility is scale-dependent, Suspect Primes support lossless bidirectional zoom:

- **Jump UP (`condense_molecule` & `auto_condense`):** Promote a multi-atom Field-$k$ cluster into a single prime $P_{\text{heavy}}$ in Field $\ge k + 1$. During `build_periodic_prime_table(..., auto_condense=True)`, exact floor factors are computed *first*, and reused hubs ($\text{in\_degree}_{\text{ext}} \ge 2$, $\ge 4$ factors) are factored out strictly by **exact multiset subtraction**, guaranteeing the exact invariance theorem:
  $$\forall c,\quad \operatorname{expand\_to\_floor}(\text{auto\_condense}=\text{True}, c) \equiv \operatorname{expand\_to\_floor}(\text{auto\_condense}=\text{False}, c)$$
  Condensed hubs require no English labels — only an algebraic `# CONDENSE` entry (`Cs=1:1:HHeLiBe`) emitted alongside the legend.
- **Jump DOWN (`fission_prime`):** When deeper hydration (`prism_hydrate` or `prism_binary`) splits a Suspect Prime $p \to \prod q_j^{e_j}$, $p$ retires to `fissions` and every composite and condensation rewrites cleanly:
  $$M' = \frac{M}{p^k} \left(\prod_j q_j^{e_j}\right)^k$$
  Guarded against intermediate condensed-prime cycles, retired-prime resurrection, unlabeled condensation collisions, and silent exponent truncation.
- **Iterative Floor-Normalized Algebra:** `expand_to_floor` uses an explicit 3-color iterative post-order stack (immune to Python recursion limits on $>1,000$ chained condensations), ensuring `molecule_gcd`, `molecule_lcm`, and `molecule_contains` remain exact across mixed density fields.

---

## 5. Empirical Benchmarks

### 5.1 Periodic Prime Compression (`v0.17.0`, Verified End-to-End Lossless)

Measured apples-to-apples against a compact short-name labeled call/concept graph (`name: ref1, ref2`, no inflated file paths on edges). Compressed totals include the standalone Prime Legend, all `# CONDENSE` rules, and the unlabeled composite stream; `Round-Trip` verifies full text-decode $\to$ `expand_to_floor` equality against every composite's base prime multiset.

| Target | Primes (Blind-Deduped) | Unlabeled Composites | Density-Jump Condensations | Compact Graph Compression | Source Compression | `uint64` Fit | End-to-End Round-Trip |
|---|---:|---:|---:|---:|---:|---:|---|
| **Physics Equations** (`F,p,E,W,P,K`) | `6` (`0`) | `6` (`50.0%`) | `0` | `1.07×` (`16 → 15` tok) | `1.33×` | `100.0%` | **PASS** |
| **[`prism/fluor.py`](../prism/fluor.py)** (`jump`) | `13` (`0`) | `8` (`38.1%`) | `0` | **`4.36×`** (`458 → 105` tok) | **`112.44×`** | `75.0%` | **PASS** |
| **[`prism/furnace.py`](../prism/furnace.py)** (`jump`) | `24` (`0`) | `19` (`44.2%`) | `1` | **`5.43×`** (`1,054 → 194` tok) | **`132.86×`** | `100.0%` | **PASS** |
| **Full `prism/` repo** (`305` files, `1.76M` tok) | `975` (`1,296` collapsed) | `1,746` (`43.4%`) | `46` | **`9.17×`** (`107,729 → 11,751` tok) | **`149.86×`** | `67.1%` | **PASS** |

*On `prism/fluor.py` (`--mode jump`), density shells separate automatically by operational mass: tiny helpers (`_safe_disp`, `*.to_dict`) land in `D=0` (`H..C`), mid-weight routines (`gaussian_spectral_response`, `compute_fret_efficiency`) jump to `D=1` (`Cs..Pr`), and heavy numeric kernels (`_resolve_laser_wavelengths`, `_qr_lstsq`) jump to `D=2` (`Cf, Es`, flagged `fission_candidate`).*

### 5.2 Prior Foundation Benchmarks (`v0.1.0–v0.16.0`)

- **Skeleton Hydration (`21` flagship AI repos, `876` files, `2.94M` raw tokens):** **`5.68×` stub / `7.86×` multiband** compression with `0` span overlaps and **`100.0%`** exact line-span hydration ([`LLM_TRIAD_AUDIT.md`](LLM_TRIAD_AUDIT.md)).
- **Live Prompt & Trajectory Controls (`82,745` public rows + `32` live hermetic replays):** Proportional water-filling Nyquist budgeting (`1,400–5,000` tok) cuts cache reads **`-52.7%`** on monoliths and total input **`-21.1%`** on 5-file clusters at `100%` test parity; Watchdog Stage-2 reset cuts cache reads **`-19.9%`** ([`open-prompt-and-trajectory-benchmarks.md`](open-prompt-and-trajectory-benchmarks.md)).
- **Sealed-Programmable Linux (`SPL`) Companion:** Compressing 54 pinned Linux kernel artifacts (`1.92M → 111.9k` tokens, `17.18×`) built an airgapped dual-kernel ARM64 microVM running 6 concurrent VMs in `1.0–3.8 s` with `7/7` kill-switch probes passing and **`1,282+` verified hash-chained ledger entries** across **`312` OSS repositories** (`255/255` consecutive shard passes, [`SPL_INTEGRATION.md`](SPL_INTEGRATION.md)).

### 5.3 Self-Refraction: Prism-on-Prism Core Crystallization & SPL Overlay (`22dbe35..e5b1636`)

Applying Prism's own spectroscopy stack (`prism topo`, `prism thermo`, `prism psycho`, `prism field`, `prism isomers`) directly to `prism/` confirmed the **Crystal Center + Hydrated Peripherals** geometry and eliminated **`~21,000` net runtime LOC** while keeping **`0` dependency cycles** across all `64` non-lang modules and **`891/891` pytest green** (`6/6` + `5/5` cross-family Triad `HOLDS`):

| Module / Metric | Before Crystallization | After Crystallization | Reduction / Verification |
|---|---:|---:|---|
| [`prism/skeleton.py`](../prism/skeleton.py) | `17,457` lines (`794 KiB`) | `1,173` lines (`49.5 KiB`) | **`16.0×` smaller** (`skeleton -> bands` VSWR `153.8 → 3.3`, `46×`; `lang_builtin.py` + O(1) `lang_registry.py` + auto-synced `skeleton.pyi`) |
| [`prism/defects.py`](../prism/defects.py) | `4,732` lines (`235.7 KiB`) | `414` lines (`17.8 KiB`) | **`13.2×` smaller** (`defects -> skeleton_types` VSWR `18.15 → 1.37`; 5 leaf analyzers `_defects_*`; `390/390` oracle parity) |
| [`prism/tag_team.py`](../prism/tag_team.py) | `3,403` lines (`139.9 KiB`) | `863` lines (`38.2 KiB`) | **`3.66×` smaller** (`swarm -> tag_team` VSWR `113.93 → 31.10`; 4 leaf helpers `_tag_team_*`) |
| Shared Polyglot & Math Primitives | `893` duplicate AST helpers across `245` `lang_*` files | [`prism/_lang_common.py`](../prism/_lang_common.py) (`356L`) + [`prism/_numeric.py`](../prism/_numeric.py) | **`-11,313` net LOC** (`1,248/1,248` SHA-256 event parity); Tarjan SCC / entropy / finite guards unified across 12 lenses |
| Repo Psychoacoustic Peak / Crest | `52,005` tok peak · `32.05 dB` crest | `14,155` tok peak · `26.35 dB` crest | **`3.67×` quieter peak** (`-5.70 dB` crest; RMS `1,299.4 → 681.3` tok) |
| Airgapped SPL `/opt/prism-pkg` Overlay | Bundled inside untrusted job inputs | `72` Core+Lenses files (`3.2 MiB`, `0` `lang_tier*` files) | **`0 / 256` input files spent on Prism**; EL1 Landlock RO; `1.19 s` HVF wall (`LivePrism=6/6 OK`, `Ledger#1282`) |

Thermodynamic Gibbs free-energy checks ($\Delta G = \Delta H - T\Delta S$) further showed that keeping `prism/` as a **flat package namespace** with private leaf submodules is the structural ground state compared to nested sub-packages — zero import indirection while cleanly separating the `72`-file Core+Lenses overlay from the `244` lazy `lang_tier*.py` peripheral packs.

---

## 6. Cross-Family Skeptic Verification & Honest Limitations

Every Prism minor release undergoes independent **read-only cross-family skeptic audits** (Claude Opus + Codex GPT-6.3 Astra via `prism.tag_team --readonly`) before tagging. On `v0.17.0`, cross-family auditing caught and drove regression-tested fixes for 15 concrete edge cases:

- **Algebraic & Graph Soundness:** Nested equation exponentiation (`E = a^2; F = E^2`), diamond-DAG floor equivalence under `auto_condense`, external atom propagation through mutually recursive Tarjan SCCs, intermediate condensed-prime cycle guards and retired-prime resurrection guards in `fission_prime`, and removal of silent exponent clamping.
- **Number-Theoretic & DoS Resilience:** Upgraded `is_prime` to full **Baillie–PSW** (20 Miller–Rabin witnesses `2..71` + Selfridge strong Lucas), rejecting the 13-base strong pseudoprime `3,317,044,064,679,887,385,961,981`; added $O(1)$ integer square-root splitting + bounded Brent–Pollard rho in `factorize_molecule` so adversarial semiprimes never hang; guarded float log-ratio subtraction across `[1e-308, 1e308]`.
- **Static Analysis & I/O Hygiene:** Fixed AST pre-order call order (`chiral_order`), parameter/local shadowing (`def caller(a): return a(1)`), external call preservation in blind deduplication, and real POSIX `os.mkfifo` non-blocking rejection.

### Honest Mathematical & Practical Boundaries

1. **Commutativity vs. Execution Order:** Raw prime products encode unordered *stoichiometric composition* ($p_1 p_2 = p_2 p_1$), not control-flow order. Callers needing order sensitivity must inspect `CompositeMolecule.chiral_order` or pair with `prism.isomers` / directional `BFP → RFP` FRET in `prism.fluor`.
2. **Operator-Agnostic Equations:** `extract_equation_concepts` captures multiplicative variable stoichiometry (`P = W / t` and `Q = W * t` share composition `{W: 1, t: 1}`); negative/fractional exponents are explicitly rejected rather than silently approximated.
3. **Single-Register `uint64` Capacity:** A native `uint64` holds up to **8** worst-case `D = 0` primes ($251^8 \approx 1.58 \times 10^{19} < 2^{64}$), **15** smallest primes ($47\# \approx 6.15 \times 10^{17}$), or **4** worst-case `uint16` primes ($65521^4 < 2^{64}$). Larger composites transition seamlessly to bounded Python arbitrary-precision `int` (up to `MAX_MOLECULE_BITS = 8192`) and exact canonical IUPAC formulas.
4. **Static Call Resolution:** Python/polyglot extraction resolves static direct, `self`/`cls`, and unique module-qualified calls conservatively without runtime type inference; dynamic dispatch (`getattr`, callbacks) stays visible as external call signatures rather than speculative graph edges.

---

## 7. Quick Reproduction

```bash
# Install zero-dependency Prism v0.17.0
pip install git+https://github.com/seagrady22/prism@v0.17.0

# 1. Periodic Prime compression on equations (standalone atoms -> H..C; derived equations unlabeled)
prism primes --equations "F=m*a; p=m*v; E=m*c^2; W=F*d; P=W/t; K=0.5*m*v^2"

# 2. Density-jumping Periodic Table + compression benchmark on a codebase
prism primes prism/ --mode jump
prism primes prism/fluor.py --legend

# 3. Full spectroscopy & contention suite
prism fluor prism/
prism furnace --bench --sizes 16,32,64
prism field prism/
prism xray .
```
