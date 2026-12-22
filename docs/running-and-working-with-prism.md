# Running & Working With Prism (Operator Runbook)

> **Navigation:** [Docs Hub](README.md) · [How Prism Works](how-prism-works.md) · [Agents & MCP](agents-and-mcp-architecture.md) · [Math & Binning](binning-and-mathematics.md) · [ASCII Fluid Lab](ascii-fluid-generator.md) · [Why C++ & Benchmarks](cpp-and-benchmarks.md) · [Glossary](glossary.md) · [Roadmap](ROADMAP.md)

This guide covers every shipped workflow in Prism today: installing cleanly, compressing repos on the CLI, driving byte-frozen KV-cache sessions in Python, orchestrating local agents through `prism.hub`, scoring sessions in `lab.knobs`, and running the visual and C++ diagnostic tools.

---

## 1. Installation & Dependency Tiers

Prism enforces a strict boundary between its **zero-dependency stdlib core (`prism/`)** and its **optional research lab (`lab/`)**, verified on every CI run by [`tests/test_zero_deps.py`](../tests/test_zero_deps.py).

```bash
git clone https://github.com/seagrady22/prism.git
cd prism
python3 -m venv .venv && source .venv/bin/activate

# Tier 1: Core product only (zero third-party runtime dependencies; Python 3.10+)
pip install -e ".[dev]"

# Tier 2: Core + Research Lab (adds NumPy for spectrum, envelopes, knobs, fluid, C++ study)
pip install -e ".[dev,lab]"

# Verify everything passes locally (108 tests across core + lab)
pytest -q tests lab/tests
```

On Windows, write `py` for `python3` everywhere in this guide, and activate the environment with `.venv\Scripts\activate`. In PowerShell, put a command whose lines end in `\` on one line.

| Tier | Package Extra | Runtime Dependencies | What You Get |
|---|---|---|---|
| **Core** | `pip install -e .` | **None** (Python 3.10+ stdlib only) | `prism.skeleton`, `prism.bands`, `prism.hub`, `python3 -m prism` |
| **Lab** | `pip install -e ".[lab]"` | `numpy` | `lab.spectrum`, `lab.envelope`, `lab.knobs`, `lab.fluid`, `lab.cpp_study` |
| **WordNet** | Optional research extras | `scipy`, `wn` | `lab.graph_basis`, `lab.wordnet_lab`, `lab.wordnet_duolingo`, `lab.grammar` |

---

## 2. Core CLI: Pre-LLM Token Skeletons (`python3 -m prism`)

The core CLI runs locally on CPU in milliseconds with zero LLM calls and zero external packages.

### Exact Syntax & Flags

```text
python3 -m prism [-h] [--task TASK] [--key KEY] [--focus FOCUS] [--warmth WARMTH] paths [paths ...]
```

| Flag | Default | Purpose |
|---|---|---|
| `paths` | *(required)* | One or more files or directories to walk and skeletonize. |
| `--task TEXT` | `None` | Natural-language task query used to rank relevant events to `[full]` (or `[contour]` when warmth is enabled). |
| `--key ID` | `[]` *(repeatable)* | Sidechain key `event_id` (e.g., `prism/skeleton.py::compress_skeleton`). Keeps the key `[full]` while ducking competing bands. |
| `--focus ID` | `[]` *(repeatable)* | Additional `event_id` pinned to `[full]` without triggering full sidechain ducking. |
| `--warmth FLOAT` | `0.0` | Soft-knee saturation warmth in `[0.0, 1.0]`. Values `> 0` enable the 4th tier **`[contour]`**, preserving verbatim guard/assertion/SQL-constraint/return lines inside medium-priority code instead of collapsing straight to one-line `[stub]`. |

### Supported File Extensions (Shipped Today)

Defined in [`prism/skeleton.py::SUPPORTED_SKELETON_SUFFIXES`](../prism/skeleton.py):

| Language | Extensions | Extraction Method |
|---|---|---|
| **Python** | `.py` | Stdlib `ast` (modules, classes, methods, functions, decorators, leading comments, top-level assignments) |
| **Markdown** | `.md`, `.markdown` | Heading tree (skips `#` lines inside fenced code blocks) |
| **LaTeX** | `.tex`, `.latex` | Sections + typed math/contract environments (`definition`, `theorem`, `lemma`, `proposition`, `corollary`, `axiom`, `equation`, `align`, `algorithm`) mapped directly onto `TYPES`/`CONTRACT`/`UNIT`/`PROCESS` |
| **TypeScript / JS** | `.ts`, `.tsx`, `.js`, `.jsx` | Anchored structural extractor (interfaces, types, classes, functions, arrow exports) |
| **Rust** | `.rs` | Anchored structural extractor (`struct`, `enum`, `trait`, `impl`, `fn`, `mod`) |
| **C / C++** | `.c`, `.h`, `.hpp`, `.hh`, `.cpp`, `.cc`, `.cxx` | Brace-depth structural extractor (`namespace`, `struct`, `class`, `enum`, `concept`, `using`, `typedef`, templates, functions, `extern "C"` ABI blocks; skips `//` and `/* ... */` comments) |
| **SQL** | `.sql` | DDL statement extractor (`CREATE TABLE`/`VIEW`/`INDEX`/`FUNCTION`/`TRIGGER`, `ALTER`, `CONSTRAINT`) |

