# Prism Hub Backends: Python vs. Rust (`prism-hub-rs`)

Prism Hub ships with **two drop-in Node Broker backends** implementing the exact same local HTTP/JSON contract (`/health`, `/status`, `/packet/<id>`, `/nodes`, `/dispatch`, `/duck`, `/asks`, `/answer`, `/hydrate`, `/complete`):

1. **Python backend (`prism/hub.py`)** — zero-compile stdlib `ThreadingHTTPServer` + CPython `ast.parse` + NumPy.
2. **Rust backend (`hub-rs/` → `prism-hub-rs`)** — native `tokio` + `axum` + `portable-pty` static binary with native skeleton extraction, real-time SSE streaming (`/events`), and bidirectional PTY supervision.

Both backends are tested side-by-side against the same contract suite in [`tests/test_hub_backends.py`](../tests/test_hub_backends.py).

---

## Switching Between Backends

**Default policy (`auto`):** Prism Hub automatically chooses **Rust (`prism-hub-rs`)** whenever the compiled binary is present and **falls back cleanly to Python (`prism/hub.py`)** when running in a Python-only environment (e.g., fresh `pip install` or CI without Cargo).

You can override the backend at any time via CLI flag, environment variable, or Hyper launcher:

| How | Auto *(Default — Rust → Python fallback)* | Pin Rust | Pin Python |
|---|---|---|---|
| **CLI flag** | `python3 -m prism.hub serve` *(or `--backend auto`)* | `python3 -m prism.hub serve --backend rust` | `python3 -m prism.hub serve --backend python` |
| **Env var** | `PRISM_BACKEND=auto python3 -m prism.hub serve` | `PRISM_BACKEND=rust python3 -m prism.hub serve` | `PRISM_BACKEND=python python3 -m prism.hub serve` |
| **Hyper/tmux launcher** | `python3 -m prism.hub hyper --out .prism_hub/launch_hyper.sh` | `PRISM_BACKEND=rust .prism_hub/launch_hyper.sh` | `PRISM_BACKEND=python .prism_hub/launch_hyper.sh` |
| **Standalone (zero Python)** | — | `./hub-rs/target/release/prism-hub-rs serve --repo . --port 8765` | — |

### Inspect & Benchmark Backends Locally

```bash
# Build the Rust release binary (~3.1 MB stripped)
cargo build --release --manifest-path hub-rs/Cargo.toml

# Inspect available backends, binary path, and capabilities
python3 -m prism.hub backend

# Run a live side-by-side compression speed & parity benchmark on your repo
python3 -m prism.hub backend --bench --iterations 25
```

When connected to a running broker, `python3 -m prism.hub status` (or `status` / `backend` inside the `prism>` Control Deck) displays `[python]` or `[rust]` and its active capabilities.

---

## Measured Benchmarks (This Repo — 34 `.py`/`.md` Files, 223 Symbols, 76,443 Raw Tokens)

Measured locally on macOS (Apple Silicon, Python 3.15.1, `rustc 1.94.1 --release`):

| Metric | Python (`prism/hub.py`) | Rust (`prism-hub-rs`) | Delta |
|---|---:|---:|---:|
| **Full-repo skeleton + multiband + render** (34 files, 25 iters) | `55.77 ms` | **`5.07 ms`** | **`11.0×` faster** |
| **Events & raw tokens parity** | `223` / `76,443` | **`223` / `76,443`** | **Exact match (`0` diff)** |
| **Compressed tokens (compression ratio)** | `14,582` (`5.24×`) | `14,624` (`5.23×`) | `+0.29%` (stub spacing) |
| **Cold start to listening socket (warm OS cache min)** | `118.90 ms` | **`4.84 ms`** | **`24.6×` faster** |
| **Idle memory footprint (RSS)** | `37.70 MB` | **`3.36 MB`** | **`11.2×` smaller** |
| **Active memory footprint after 10 nodes + duck + hydrate** | `66.09 MB` | **`10.50 MB`** | **`6.3×` smaller** |
| **`POST /nodes` (5 files, HTTP round-trip)** | `22.48 ms` | **`2.81 ms`** | **`8.0×` faster** |
| **`POST /duck` (5 files, HTTP round-trip)** | `20.32 ms` | **`2.32 ms`** | **`8.8×` faster** |
| **`POST /hydrate` (exact lossless span)** | `19.02 ms` | **`2.10 ms`** | **`9.1×` faster** |
| **`GET /status` (steady-state)** | `0.76 ms` | **`0.49 ms`** | **`1.6×` faster** |
| **Standalone runtime footprint** | Python 3.10+ + `.venv` + NumPy | **`3.07 MB` static binary** | Zero Python runtime needed |

