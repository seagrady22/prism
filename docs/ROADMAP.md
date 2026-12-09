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
  - Zero new mandatory runtime dependencies (pure Python stdlib + NumPy).

---

## `PRISM-002` — Rust (`tokio` + PTY) Node Broker Drop-In (`prism-hub-rs`)

- **Priority:** Medium (initial drop-in implemented; switchable via `--backend python|rust|auto` or `PRISM_BACKEND`)
- **Area:** Optional `hub-rs/` crate implementing the exact same HTTP/JSON contract as `prism/hub.py`
- **Why it matters:** Enables a single zero-venv static binary, native bidirectional PTY supervision (keeping interactive `claude` and `agy` sessions alive while injecting user answers mid-turn), and SSE/WebSocket streaming for both the ASCII Monitor and any future browser UI.
- **Current status:**
  - `hub-rs/` (`prism-hub-rs`) implements 1-to-1 HTTP/JSON contract parity (`/health`, `/status`, `/packet/<id>`, `/nodes`, `/dispatch`, `/duck`, `/asks`, `/answer`, `/hydrate`, `/complete`), native Python/Markdown skeleton + 12-band multiband/sidechain compression, SSE event streaming (`/events`), and bidirectional PTY supervision (`/dispatch` with `pty: true`, `/pty/<id>/input`, `/pty/<id>/output`).
  - Switch seamlessly via `--backend python|rust|auto`, `PRISM_BACKEND=...`, or `python3 -m prism.hub backend [--bench]`.
  - See [Python vs. Rust Backend Tradeoffs & Benchmarks](rust-vs-python-backend.md).
- **Done when:**
  - [x] Passes the exact same HTTP/JSON contract tests across both backends in `tests/test_hub_backends.py` (`/status`, `/packet/<id>`, `/nodes`, `/dispatch`, `/duck`, `/asks`, `/answer`, `/hydrate`, `/complete`).
  - [x] Supports bidirectional PTY message injection for open worker processes (tested end-to-end over HTTP + SSE).
  - [ ] Optional follow-up: multi-language Tree-sitter extractors (TS/JS/Rust/Go) and prebuilt GitHub Release binaries.

---

## `PRISM-003` — Bi-Directional Visual Cueing (`POST /cue` Reverse-Prism Protocol)

- **Priority:** High (bridges `PRISM-001` Monitor & interactive shaders directly back into `prism.hub` / `hub-rs` SSE + PTY)
- **Area:** `prism/hub.py`, `hub-rs/`, `prism/envelope.py`, `notes/08-synthesthesia-and-bidirectional-visual-cueing.md`
- **Why it matters:** Turns Prism visualizers (ASCII Monitor, HTML/Canvas Strata, or WebGL/OpenGL *Orbit Ink* shaders) from passive read-only dashboards into **playable bidirectional control surfaces**: when the human eye spots a flux spike or phase-coherent arc, clicking/selecting that bin cues the broker directly (`sidechain_duck`, `hydrate`, `spawn_node`, `eq_override`, live PTY input, or external OSC/webhook) with zero prose translation.
- **Done when:**
  - Both Python and Rust (`hub-rs`) brokers expose `POST /cue` accepting a typed `VisualCue` (`gesture`, `source_bins`, `event_ids`, `action`, `eq_override`) and broadcast cue telemetry over SSE `/events`.
  - `prism/spectrum.py` / `prism/envelope.py` exposes pairwise **phase-coherence edges** and **spectral-flux onset triggers** matching Note 08's forward primitives.
  - Contract tests verify clicking a phase-coherent pair spawns a compressed minimal node and clicking a flux spike triggers lossless sidechain hydration.