> **Planned extensions:** Go, Java, Bash, YAML, TOML, JSON, `--max-tokens`, `--hydrate`, `--inspect`, and `--json` receipts are scheduled in **Wave 1** (`LEARN-02` and `LEARN-09` in [`ROADMAP.md`](ROADMAP.md)).

### Common CLI Recipes

```bash
# 1. Default 12-band multiband skeleton of a package
python3 -m prism prism/

# 2. Task-focused skeleton (promotes task-matching spans to [full])
python3 -m prism prism/ --task "sidechain ducking and frozen prefix"

# 3. Warm soft-knee skeleton preserving guard/assert/raise lines at [contour]
python3 -m prism prism/ --task "path confinement and bearer token" --warmth 0.55

# 4. Sidechain-duck everything around one failing function
python3 -m prism prism/ --key "prism/skeleton.py::compress_skeleton"

# 5. Compress a C++20 native library alongside its Python wrapper
python3 -m prism native/billing/include/ gex/billing.py --warmth 0.45
```

> **Note on CLI 1-hop neighbor wiring:** Today, 1-hop call-graph guard protection (`extract_call_edges` → `neighbor_ids`) is wired automatically inside `FrozenPrefixSession` and `lab/knobs.py`; wiring it into `python3 -m prism --key` and `prism.hub.build_minimal_node_packet()` is tracked in [`LEARN-01`](ROADMAP.md).

---

## 3. Python API: Byte-Frozen KV Caches & Lossless Hydration

For multi-turn agent loops, **never re-compress or re-sort Turn 1 on Turn 2** — doing so invalidates provider prompt KV caches (`0.10×` cached read vs. `1.25×` cache write). Instead, use [`FrozenPrefixSession`](../prism/skeleton.py):

```python
from pathlib import Path
from prism import (
    FrozenPrefixSession,
    extract_file_skeleton,
    hydrate_spans,
)

# 1. Extract polyglot events across your working slice
files = ["prism/skeleton.py", "prism/bands.py", "docs/how-prism-works.md"]
sources = {p: Path(p).read_text(encoding="utf-8") for p in files}
events = [ev for p, src in sources.items() for ev in extract_file_skeleton(src, p)]

# 2. Turn 1: lock the sidechain-ducked skeleton + automatic 1-hop call-graph guards
session = FrozenPrefixSession(
    events,
    sources,
    task="check multiband compression ceiling behavior",
    sidechain_key_ids=("prism/skeleton.py::compress_skeleton",),
    warmth=0.45,
)
t1 = session.turn_one()
print(
    f"Turn 1: {t1.total_prompt_tokens:,} tok "
    f"(prefix_sha256={t1.prefix_sha256[:12]})"
)

# 3. Turn 2: append deduplicated exact lossless line spans strictly to the tail
t2 = session.append_delta(
    hydrate_ids=("prism/bands.py::multiband_compress_bands",),
    delta_notes=("Re-verify ceiling invariant when ratio == 1.0",),
)
assert t2.prefix_intact  # Bytes 0..len(prefix) are guaranteed byte-identical!
print(
    f"Turn 2: +{t2.appended_delta_tokens:,} delta tok | "
    f"cache_win={t2.cache_savings_ratio:.2f}x"
)
```

### One-Off Lossless Span Hydration

If an agent sees `[CONTRACT:prism/bands.py::multiband_compress_bands L84-120]` in a skeleton and wants the exact original lines:

```python
spans = hydrate_spans(
    events,
    sources,
    event_ids=["prism/bands.py::multiband_compress_bands"],
)
for sp in spans:
    print(f"=== {sp.event_id} ({sp.file_path}:L{sp.start_line}-{sp.end_line}) ===")
    print(sp.source_text)  # 100% verbatim original source lines
```

---

## 4. Prism Hub: Local Broker & Control Deck (`python3 -m prism.hub`)

