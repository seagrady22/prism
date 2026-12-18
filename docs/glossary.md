# Prism Key Terms Glossary

> **Navigation:** [Docs Hub](README.md) · [How Prism Works](how-prism-works.md) · [Operator Runbook](running-and-working-with-prism.md) · [Agents & MCP](agents-and-mcp-architecture.md) · [Math & Binning](binning-and-mathematics.md) · [ASCII Fluid Lab](ascii-fluid-generator.md) · [Why C++ & Benchmarks](cpp-and-benchmarks.md) · [Roadmap](ROADMAP.md)

Every core term, mathematical symbol, mode, and architectural pattern used across Prism, cross-linked to its source code and deep-dive documentation.

---

## Unified Stellar / Bounded-Plasma Ontology (Rosetta Stone)

Prism's historical names (`skeleton`, `hydrate`, `inflate`, `wireframe`, `crystal`) remain the **frozen public/MCP ABI** for backward compatibility and `< 1,000`-token schema stability. Conceptually, all primitives map onto a single **Bounded Stellar Plasma + Prism Spectrograph** ontology (where `Prism` is the spectrograph reading the star's spectrum, and **pressure determines priority while discrete structure determines permission**):

| Concept | Role in Bounded-Plasma Ontology | Existing ABI / Module Symbols (Unchanged) |
|---|---|---|
| **`axes`** | Zero-state coordinate frame (`0` mass, `0` tokens) | Empty corpus / origin frame |
| **`core`** | Spinning, ultra-compressed degenerate nucleus of standalone primes & pinned seeds (`149.86×` lossless addressing via legend) | [`prism/primes.py`](../prism/primes.py) (`PrimePeriodicTable`, `SuspectPrime`), `PIN_SEED` in `inflate_spans` |
| **`crystal`** | Cold, immutable white-dwarf remnant — byte-locked prefix that **cannot expand** | [`FrozenPrefixSession`](../prism/skeleton.py) (`prefix_sha256`, `prism_session`) |
| **`condense` / `fuse`** | Gravitational collapse of raw nebula source into compact primes, composites & higher density shells (`H..Og`) | `extract_skeleton`, `prism_skeleton`, `analyze_sources_primes`, `condense_molecule`, `auto_condense` |
| **`envelope`** | Ellipsoidal peripheral space outside the core where needed libraries & composites land on seam axes while ambient space stays **negative space** | Admitted non-seed spans (`INFLATED_FULL`, `INFLATED_SLICE`), composite molecules (`CompositeMolecule`) |
| **`lobe`** *(Roche Lobe + `L1`)* | Hard discrete equipotential graph cut where outward growth **must stop**; only addressed `L1` seam bridges cross into neighboring stars | `wireframe_mesh`, `WireframeNode`, `next_layer_seams`, `extract_call_edges` |
| **`expand`** | Controlled quantized-shell growth from `core` into `envelope` up to the `lobe` (space-constrained: minimum prime+composite basis; time-constrained: fast tension inflation) | `inflate_spans` ([`prism/furnace.py`](../prism/furnace.py)), `expand_to_floor` ([`prism/primes.py`](../prism/primes.py)) |
| **`resolve`** | Strictly byte-exact verbatim source retrieval through an addressed `L1` seam (never elided) | `hydrate_spans`, `prism_hydrate` ([`prism/skeleton.py`](../prism/skeleton.py)) |
| **`fission` / `fragment`** | Splitting heavy prime nuclei algebraically or slicing monolith spans into bounded hot sub-spans | `fission_prime` ([`prism/primes.py`](../prism/primes.py)), `_slice_monolith_span` ([`prism/furnace.py`](../prism/furnace.py)) |
| **`eject`** *(stellar wind)* | Stripping compressible low-density boilerplate, DTOs, and formatters (`Phi <= 0`) to antinode ejecta | `EJECTED_ANTINODE`, `gorkov_acoustic_focus` ([`prism/furnace.py`](../prism/furnace.py)) |
| **`equilibrate` vs `quench`** | Natural halt when all core seams/prime obligations close (`equilibrate`) vs forced stop at budget/step/hop caps (`quench`) | `QUENCH_SELF_CONTAINED`, `QUENCH_CLOSED_SEAMS`, `QUENCH_PAWL_CONVERGED`, `QUENCH_GIBBS_CONVERGED` vs `QUENCH_BUDGET_CAP`, `QUENCH_STEP_CAP` |
| **`spectrum`** | Multi-band spectroscopy reading the star without cutting it open (12-band EQ, asteroseismic modes, 6-color fluorescence) | `prism_spectrum`, `prism/bands.py`, `prism/eidophone.py`, `prism/fluor.py`, `prism/resonance.py` |

