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

- **Priority:** Medium (next architectural step after `PRISM-001`)
- **Area:** Optional `hub-rs/` crate implementing the exact same HTTP/JSON contract as `prism/hub.py`
- **Why it matters:** Enables a single zero-venv static binary, native bidirectional PTY supervision (keeping interactive `claude` and `agy` sessions alive while injecting user answers mid-turn), and SSE/WebSocket streaming for both the ASCII Monitor and any future browser UI.
- **Done when:**
  - Passes the exact same HTTP/JSON contract tests in `tests/test_hub.py` (`/status`, `/packet/<id>`, `/nodes`, `/dispatch`, `/duck`, `/asks`, `/answer`, `/hydrate`, `/complete`).
  - Supports bidirectional PTY message injection for open Claude and Antigravity worker processes.