`prism.hub` is a pure-stdlib loopback HTTP broker (`127.0.0.1`) that manages minimal-context worker nodes, routes `ASK:` questions back to a single operator deck, and spawns side-by-side Hyper/tmux workspaces. See [Agents & MCP Architecture](agents-and-mcp-architecture.md) for the complete security model.

### CLI Subcommands

| Command | Purpose |
|---|---|
| `python3 -m prism.hub serve --repo . --port 7742` | Start the loopback broker and write the `0600` bearer token to `.prism_hub/hub-7742.token`. |
| `python3 -m prism.hub hyper --repo . --out .prism_hub/launch_hyper.sh` | Generate a Hyper/tmux launch script (Broker + Control Deck + Agent panes). |
| `python3 -m prism.hub hyper-monitor --repo . --scene mixer --pump bar_breathing --warmth 0.55` | Launch a dedicated Hyper window running the live ASCII Fluid Monitor alongside your Control Deck. |
| `python3 -m prism.hub deck --port 7742` | Attach an interactive `prism>` Control Deck shell to a running broker. |
| `python3 -m prism.hub status --port 7742` | Inspect registered nodes, compression ratios, harness health, and open asks. |
| `python3 -m prism.hub add <ID> "<title>" --files ... --agent claude --done-when "..."` | Register a minimal-context node and precompute its compressed packet. |
| `python3 -m prism.hub dispatch <ID> [--dry-run]` | Dispatch a node through its configured local adapter (`claude`, `codex`, `ag`, `ag-sdk`). |
| `python3 -m prism.hub ask <ID> "<question>"` | Post a worker question to the Hub inbox. |
| `python3 -m prism.hub answer <ID|ASK_ID> "<answer>"` | Answer a waiting worker from the single operator deck. |

### Quick Hub Session

```bash
# Terminal 1: Start the loopback broker
python3 -m prism.hub serve --repo . --port 7742

# Terminal 2: Register a minimal node and preview its compressed packet
python3 -m prism.hub add N1 "Audit multiband floor" \
  --port 7742 \
  --agent claude \
  --files prism/bands.py prism/skeleton.py \
  --focus prism/bands.py::multiband_compress_bands \
  --done-when "pytest tests/test_skeleton.py passes"

python3 -m prism.hub status --port 7742
python3 -m prism.hub dispatch N1 --port 7742 --dry-run
```

---

## 5. Research Lab Workflows (`lab/`)

Once you install `pip install -e ".[dev,lab]"`, four high-value tools unlock:

### A. Pre-Flight Rework-Risk Scoring (`lab.knobs risk`)

Before aggressively compressing a tricky slice, score its 12-pole rework risk $R_{\text{rework}}$ and compare all **5 rework presets** (`lean_pocket`, `seam_shield`, `warm_contour`, `decompressed_focus`, `surgical_duck`):

```bash
python3 -m lab.knobs risk --files prism/skeleton.py prism/bands.py prism/hub.py
```

Look for:
- **`risk_tier`**: `low` (safe to run `lean_pocket`), `elevated` (prefer `warm_contour` or `seam_shield`), or `high` (run `decompressed_focus` or `surgical_duck` around the exact symbol).
- **`mag_tru_deficit`**: warns when a slice of `>= 40` tokens has unusually low `MAG + TRU` (`< 0.055`), meaning thin boundary/assertion coverage where aggressive stubbing risks silent rework loops.

### B. Turn Telemetry, Mechanical Gates & Leaderboards (`lab.knobs`)

Prism logs session token economics and gate-verified rework outcomes to append-only JSONL logs (defaulting to `.prism_hub/telemetry/knobs.jsonl`):

```bash
# Score a turn with automatic preset selection & append to the central leaderboard
python3 -m lab.knobs turn \
  --session my-feature \
  --files prism/bands.py prism/skeleton.py \
  --task "verify band ceiling clamp" \
  --risk-preset auto \
  --log .prism_hub/telemetry/knobs.jsonl

# Record an exact-span hydration request
python3 -m lab.knobs hydrate \
  --session my-feature \
  --ids prism/bands.py::multiband_compress_bands \
  --log .prism_hub/telemetry/knobs.jsonl

# Record a mechanical verification gate (pytest / build / sanitizer)
python3 -m lab.knobs gate \
  --session my-feature \
  --name pytest \
  --passed \
  --log .prism_hub/telemetry/knobs.jsonl

# Inspect the cumulative leaderboard & OVER_COMP_TAX audit
python3 -m lab.knobs analyze --log .prism_hub/telemetry/knobs.jsonl
python3 -m lab.knobs review  --log .prism_hub/telemetry/knobs.jsonl
```

