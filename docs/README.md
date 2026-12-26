# Prism Documentation Hub

Welcome to the semantic documentation suite for **Prism** — a zero-dependency, CPU-only pre-LLM token-compression engine, polyglot code skeletonizer, byte-locked KV-cache manager, local agent broker, and signal-processing research lab.

Every guide below follows two strict engineering rules:
1. **Semantic & hyperlinked:** Concepts link directly to their exact Prism source module, formal mathematical foundation, and reproducible benchmark.
2. **Present tense means shipped today:** Planned tickets and roadmap capabilities are explicitly tagged as **Planned ([`ROADMAP.md`](ROADMAP.md))** so you never confuse live code with upcoming design.

---

## Choose Your Reading Path

```mermaid
flowchart LR
    START["New to Prism?"] --> OSS["Past OSS PR archive<br/>OSS_CONTRIBUTION_WORKFLOW.md"]
    START --> A["Plain-English Overview<br/>how-prism-works.md"]
    START --> B["Run It Today<br/>running-and-working-with-prism.md"]
    B --> C["Agent & MCP Integration<br/>agents-and-mcp-architecture.md"]
    C --> SPL["Sealed-Programmable Linux (SPL)<br/>SPL_INTEGRATION.md"]
    B --> D["Live ASCII Fluid Lab<br/>ascii-fluid-generator.md"]
    A --> E["Math & Practical Binning<br/>binning-and-mathematics.md"]
    E --> F["Why C++20 & Benchmarks<br/>cpp-and-benchmarks.md"]
    C --> G["Open Roadmap<br/>ROADMAP.md"]
    F --> G
```

- **Received an earlier open-source PR from our retired program?** Start with [**Past Open Source Contributions & Crystal Architecture**](OSS_CONTRIBUTION_WORKFLOW.md) — records the retired external-submission program, 10-second local scanner reproduction, and Crystal Center + Hydrated Peripherals design.
- **Want the latest releases (`v0.22.0–v0.25.0`: C++20/WASM native wheels, 5-wave agent ergonomics, `# guards: L...`, Prism Voir Dire)?** Read [**Prism 0.25.0 Release Notes**](release-0.25.0.md) (and [`0.24.0`](release-0.24.0.md), [`0.23.0`](release-0.23.0.md), [`0.22.0`](release-0.22.0.md)).
- **Want the unified `v0.25.0` architecture, math & empirical paper?** Read the [**Prism Technical Whitepaper (`v0.25.0`)**](WHITEPAPER.md) and [**Claims, Challenges & Refutations Ledger**](CLAIMS_AND_CHALLENGES.md).
- **Want to verify behavior with exact-rational acceptance criteria (`.ac`)?** Read the [**Acceptance Criteria Guide**](acceptance-criteria.md) and [**Prism 0.21.0 Release Notes**](release-0.21.0.md).
- **Want the 5-minute intuition first?** Start with [**How Prism Works**](how-prism-works.md), then scan the [**Glossary**](glossary.md).
- **Want to run Prism on your repo right now?** Go straight to [**Running & Working With Prism**](running-and-working-with-prism.md).
- **Connecting Claude Code, Antigravity, local brokers, or MCP?** Read [**Architecture Between Agents and MCP**](agents-and-mcp-architecture.md).
- **Running untrusted repos, OSS bug fixes, and Triad agents inside sealed dual-kernel microVMs?** Read [**Sealed-Programmable Linux (`SPL`) & Prism Integration**](SPL_INTEGRATION.md).
- **Want to know why binning saves rework (and see the math)?** Read [**Semantic Mathematics & Practical Binning**](binning-and-mathematics.md).
- **Curious how the terminal fluid physics & visualizer work?** Read [**The Truecolor ASCII Fluid Generator**](ascii-fluid-generator.md).
- **Evaluating C++20 / Standalone WASM rewrites and empirical numbers?** Read [**Why C++20 & Complete Benchmarks**](cpp-and-benchmarks.md).
- **Looking for what ships next or picking up a ticket?** Go to the [**Prism Roadmap & Open Tickets**](ROADMAP.md).

---

## Documentation Map

