# Prism Roadmap & Open Tickets

Community-ready engineering tickets for Prism Hub and the core token-spectroscopy engine. Every ticket is self-contained with an explicit **Done when** check so any contributor or agent can pick it up cold.

---

## `PRISM-001` — 2-Pane Split Screen & Live ASCII Monitoring UI (`prism.hub monitor`)

- **Priority:** High (flagship OSS developer experience)
- **Area:** `prism/hub.py`, new `prism/monitor.py` (stdlib-only ANSI/ASCII renderer, zero external TUI deps required)
- **Why it matters:** A 4-pane tmux grid crowds smaller laptop screens and forces users to read raw text status dumps. A crisp **2-pane split screen** — **Left:** interactive `prism>` Control Deck / active agent terminal, **Right:** a live, zero-dependency **ASCII Monitoring UI** — makes Prism immediately compelling to the open-source community on first run.
- **Scope:**
  1. Add `--layout 2pane` (and consider making it the default) to `python3 -m prism.hub hyper`:
     - **Pane 0 (Left):** Local Node Broker + interactive `prism>` Control Deck (with quick-switch or live pane output).
     - **Pane 1 (Right):** `python3 -m prism.hub monitor --port <port>` — flicker-free ANSI/ASCII dashboard refreshing from `GET /status`.
  2. ASCII Monitor panels (80×24 minimum terminal size, pure Unicode/ASCII box drawing):
     - **12-Band Spectrum & Compression Meter:** live horizontal ASCII bar chart comparing raw tokens vs. multiband/sidechain compressed packet tokens (`raw -> pkt`, compression ratio `Nx`, and active sidechain key indicator).
     - **Node Graph & Lifetime Bars:** each node's status (`ready`, `running`, `waiting_input`, `done`, `error`), assigned harness (`claude`, `ag`, `ag-sdk`), 1-hop `links_to` edges, and token lifetime gauge (`<= 350k`).
     - **Open User Asks Banner:** high-visibility highlighted box at the top/bottom whenever any worker emits `ASK: <question>`, showing the exact `answer <ID> ...` command.
     - **Harness Health Strip:** green/amber/red indicators for `claude`, `agy`, `ag-sdk`, `tmux`.
  3. Graceful terminal resize handling (`shutil.get_terminal_size`) and alternate-screen cleanup on `Ctrl+C`.
- **Done when:**
  - `python3 -m prism.hub monitor --once` renders a deterministic, cleanly aligned ASCII frame (tested in `tests/test_monitor.py` at both 80×24 and 120×36).
  - `python3 -m prism.hub hyper --layout 2pane` launches a 2-pane Hyper/tmux split with mouse mode enabled and live broker telemetry updating cleanly without flicker.
  - Zero new mandatory runtime dependencies (pure Python stdlib).

---

## `PRISM-002` — Rust Node Broker (`prism-hub-rs`): archived

- **Status:** archived 2026-12-09. The `hub-rs/` crate is kept on branch `archive/hub-rs` (commit `7f6b608`) and is no longer on `main`.
- **Why:** it served the same open command route as the Python hub, so it doubled what had to be secured, and nothing yet needs a static binary or PTY supervision. Bring it back from that branch when something does, and only once it passes the Python hub's security tests (`tests/test_hub_security.py`).

---

## `PRISM-003` — Bi-Directional Visual Cueing (`POST /cue` Reverse-Prism Protocol)

- **Priority:** High (bridges `PRISM-001` Monitor & interactive shaders back into `prism.hub`)
- **Area:** `prism/hub.py`, `lab/envelope.py`, `notes/08-synthesthesia-and-bidirectional-visual-cueing.md`
- **Why it matters:** Turns Prism visualizers (ASCII Monitor, HTML/Canvas Strata, or WebGL/OpenGL *Orbit Ink* shaders) from passive read-only dashboards into **playable bidirectional control surfaces**: when the human eye spots a flux spike or phase-coherent arc, clicking/selecting that bin cues the broker directly (`sidechain_duck`, `hydrate`, `spawn_node`, `eq_override`, or external OSC/webhook) with zero prose translation.
- **Done when:**
  - The hub exposes `POST /cue` accepting a typed `VisualCue` (`gesture`, `source_bins`, `event_ids`, `action`, `eq_override`) and broadcasts cue telemetry over SSE `/events`.
  - `lab/spectrum.py` / `lab/envelope.py` exposes pairwise **phase-coherence edges** and **spectral-flux onset triggers** matching Note 08's forward primitives.
  - Contract tests verify clicking a phase-coherent pair spawns a compressed minimal node and clicking a flux spike triggers lossless sidechain hydration.

---

## `PRISM-004` — Adaptive Tempo & Anti-Rush Governor (`notes/09-improv-and-tempo.md`)

