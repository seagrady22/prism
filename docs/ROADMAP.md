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