| Guide | What It Covers | Audience |
|---|---|---|
| [**Past Open Source Contributions & Crystal Architecture**](OSS_CONTRIBUTION_WORKFLOW.md) | Historical record of the retired external OSS submission program, 10-second local scanner guide, and the Crystal Center + Hydrated Peripherals architecture. | OSS maintainers & newcomers |
| [**Acceptance Criteria Guide (`.ac`)**](acceptance-criteria.md) | Exact-rational `.ac` language, `verified` vs. `predicted` vs. `unknown` evidence reporting, two-source reversed-reading walkthrough, and release-matrix checks. | Engineers & auditors |
| [**Prism 0.25.0 Release Notes**](release-0.25.0.md) | AST `# guards: L...` fallback digest (`5.8×` internal `cli.py` accuracy jump), **Prism Voir Dire** (`prism/jury.py`, high-effort 4-family with-the-grain spin `21/21 = 100%` / `0.933` F1 + honest falsifications), canonical `measure_model_shot_angle`, and Tier B PyPI wheels. | Everyone |
| [**Prism 0.24.0 Release Notes**](release-0.24.0.md) | Cross-file `file::sym@Lstart` AST call edges (`100.0%` core 13-sym accuracy), `prism_hydrate` `expand_symbol=True` + `resolved_path` echo (`27/27` Claude anchors), and SPL proxy/verdict security hardening. | Everyone |
| [**Prism 0.23.0 Release Notes**](release-0.23.0.md) | Zero-swallow `[MODEL:addr]` packets, AST-scoped call edges, guess-proof `<1k`-tok MCP coercion + `line_numbers=True`, native `agy` Helix & fingerprint telemetry (Waves 1–3). | Everyone |
| [**Prism 0.22.0 Release Notes**](release-0.22.0.md) | Libc-only C++20 native engine + 0-import standalone `.wasm` (`4.98×–11.09×` speedup), 100% pure-Python fallback parity (`PRISM_DISABLE_NATIVE=1`), and Tier B prebuilt PyPI wheels (`dependencies = []`). | Everyone |
| [**Technical Whitepaper (`v0.25.0`)**](WHITEPAPER.md) | Unified 6-pillar architecture (`v0.1.0`–`v0.25.0`): 12-band EQ, Tier-C spectroscopy & Periodic Primes, `.ac`/Glue/SPL Helix, libc-only C++20/WASM engine, 5-wave multi-model empirical lift, Prism Voir Dire with-the-grain juries, and honest falsifications. | Everyone / Researchers |
| [**Claims, Challenges & Refutations Ledger**](CLAIMS_AND_CHALLENGES.md) | Tier A / B / C core-vs-experimental boundary, verified claims register (`CLM-01`–`CLM-11`), open gaps, and honest falsification log (`CHG-01`–`CHG-11`) with reproducers. | Skeptics, auditors & contributors |
| [**Prism 0.21.0 Release Notes**](release-0.21.0.md) | Unified stable `0.21.0` summary: `.ac` evidence hardening & multi-domain parsing, 6-language codegen, capped Height-2 [Glue](glue.md) (`step`, `traps`, `probe_boundaries`, `scaffold`, plus `21b`–`21j` planners), 17 advisory Python AST boundary checks, and cross-platform Linux & Windows qualification. | Everyone |
| [**Prism 0.21.0b11 · 21z2**](release-0.21.0b11.md) | Multi-domain `.ac` parsing (`parse_domains`), single-call `memory()`, adversarial `probe_boundaries()`, and AC → guard/`pytest`/`RED_CALL_ADMIN` `scaffold()`. | Everyone |
| [**Prism 0.21.0b10 · 21z**](release-0.21.0b10.md) | Capped Height-2 [Glue](glue.md) envelope (`step`), Assumption Ledger, and AC Trap Registry (`traps`). | Everyone |
| [**Prism 0.21.0b9 · 21j**](release-0.21.0b9.md) | [Glue](glue.md) finds shared sources and minimizes witness questions. | Everyone |
| [**Prism 0.21.0b8 · 21i**](release-0.21.0b8.md) | [Glue](glue.md) aligns observations and selects joins by estimated cost. | Everyone |
| [**Prism 0.21.0b7 · 21h**](release-0.21.0b7.md) | [Glue](glue.md) finds missing combinations across locally correct agents. | Everyone |
| [**Prism 0.21.0b6 · 21g**](release-0.21.0b6.md) | [Glue](glue.md) tests local limits and delegates a missing measurement to a selected family. | Everyone |
| [**Prism 0.21.0b5 · 21f**](release-0.21.0b5.md) | [Glue](glue.md) finds the fewest family observations needed to settle a decision. | Everyone |
| [**Prism 0.21.0b4 · 21e**](release-0.21.0b4.md) | [Glue](glue.md) checks whether a memory strategy still works and tests alternatives. | Everyone |
| [**Prism 0.21.0b3 · 21d**](release-0.21.0b3.md) | [Glue](glue.md) measures memory requirements and routes questions to peer agents. | Everyone |
| [**Prism 0.21.0b2 · 21c**](release-0.21.0b2.md) | [Glue](glue.md) checks whether item counts hide a difference between outcomes. | Everyone |
| [**Prism 0.21.0b1**](release-0.21.0b1.md) | [Glue](glue.md) plans questions and measurements for competing acceptance criteria. | Everyone |
| [**How Prism Works**](how-prism-works.md) | Visual, plain-English walkthrough of Token Skeletons, 12-Band Multiband Compression, Sidechain Ducking, Frozen KV Prefixes, and signal-processing intuition. | Everyone |
| [**Running & Working With Prism**](running-and-working-with-prism.md) | Complete operator runbook: install, `python3 -m prism` CLI, `FrozenPrefixSession` Python API, `prism.hub` Control Deck, `lab.knobs` leaderboards, `lab.fluid`, `lab.cpp_study`, and troubleshooting. | Operators & developers |
| [**Architecture Between Agents & MCP**](agents-and-mcp-architecture.md) | Core vs. Lab split, Blue-Team hardened local HTTP broker (`prism.hub`), `/prism` skill & adapters, cross-family swarm + `libticket` DAGs, and the **Planned** stdlib `prism-mcp` slim-profile & lazy-proxy architecture (`LEARN-03`, `LEARN-12`, `PRISM-003`). | Agent & tool integrators |
| [**Sealed-Programmable Linux (`SPL`) & Prism Integration**](SPL_INTEGRATION.md) | Companion dual-kernel execution plane (`prism-linux-test`): Kernel A (`spl-linux` 6.12.122 + `policy_seal` LSM + `BPF-LSM` Stopband + `sched_ext`), Kernel B (`spl-witness` `#![no_std]` Rust), 9-page `Live Prism` physical DRAM witness, `7/7` kill-switch probes, 4-tier `AGENTS.md`, `prism-package` Tier-3 sync, and 6-set parallel OSS verification. | Security, kernel & agent engineers |
| [**Semantic Mathematics & Practical Binning**](binning-and-mathematics.md) | Hyperlinked math (piecewise multiband curves, $\tanh$ soft-knee warmth, permutation-normalized Wiener–Khinchin FFT, 12-pole $R_{\text{rework}}$, ADSR/sidechain curves, KV-cache amortization, Shannon entropy & $P_4$) paired with day-to-day binning decisions. | Engineers & researchers |
| [**The Truecolor ASCII Fluid Generator**](ascii-fluid-generator.md) | Jos Stam 2D Navier–Stokes `FluidField`, shallow-water mixer tanks, Endoh melting source tokens, 4 scenes, 4/7/12-band switching, Note-09 pumping grooves, hotkeys, and how `lab/fluid.py` relates to `PRISM-001` & `PRISM-003`. | Visual & TUI engineers |
| [**Why C++20 & Complete Benchmarks**](cpp-and-benchmarks.md) | Why Prism's compression philosophy maps to Modern C++20 + zero-glue standalone `.wasm`, the Three-Space Laws (`BND` evaporation, UB visibility, zero-copy `std::span` batch seams), and verified benchmarks across Prism and 5 production native pilots. | Systems & performance engineers |
| [**Key Terms Glossary**](glossary.md) | Cross-linked reference dictionary for every Prism concept, formula symbol, mode name, and architecture term. | Reference |
| [**Sean's Hypotheses Ledger**](hypotheses-ledger.md) | Living, honest scorecard of every hypothesis explored (H-01..H-15) — what held, what broke or needed nuance, and open experiments to revisit (self-building `< 200`-word graphs, Latin/Kanji probes, Dialogue Key). | Research & reference |
| [**Defensive Primitives**](DEFENSIVE_PRIMITIVES.md) | Stage-1 AST defect scanner & White-Light 6-pair security refraction playbook (`prism/defects.py`, `prism/security_gate.py`). | Security & reviewers |
| [**Open Prompt & Trajectory Benchmarks**](open-prompt-and-trajectory-benchmarks.md) | Signal-Dense Prompt Linter (`prism.prompt_lint`), Rabbit-Hole Circuit Breaker (`prism.watchdog`), and Counterfactual Replay (`prism.replay`). | Agent engineers |
| [**LLM Triad Audit**](LLM_TRIAD_AUDIT.md) | Reproducible 21-repo LLM / Dataset / Eval structural triad audit (`prism.llm_anatomy`). | ML & eval engineers |
| [**Evolution & Skeptic Matrix (`v0 → vN`)**](PRISM_EVOLUTION_MATRIX.md) | Reproducible `v0 → vN` longitudinal matrix across git history, 2×2 Language Breadth × Skeptic Hardening factorial, and pipeline feature ablations (`lab/evolution_matrix.py`). | Engineering & benchmarks |
| [**Agent Driver Fingerprints (`PDN/1` · `FPR/1`)**](AGENT_FINGERPRINTS.md) | Prism Driver Notation (`PDN/1`) action language, SHA-256 hash-chained MCP black-box audit ledger (`prism/audit_ledger.py`), Tag-Team/Replay choice traces, and road-stratified behavioral fingerprints (`prism/fingerprints.py`). | Auditing & model evaluation |
| [**Roadmap & Open Tickets**](ROADMAP.md) | Canonical backlog: `PRISM-001`..`004`, Research Track (`PRISM-H11`..`H13`), and the C++20/WASM companion track. | Contributors & planners |

---

## Shipped (`v0.25.0`) vs. Planned Roadmap (At a Glance)

| Capability | Status | Exact Module / Ticket |
|---|---|---|
| AST `# guards: L...` fallback digest, canonical order-invariant `measure_model_shot_angle`, and **Prism Voir Dire** (`prism jury`: behavioral probes, `ENT`-free 11-pole orthogonal selection, with-the-grain spin seat matching — experimental) | **Shipped (`v0.25.0`)** | [`prism/skeleton.py`](../prism/skeleton.py), [`prism/jury.py`](../prism/jury.py), [`prism/helix.py`](../prism/helix.py), [`docs/release-0.25.0.md`](release-0.25.0.md) |
| Cross-file `file::sym@Lstart` AST call edges, `prism_hydrate` `expand_symbol=True` + `line_numbers=True` + `resolved_path` echo, zero-swallow packets, and SPL proxy/verdict security hardening | **Shipped (`v0.23.0–v0.24.0`)** | [`prism/mcp_server.py`](../prism/mcp_server.py), [`prism/spl_agent.py`](../prism/spl_agent.py), [`prism/helix_spl.py`](../prism/helix_spl.py), [`docs/release-0.24.0.md`](release-0.24.0.md) |
| Libc-only C++20 native engine + 0-import standalone `.wasm` (`4.98×–11.09×` speedup), 100% pure-Python stdlib fallback (`PRISM_DISABLE_NATIVE=1`), and Tier B PyPI wheels (`dependencies = []`) | **Shipped (`v0.22.0`)** | [`native/`](../native/), [`prism/_native_loader.py`](../prism/_native_loader.py), [`docs/release-0.22.0.md`](release-0.22.0.md), [`docs/cpp-and-benchmarks.md`](cpp-and-benchmarks.md) |
| Exact-rational `.ac` evidence, multi-domain parsing (`parse_domains`), 6-language codegen (`prism ac codegen`), capped Height-2 Glue planner (`step`, `traps`, `probe_boundaries`, `scaffold`, `21b`–`21j`), and 17 advisory Python AST boundary checks | **Shipped (`v0.21.0`)** | [`prism/ac/`](../prism/ac/), [`prism/glue/`](../prism/glue/), [`prism/defects.py`](../prism/defects.py), [`docs/release-0.21.0.md`](release-0.21.0.md) |
| Density-Paged Suspect Prime Engine & IUPAC Periodic Atomic Table compression (`P = (D << 8) \| L`, `D=0` = 54 primes `H..Xe`, unlabeled composite formulas, scale-jumping condense/fission, Baillie-PSW & Brent-Pollard rho) | **Shipped (`v0.17.0`)** | [`prism/primes.py`](../prism/primes.py), [`docs/WHITEPAPER.md`](WHITEPAPER.md) |
| Acoustic-Focused Thermodynamic Contention Furnace (`prism furnace`: 8-opcode VM, Gor'kov focusing, Bjorklund `CLASH`, Wien radiation, Feynman–Smoluchowski ratchet, Pfann zone refine, Gibbs quench) | **Shipped (`v0.16.0`)** | [`prism/furnace.py`](../prism/furnace.py) |
| Protein Fluorescence Tagging, directional FRET Molecular Ruler & Householder-QR NNLS Flow Cytometry (`prism fluor`) | **Shipped (`v0.15.0`)** | [`prism/fluor.py`](../prism/fluor.py) |
| Unified Coupled-Field Resonance (`prism field`: cyclic Jacobi eigensolver, Kuramoto phase-sync) & shared atomic FD-pinned FIFO-safe walker | **Shipped (`v0.14.0`)** | [`prism/resonance.py`](../prism/resonance.py), [`prism/_safe_io.py`](../prism/_safe_io.py) |
| Physical-Chemical & Signal-Processing Analyzers (`chem`, `topo`, `thermo`, `isomers`, `kinetics`, `stoich`, `psycho`) | **Shipped (`v0.6.0–v0.13.0`)** | [`prism/func_chem.py`](../prism/func_chem.py), [`prism/harmonics.py`](../prism/harmonics.py), [`prism/thermo.py`](../prism/thermo.py), [`prism/isomers.py`](../prism/isomers.py), [`prism/kinetics.py`](../prism/kinetics.py), [`prism/stoich.py`](../prism/stoich.py), [`prism/psycho.py`](../prism/psycho.py) |
| Crystallized Crystal Center + Hydrated Peripherals architecture (`-21k` net runtime LOC; `skeleton.py` `16×`, `defects.py` `13.2×`, `tag_team.py` `3.66×` smaller; `0` cycles; `891/891` pytest green) | **Shipped (`main`)** | [`prism/_lang_common.py`](../prism/_lang_common.py), [`prism/_numeric.py`](../prism/_numeric.py), [`prism/lang_builtin.py`](../prism/lang_builtin.py), [`prism/lang_registry.py`](../prism/lang_registry.py), [`prism/skeleton.pyi`](../prism/skeleton.pyi) |
| Zero-dependency polyglot skeletonizer (`8` core + `1,246` lightweight extractors / `5,901` suffixes, `0` import cycles via `prism/skeleton_types.py`) & `prism xray` CLI | **Shipped (`main`)** | [`prism/skeleton.py`](../prism/skeleton.py), [`prism/skeleton_types.py`](../prism/skeleton_types.py), [`prism/cli.py`](../prism/cli.py) |
| Pure-stdlib stdio MCP Server (`prism-mcp`), `security_gate.py`, 12-Band SE Multiband Rack & byte-locked `FrozenPrefixSession` | **Shipped (`v0.3.0`)** | [`prism/mcp_server.py`](../prism/mcp_server.py), [`prism/security_gate.py`](../prism/security_gate.py), [`prism/bands.py`](../prism/bands.py) |
| White-Light Security Refraction, modular Stage-1 AST defect scanner (`_defects_*`), causal bug timelapse & Reiss/McPherson DSP FX (`Mid/Side`, `Vocoder`, `Ring-Diff`) | **Shipped (`v0.3.0` / `main`)** | [`prism/defects.py`](../prism/defects.py), [`prism/timelapse.py`](../prism/timelapse.py), [`prism/dsp_fx.py`](../prism/dsp_fx.py) |
| Signal-Dense Prompt Linter, Rabbit-Hole Circuit Breaker Watchdog, Counterfactual Replay & proportional multi-file budgeting | **Shipped (`v0.3.0`)** | [`prism/prompt_lint.py`](../prism/prompt_lint.py), [`prism/watchdog.py`](../prism/watchdog.py), [`prism/replay.py`](../prism/replay.py) |
| Blue-Team hardened loopback HTTP Hub (`prism.hub`), Linux kernel extractors & modular 3-Model Tag-Team (`--runner triad`: `claude` + `gemini` + `codex` / GPT-6.3 Astra) | **Shipped (`main`)** | [`prism/hub.py`](../prism/hub.py), [`prism/lang_linux_kernel.py`](../prism/lang_linux_kernel.py), [`prism/tag_team.py`](../prism/tag_team.py) |
| Companion Sealed-Programmable Linux (`SPL`) dual-kernel sandbox, audited RO `/opt/prism-pkg` overlay (`72` crystallized files, `0/256` input files), 9-page `Live Prism` witness & `1,282+` ledger entries (`prism-linux-test`) | **Shipped (Companion Repo)** | [`docs/SPL_INTEGRATION.md`](SPL_INTEGRATION.md), [`docs/OSS_CONTRIBUTION_WORKFLOW.md`](OSS_CONTRIBUTION_WORKFLOW.md) |
| Typed algebraic ticket & governance pilots (`libticket`, `libagreement`), `v0 → vN` Evolution Matrix (`lab/evolution_matrix.py`), 4/7/12-band spectroscopy, soft-saturation envelopes, ASCII fluid lab, C++ 3-Space & 6-Domain $N \to P$ studies | **Shipped (`lab/`)** | [`lab/evolution_matrix.py`](../lab/evolution_matrix.py), [`lab/libticket.py`](../lab/libticket.py), [`lab/libagreement.py`](../lab/libagreement.py), [`lab/spectrum.py`](../lab/spectrum.py), [`lab/envelope.py`](../lab/envelope.py), [`lab/cpp_study.py`](../lab/cpp_study.py), [`lab/cross_domain_study.py`](../lab/cross_domain_study.py) |
| Universal 1,206-language pack merge (`feat/prism-mcp` Tier-117..244) | **Shipped (`main`)** | United at `829f756` (`0` cycles, `752/752` green) |
| Prism Driver Notation (`PDN/1`), SHA-256 black-box MCP audit ledger & road-stratified Agent Fingerprints (`prism fingerprint`) | **Shipped (`feat/driver-fingerprints`)** | [`prism/driver_lang.py`](../prism/driver_lang.py), [`prism/audit_ledger.py`](../prism/audit_ledger.py), [`prism/fingerprints.py`](../prism/fingerprints.py) |
| Zero-dep 2-pane broker monitor (`prism/monitor.py`), Reverse-Prism `POST /cue` + SSE `/events`, Anti-Rush tempo governor & Research Track (`PRISM-H11`..`H13`) | **Planned** | [`ROADMAP.md`](ROADMAP.md) (`PRISM-001`, `PRISM-003`, `PRISM-004`, `PRISM-H11`..`H13`) |

---

## Companion Repository Docs

- [**Repository Root README**](../README.md) — Quick-start summary and contribution policy.
- [**Research Lab Guide (`lab/README.md`)**](../lab/README.md) — Module-by-module index of experimental NumPy, WordNet, and governance tooling.
- [**Working Notes (`notes/00`–`14`)**](../notes/README.md) — Chronological research logs, honest negative results, and falsifiable proof sketches.
- [**Agent Skill Spec (`skills/prism/SKILL.md`)**](../skills/prism/SKILL.md) — Model-agnostic `/prism` operating instructions for Claude Code and Antigravity.
- [**Sealed-Programmable Linux (`SPL`) Integration (`docs/SPL_INTEGRATION.md`)**](SPL_INTEGRATION.md) — Companion dual-kernel execution sandbox (`prism-linux-test`) and `prism-package` Tier-3 flavor bridge.