- **Priority:** Medium (research-to-product track in `lab/knobs.py` & `prism/hub.py`)
- **Area:** `lab/knobs.py`, `lab/spectrum.py`, `prism/hub.py`, `notes/09-improv-and-tempo.md`
- **Why it matters:** Pairs dynamic compression with rhythmic tempo regulation (`pocket` / `rushing` / `dragging`): when consecutive verification bars fail with rising error flux, cutting tempo in half and sidechain-ducking onto the failing trace prevents blind retry loops from burning more compute than they save.
- **Done when:**
  - `lab/knobs.py` computes a deterministic 3-state tempo readout (`pocket`, `rushing`, `dragging`) from `knobs.jsonl` streaks and surfaces it in `analyze` / `review`.
  - Replay benchmark over recorded sessions tests whether early anti-rush intervention reduces total compute units without reducing final mechanical gate pass rate.

---

## Research Track — Hypotheses `H-11`–`H-15` (Revisit With Sean)

Self-contained research tickets promoted from [**Sean's Hypotheses Ledger (`docs/hypotheses-ledger.md`)**](hypotheses-ledger.md). **Do not start autonomously — hold for a collaborative session with Sean.**

### `PRISM-H11` — Semantic-Buddy Inclusion & Unpaired Major/Minor Scaffolding (`H-11`)

- **Status:** Held — revisit with Sean
- **Priority:** Research / Domain-bootstrap bridge
- **Area:** `prism/bands.py`, `lab/knobs.py`, [`docs/hypotheses-ledger.md`](hypotheses-ledger.md#h-11--semantic-buddy-inclusion-replaces-dead-end-skip-rules)
- **Why it matters:** Treating small (`< 200`-line) or untested files as dead-end "skip" cases ignores overlapping semantic set membership. Surfacing unpaired Major/Minor buddies across `SE_MAJOR_MINOR_PAIRS` turns *"this doesn't work here"* into a concrete link-or-scaffold action.
- **Done when:** `lab.knobs risk` emits deterministic `missing_buddies` recommendations across `SE_MAJOR_MINOR_PAIRS` with unit tests in `lab/tests/test_knobs.py`, verified in a controlled domain-bootstrap A/B study.

### `PRISM-H12` — `< 200`-Word Self-Building Object Graph & Programming-vs-Problem Boundary Study (`H-12`)

- **Status:** Held — revisit with Sean (depends on `PRISM-H11`)
- **Priority:** Research
- **Area:** New `lab/` prototype, [`docs/hypotheses-ledger.md`](hypotheses-ledger.md#h-12--self-building--200-word-object-system-covers-the-programming-domain-not-the-problem-itself)
- **Why it matters:** Tests whether `< 200`-word typed semantic-buddy objects close autonomously over **computational semantics** while cleanly handing off grounded real-world problem questions to the human owner.
- **Done when:** Prototype reaches deterministic fixed-point closure on a bounded software module, passes mechanical verification, and separates autonomous computational closure from human-grounded questions.

### `PRISM-H13` — Latin & Japanese/Kanji Cross-Study Translation Probe (`EN ↔ Latin ↔ Kanji`, `H-13`)

- **Status:** First empirical pass completed ([Note 14](../notes/14-cross-domain-n-to-p-and-language-probe.md), `lab/cross_domain_study.py`); round-trip `JA/LA → EN → JA/LA` loss and Social-phase Dialogue Key (`H-15`) held for revisit with Sean.
- **Priority:** Research (cross-cutting probe across Assembly/C++ and all `H-14` science/social studies)
- **Area:** `lab/cross_domain_study.py`, `lab/spectrum.py`, [`docs/hypotheses-ledger.md`](hypotheses-ledger.md#h-13--latin--japanesekanji-assembly-and-c-expose-semantic-deltas-english-truncates)
- **Done when:** Reusable probe script compares character/morpheme-level spectra vs. BPE token spectra and measures round-trip translation loss across code and `H-14` domain records.

---

## Companion Track — Native C++20 & Standalone WASM (Shipped in `v0.22.0` / `v0.25.0`)

**Shipped:** Prism's libc-only C++20 native engine + `1.43 MiB` 0-import standalone `.wasm` (`native/`, `prism/_native_loader.py`) now ships prebuilt on PyPI (`prism-tokens`: `macosx_11_0_arm64`, `manylinux_2_28_{x86_64,aarch64}`, plus 100% pure-Python `py3-none-any` fallback via `PRISM_DISABLE_NATIVE=1`), delivering `4.98×–11.09×` unprofiled speedups with `0` parity diffs across Python 3.10–3.15 (`3,353` injected OOMs, `0` leaks). Prior research pilots (rates/unit conversion, shift/DST intervals, geofence indexing, batch AP matching, polyline thinning) and standalone algebraic ticket/governance libraries (`lab/libticket.py`, `lab/libagreement.py`) remain documented alongside the shipped engine in [**Why C++20 & Complete Benchmarks**](cpp-and-benchmarks.md) and [**Prism 0.22.0 Release Notes**](release-0.22.0.md).