In this workspace, two central JSONL logs are maintained:
- `.prism_hub/telemetry/knobs.jsonl` — live sessions and pilot runs.
- `.prism_hub/telemetry/knobs_gex_replay.jsonl` — 7-day historical GEX `origin/main` replay (`207` tickets, `718` files).

### C. Live Truecolor ASCII Fluid Visualizer (`lab.fluid`)

```bash
# Interactive 12-band Navier-Stokes dispersion prism on your current repo
python3 -m lab.fluid --repo . --scene prism --bands 12

# Multiband mixer tanks with Note-09 rhythmic breathing + soft-knee warmth
python3 -m lab.fluid --repo . --scene mixer --pump bar_breathing --warmth 0.55

# Single deterministic snapshot (CI, piping, or non-TTY inspection)
python3 -m lab.fluid --repo . --scene prism --bands 12 --once --no-color
```

See [**The Truecolor ASCII Fluid Generator**](ascii-fluid-generator.md) for all scenes, physics, and interactive hotkeys.

### D. C++20 Three-Space Entropy & Binary Study (`lab.cpp_study`)

```bash
# Compile and compare all 8 Old vs. Modern C++20 pairs across Space 1 (C++), Space 2 (ASM), Space 3 (Mach-O/ELF)
python3 -m lab.cpp_study --opt both
```

See [**Why C++20 & Complete Benchmarks**](cpp-and-benchmarks.md) for the empirical findings.

---

## 6. Daily Operator Checklist (Best Practices)

1. **Always check `risk` on unfamiliar or high-branching modules** before turning compression to maximum (`lean_pocket`).
2. **Use `--warmth 0.45–0.55` on logic-dense code** so `[contour]` preserves `assert`, `raise`, boundary `if`, SQL `CONSTRAINT`, and `return` statements at a fraction of `[full]` cost.
3. **Never re-render Turn 1 inside an active multi-turn chat.** Use `FrozenPrefixSession` and append exact spans via `append_delta()`.
4. **Always pair compression with a real mechanical gate** (`pytest`, compiler flags, ASan/UBSan/TSan, diff parity). Prism's `R_rework` is advisory telemetry — mechanical gates are the ground truth.
5. **Keep secrets out of skeletons.** `prism.hub` blocks sensitive filenames (`.env`, `*.pem`, `*.key`, credentials files); until content-level redaction (`LEARN-05`) lands, never pass files containing inline tokens or PII into `python3 -m prism`.

---

## 7. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: No module named 'numpy'` | Running a `lab.*` module in a core-only environment. | Core (`python3 -m prism` and `prism.hub`) needs no NumPy. For `lab.*`, run `pip install -e ".[lab]"`. |
| Hub returns `401 Unauthorized` | Missing or stale bearer token header (`X-Prism-Token`). | Read the per-launch token from `.prism_hub/hub-<port>.token` (chmod `0600`) or use the `prism.hub` CLI subcommands, which load it automatically. |
| Hub returns `403 Forbidden` | Browser `Origin` header, non-loopback `Host`, path escape outside `--repo`, or sensitive filename (`.env`, `*.pem`). | Call `prism.hub` only from local loopback processes (`127.0.0.1` / `localhost`) with repo-relative, non-secret paths. |
| Hub rejects `cmd_override` with `400` | Arbitrary command execution over HTTP is intentionally banned by `tests/test_hub_security.py`. | Configure an explicit local `AgentAdapter` on the broker side rather than passing shell commands over HTTP. |
| Small file (`< 200` tokens) gets slightly larger with framing headers | Current `compress_skeleton` has no never-larger pass-through yet. | Skip skeletonization on single tiny files today; automatic `min_net_savings` never-larger pass-through is tracked in [`LEARN-02`](ROADMAP.md). |
| Windows PowerShell shows `→` as `ΓåÆ` when a command is piped or redirected | Prism writes UTF-8 on every platform; PowerShell reads it in the console's code page. | Run `[Console]::OutputEncoding = [Text.Encoding]::UTF8` first. |
| On Windows a worker fails with `... is a batch file, and cmd.exe would change this argument` | The tool starts through a batch file Prism does not recognise. npm, pnpm and yarn launchers work. | Install the tool's `.exe`, or install it with npm. |
| On Windows, `No module named 'prism'` after `uv tool install` | Prism's server was running. uv can't replace a program that runs there, and stops halfway. | Close your editor, then run `uv tool install --force git+https://github.com/seagrady22/prism`. |
| Terminal looks garbled after killing `lab.fluid` | Hard `SIGKILL` skipped alternate-screen restore. | Run `reset` or `printf '\033[0m\033[?25h\033[?1049l'`. Normal `q` or `Ctrl+C` restores cleanly. |