---

## Core Compression & Context Primitives

- **1-Hop Call-Graph Guard (`extract_call_edges`)** — Automatic graph pass in [`prism/skeleton.py`](../prism/skeleton.py) that keeps immediate callers and callees of a sidechain-focused symbol visible at `[stub]` (instead of dropping them to `[addr]`), preventing broken-signature edits during heavy ducking.
- **12-Band Software-Engineering Rack (`DEFAULT_MULTIBAND_RACK`)** — Prism's default multiband compressor in [`prism/bands.py`](../prism/bands.py), splitting codebases into **6 Major / Minor pairs** (`TYPES`/`MODEL`, `CONTRACT`/`CONTROLLER`, `UNIT`/`VIEW`, `DOMAIN`/`ARCH`, `INTEGRATION`/`INTERACTION`, `PROCESS`/`DEVOPS`) with independent thresholds $\tau_b$, ratios $\rho_b$, and ceilings $\text{ceil}_b$. See [Math & Binning (Section 1)](binning-and-mathematics.md#1-12-band-semantic-binning--piecewise-multiband-compression).
- **Address Tier (`[addr]`)** — The lightest skeleton representation: just the band tag, `event_id`, and line span (e.g., `[PROCESS:docs/runbook.md#deploy L12-280]`), ready for exact lossless hydration on demand.
- **Contour Tier (`[contour]`)** — Prism's deterministic 4th resolution tier between `[full]` and `[stub]`, enabled by `--warmth > 0` (`extract_warm_contour`). Keeps verbatim guard lines (`assert`, `raise`, boundary `if`, SQL `CONSTRAINT`, `return`) plus `# glue: <->` call edges while compressing routine body lines.
- **Exact-Span Hydration (`hydrate_spans`)** — Losslessly retrieving the exact original source lines (`start_line..end_line`) for one or more `event_id`s on demand, guaranteeing zero silent truncation loss when editing code.
- **Form Bands (`FORM_MINOR_BANDS`)** — The three highest-priority structural seam bands — `TYPES`, `CONTRACT`, and `UNIT` — compressed gently (`1.15:1`–`1.50:1`) and pinned warm (`form_floor` `0.88–0.95`) during Note-09 pumping grooves so architectural contracts never dissolve during solo implementation.
- **`FrozenPrefixSession`** — Multi-turn session manager in [`prism/skeleton.py`](../prism/skeleton.py) that locks Turn-1 skeleton bytes `0..len(prefix)` (verified by `prefix_sha256` and `prefix_intact`) and appends deduplicated `+HYDRATE` / `+FOCUS_CUE` / `+DELTA_NOTE` updates strictly to the tail so provider KV prompt caches stay warm (`0.10×` read vs. `1.25×` write).
- **KV-Cache Churn Trap** — The failure mode where re-sorting, re-compressing, or editing early bytes of a prompt between turns invalidates the provider's prefix KV cache, paying a `12.5×` per-token penalty (`1.25×` write instead of `0.10×` read) that erases Turn-1 compression wins.
- **Major / Minor Band Pairs (`SE_MAJOR_MINOR_PAIRS`)** — The chromatic pairing of implementation ("solo") bands (`MODEL`, `CONTROLLER`, `VIEW`, `ARCH`, `INTERACTION`, `DEVOPS`) against their seam/contract ("form") partners (`TYPES`, `CONTRACT`, `UNIT`, `DOMAIN`, `INTEGRATION`, `PROCESS`).
- **Sidechain Ducking** — Dynamic attenuation borrowed from audio mixing ([`prism/skeleton.py`](../prism/skeleton.py), [`lab/envelope.py`](../lab/envelope.py)): when a high-priority transient (`--key` symbol, failing test, seam error) fires, competing background bands duck cleanly to `[stub]` / `[addr]` while the key stays `[full]` and 1-hop neighbors stay guarded.
- **Soft-Knee Warmth (`--warmth` / `soft_saturate_bands`)** — Smooth $\tanh$ saturation blending hard-knee multiband ceilings with a rounded curve (`warmth` $\in [0, 1]$), emitting harmonic glow and preserving `[contour]` guard lines instead of dropping off a hard `[full] → [stub]` cliff. See [Math & Binning (Section 2)](binning-and-mathematics.md#2-soft-knee-tanh-saturation--warm-contours-contour).
- **Stub Tier (`[stub]`)** — A compact one-line structural signature + `event_id` + line range representing a function, class, type, heading, or DDL statement.
- **Token Skeleton (`SkeletonEvent` / `CompressedSkeleton`)** — The address-tagged, multiband-compressed structural map of a polyglot codebase (`.py`, `.md`, `.tex`, `.ts`/`.tsx`/`.js`/`.jsx`, `.rs`, `.sql`, `.c`/`.h`/`.hpp`/`.cpp`) produced locally on CPU with zero LLM cost.

---

## Signal Processing, Spectroscopy & Rework Risk (`lab/`)

- **12-Pole Semantic Primes (`p2..p37`)** — Prime-indexed semantic classification scheme in [`lab/spectrum.py`](../lab/spectrum.py) separating branching/ordering tokens (`SEP`, `ORD`, `END`), explicit structural boundaries (`BND`), magnitude bounds (`MAG`), and truth/assertion anchors (`TRU`).
- **ADSR Envelope** — Attack–Decay–Sustain–Release temporal curve in [`lab/envelope.py`](../lab/envelope.py) modeling how context bursts onto a task, settles into steady-state sustain, and releases cleanly when done.
- **Carrier / Payload Ringing** — Spectral contamination exposed by `octave_spectrum` ([Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md)) where verbose Markdown formatting (tables, rules, nested bullets) injects strong `2-4` and `4-8` periodic carrier harmonics (`SEP` clutter) that obscure semantic invariants. Moving formal specs to typed LaTeX environments (`\begin{definition}`, `\begin{theorem}`) suppresses ringing.
- **Cross-Bin Enveloping (`cross_envelop_signal`)** — Modulating carrier band $B$ by the low-pass Fourier contour of modulator band $A$ (bottom 20% of `rFFT` bins) rather than flatly concatenating $A + B$, generating emergent sidebands $f_{\text{carrier}} \pm f_{\text{env}}$ while discarding $A$'s raw clutter.
- **`mag_tru_deficit`** — Pre-flight warning raised by `assess_rework_risk` whenever a slice with $n \ge 40$ tokens has $\text{MAG} + \text{TRU} < 0.055$, signaling thin bounds/assertions where aggressive stubbing is risky.
- **Octave Binning (`octave_spectrum`)** — Partitioning permutation-normalized [Wiener–Khinchin](https://en.wikipedia.org/wiki/Wiener%E2%80%93Khinchin_theorem) Fourier power into 8 log-spaced wavelength bins (`2-4`, `4-8`, `8-16`, `16-32`, `32-64`, `64-128`, `128-512`, `512+` tokens/cycle) against the exact random-permutation null $E_{\text{null}} = k(n-k)/(n-1)$ where shuffled white gas equals `1.00×`.
- **`OVER_COMP_TAX!`** — The over-compression tax: squeezing a brittle, high-branching slice `4×` on Turn 1 only to trigger an `8×` `fix → fix` repair loop. Detected mechanically in `lab/knobs.py` and prevented by `R_rework` risk presets (`warm_contour`, `seam_shield`, `decompressed_focus`, `surgical_duck`).
- **Phase-Locked Violet Chords (`extract_phase_chords`)** — Rare high-self-information domain concepts whose low-frequency Fourier phase vectors align (`cosine >= 0.72`), revealing cohesive conceptual chapters purely from spatial token positions.
- **Rework Risk ($R_{\text{rework}}$)** — Pre-compression spectral ratio $R_{\text{rework}} = (\text{SEP} + \text{ORD} + \text{END}) / (\text{BND} + 0.01)$ predicting whether a slice is `low`, `elevated`, or `high` risk for over-compression rework. Calibrated separately for backend (`0.75 / 1.35`) and frontend (`0.30 / 0.60`) files.
- **Rhythmic Pumping (`RHYTHMIC_PUMP_PATTERNS`)** — Five Note-09 musical sidechain grooves (`bar_breathing`, `ghost_key`, `fast_triage`, `slow_refactor`, `polyrhythmic`) in [`lab/envelope.py`](../lab/envelope.py) and [`lab/fluid.py`](../lab/fluid.py) that rhythmically breathe Major implementation bands while pinning `FORM_MINOR_BANDS` warm.
- **Tempo Governor (`pocket` / `rushing` / `dragging`)** — Three-state anti-rush regulator from [Note 09](../notes/09-improv-and-tempo.md) (formalized in planned ticket `PRISM-004`): cuts retry tempo in half and sidechain-ducks onto the failing trace when consecutive verification bars fail with rising error flux.

---

## Agents, Hub, Visualizers & MCP

- **8-Field Handoff Packet** — Lean cross-agent handoff contract carrying only branch/SHA, clean tree state, files touched, mechanical gates + pass counts, native/fallback parity, caveats, exact next step, and non-goals (zero transcript dumps).
- **Endoh Melting Tokens (`TokenTracer`)** — Real repository code lines streaming into the `lab/fluid.py` glass prism and melting into velocity-advected RGB fluid particles colored by band. See [ASCII Fluid Generator](ascii-fluid-generator.md).
- **`FluidField`** — Pure-NumPy 2D incompressible Eulerian Navier–Stokes solver (Jos Stam *Stable Fluids*: vorticity confinement + semi-Lagrangian bilinear advection + Helmholtz–Hodge Jacobi pressure projection) powering the `prism` scene in [`lab/fluid.py`](../lab/fluid.py).
- **`libticket`** — Standalone algebraic ticket-graph library modeling work items as typed DAG nodes with `owner_approved` gates (`WaitsOnGate`) and `ExecutionRef` provenance instead of free-form prose boards.
- **Prism Hub (`prism/hub.py`)** — Blue-Team hardened, pure-stdlib loopback HTTP broker (`127.0.0.1`, `0600` per-launch bearer token, `Origin`/foreign `Host` refusal, zero HTTP `cmd_override`) coordinating minimal-context nodes, `ASK:` escalations, and Hyper/tmux Control Decks.
- **`prism-mcp` *(Planned: `LEARN-03` / `LEARN-12`)*** — Planned pure-stdlib JSON-RPC 2.0 stdio MCP server with slim tool profiles (`locate` 2 tools `<= 500` est. tok, `core` 7 tools), SHA-256 unchanged-file dedup, and optional downstream `proxy --lazy-tools` schema compression.
- **Reverse-Prism (`POST /cue`) *(Planned: `PRISM-003`)*** — Planned bi-directional visual cue protocol allowing clicks on spectral spikes or phase-coherent pairs in a visualizer to emit typed `VisualCue` actions directly into `prism.hub` (`sidechain_duck`, `hydrate`, `spawn_node`, `eq_override`).
- **U-Curve Cross-Family Routing** — Pairing high-reasoning Architect → fast compressed Builder → independent cross-family Skeptic (e.g., Claude auditing Antigravity/Gemini or vice versa) to catch correlated single-family blind spots.

---

## C++20, WASM & Three-Space Analysis

- **BND Evaporation Law** — Empirical finding from [`lab/cpp_study.py`](../lab/cpp_study.py) ([Note 13](../notes/13-cpp-asm-binary-case-study.md)): explicit `BND` semantic boundaries drop from `12.9%` in Space 1 (C++20) → `0.1%` in Space 2 (Assembly) → `0.0%` in Space 3 (Binary), explaining why Space-3 mistakes become Undefined Behavior.
- **Dark-Matter Parameters & Domain Ratcheting** — Unbounded or untyped runtime inputs (`dict[str, Any]`, open string units) that cause infinite-set branching and rabbit holes. Fixed by scanning real inputs and ratcheting them into closed typed tuples/enums (`TYPES`/`CONTRACT`) until an explicit exception warrants expanding the set.
- **Period-4 Crystal Peak ($P_4$)** — Binary byte-stream diagnostic $\text{PSD}(f = 0.25\text{ cyc/byte}) / \text{median}(\text{PSD})$. High on fixed-width 32-bit ARM64 (`60–138×`) or untyped Cython boilerplate (`701.8×`), collapsing to `0.76–0.98×` on variable-length LEB128 standalone `.wasm`.
- **Rabbit Hole Detection (RHD)** — Discipline of distinguishing bounded engineering tasks (governed by explicit `Done when:` requirements) from open-ended or widely-settled assumption proofs that burn tokens without converging ([Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md)).
- **Shannon Entropy ($H$)** — Byte-level [information entropy](https://en.wikipedia.org/wiki/Entropy_(information_theory)) $H = -\sum p_b \log_2 p_b \in [0, 8]$ bits/byte measuring how densely a compiler packed machine instructions into Space 3.
- **Three Spaces (Space 1 / Space 2 / Space 3)** — The three representations compared by `lab/cpp_study.py`: **Space 1** (Problem-domain OOP / types), **Space 2** (Assembly), and **Space 3** (Compiled binary `.dylib` / `.so` / `.wasm`).
- **Zero-Copy Batch `std::span` Seam** — Crossing the Python↔C++ ABI boundary once per batch with flat typed buffers (`array('d')`, `UnitCode`) instead of per-scalar `ctypes` calls, turning `1.39×` FFI-bound overhead into `461×–2,130×` native throughput with bit-identical `GEX_DISABLE_NATIVE=1` Python fallback.
- **Suspect Prime (`prism.primes`)** — A standalone indivisible unit (leaf function, irreducible Tarjan SCC nucleus, equation variable, or atomic kernel) assigned a density-ordered prime $P = (D \ll 8) \mid L$ and IUPAC element ($Z = \pi(P)$); called *suspect* because deeper zoom (`prism_hydrate` / `prism_binary`) can split it via `fission_prime`.
- **Density-Paged Prime Field (`P = (D << 8) | L`)** — Two-byte addressing splitting a global prime into an 8-bit density shell `D = P >> 8` and an 8-bit slot `L = P & 0xFF`. `D = 0` holds all 54 8-bit primes (`2..251` ↔ `H..Xe`), `D = 1` holds 43 primes (`257..509` ↔ `Cs..Bk`), and `D = 0..255` spans 6,542 mutually coprime primes.
- **Unlabeled Periodic Formula (`encode_periodic_formula`)** — Bijective canonical ascending-$Z$ IUPAC representation of a composite prime product (e.g. `3084 ↔ H2HeCs`), compressing composite functions and equations without storing any composite string labels.
- **Scale-Jumping Condensation / Fission** — Bidirectional renormalization in `prism.primes`: `condense_molecule` / `auto_condense` jumps a reused multi-atom cluster UP into Field `D + 1` via exact multiset subtraction; `fission_prime` splits a retired prime DOWN across composites and condensations while `expand_to_floor` keeps `molecule_gcd` / `molecule_lcm` exact.
- **Fluorescence Cytometry & FRET Ruler (`prism.fluor`)** — Six-color fluorophore code tagging (`BFP`–`RFP`), directional preceding-guard FRET efficiency $E = (1 + (r/R_0)^6)^{-1}$, and column-scaled Householder-QR Lawson–Hanson NNLS spectral unmixing to identify intrinsic code protein folds.
- **Contention Furnace & Gor'kov Acoustic Focusing (`prism.furnace`)** — Deterministic fuel-bounded 8-opcode thermodynamic contention VM (`FOCUS`, `PIN`, `CLASH`, `RADIATE`, `HARVEST`, `RATCHET`, `SWEEP`, `QUENCH`) using Gor'kov acoustic contrast $\Phi$ to snap dense streams onto pressure nodes and harvest deliberate L1 contention into sorted crystalline convergence.