---

## Pros & Cons Comparison

### Python Backend (`prism/hub.py`)

**Pros**
- **Zero compile step & instant iteration:** Edit `prism/hub.py` or `prism/skeleton.py` and re-run immediately — no Rust toolchain or build step required for contributors.
- **Canonical Python AST fidelity (`ast.parse` / `ast.unparse`):** Uses CPython's own parser, guaranteeing exact handling of every Python grammar construct and returning cleanly on syntax-invalid Python files.
- **Direct in-process access to Prism's full library:** Shares memory directly with Layer 2–3 research modules (`prism.spectrum`, `prism.envelope`, `prism.graph_basis`, `prism.rationals`) and the optional `google-antigravity` Python SDK (`ag-sdk`).
- **Simple pure-Python distribution:** A single universal `pip install prism-tokens` wheel works on macOS, Linux, and Windows without a cross-compiled binary release matrix.

**Cons**
- **No native bidirectional PTY supervision:** `subprocess.run` is one-shot stdin/stdout. When a worker emits `ASK:`, the subprocess exits and must be re-dispatched with the human answer appended to its packet instead of continuing live mid-turn.
- **Polling-only status updates:** Uses stdlib `ThreadingHTTPServer` without async SSE/WebSocket push streams, so dashboards must poll `GET /status`.
- **Higher CPU, startup, and RAM overhead:** ~119 ms cold start, ~38–66 MB RSS, and ~8–11× slower compression latency — noticeable as repositories scale to hundreds or thousands of files.
- **Runtime environment dependency:** Requires a working Python 3.10+ environment and `numpy` installed on every machine running the broker.

### Rust Backend (`hub-rs/` → `prism-hub-rs`)

**Pros**
- **Native bidirectional PTY supervision (`portable-pty`):** Keeps interactive `claude`, `agy`, or custom CLI workers alive inside a real pseudo-terminal, detects `ASK: <question>` lines in real time while streaming logs, and injects answers straight into the open PTY stdin via `POST /answer` or `POST /pty/<id>/input`.
- **Real-time SSE event streaming (`GET /events`):** Broadcasts `node_added`, `node_ducked`, `ask_opened`, `ask_answered`, `pty_output`, `pty_input_injected`, and `pty_exited` over async `tokio` channels — ready for flicker-free TUI monitors (`PRISM-001`) and browser UIs.
- **8–25× faster & 6–11× lower memory:** ~4.8 ms startup, ~3.4–10.5 MB RSS, and ~5 ms full-repo skeletonization; scales effortlessly to large monorepos and concurrent workers.
- **Single 3.1 MB binary with zero runtime dependencies:** Runs cleanly without Python or `.venv`, and provides a natural foundation for multi-language Tree-sitter parsing (TypeScript, Rust, Go, C++) with parallel traversal.

**Cons**
- **Dual-codebase maintenance surface:** Compression rack constants, skeleton extraction, and HTTP routes exist in both Python and Rust. Contract drift is guarded against by parameterized cross-backend tests in [`tests/test_hub_backends.py`](../tests/test_hub_backends.py), but protocol changes still touch two languages.
- **Structural Python scanner vs. full CPython AST:** The zero-FFI Rust Python scanner handles triple-quoted strings, bracket continuations, multiline headers, decorators, and docstrings with exact event/raw-token parity on the Prism repo (`223/223` events), but it is not a full syntax validator — exotic Python syntax edge cases or malformed files can behave slightly differently than `ast.parse` (and stub signature spacing differs by ~0.3%). Adopting `tree-sitter-python` or `ruff_python_parser` in the future would close this gap at the cost of a slightly larger binary.
- **Compile & packaging overhead:** Building from source requires `rustc`/`cargo` (~20–30s cold release build), and distributing prebuilt binaries requires per-OS/per-arch CI artifacts.
- **No in-process Python scientific stack:** Layer 2–3 research modules (FFT spectroscopy, Graph Laplacian, WordNet) remain in Python, and `--agent ag-sdk` still shells out to Python.

---

## Recommendation: When to Use Which

| Use Case | Recommended Backend |
|---|---|
| Quick contributor onboarding / `pip`-only environment / hacking on Prism math | **`python`** (`--backend python`) |
| Daily multi-agent orchestration, live interactive PTY workers (`--pty`), SSE monitors, or large repos | **`rust`** (`--backend rust`) |
| Team scripts & Hyper/tmux launchers that should "just work" everywhere | **`auto`** (`--backend auto`, uses Rust when built and falls back cleanly to Python) |
