<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/out_2d/prism-logo-2d-wordmark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/logo/out_2d/prism-logo-2d-wordmark-light.svg">
    <img alt="PRISM — Crystal Dispersion Logo" src="assets/logo/out_2d/prism-logo-2d-wordmark.svg" width="560">
  </picture>
</p>

# Prism

**Zero-dependency, CPU-only code skeletonizer (`30+` languages), `<1k`-token MCP server, and 2-second codebase & LLM-stack X-Ray — 100% pure Python stdlib.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)
[![Zero Core Deps](https://img.shields.io/badge/Core-Pure%20Python%20Stdlib-2ea44f.svg)](tests/test_zero_deps.py)
[![Tests](https://img.shields.io/badge/Tests-420%20Passing-2ea44f.svg)](.github/workflows/ci.yml)
[![MCP Schema](https://img.shields.io/badge/MCP%20Tools-7%20Tools%20%3C1k%20Tokens-6f42c1.svg)](prism/mcp_server.py)
[![Brand Kit](https://img.shields.io/badge/Logo-2D%20SVG%20%2B%203D%20OBJ%2FViewer-00E5FF.svg)](assets/logo/DESIGN_BRIEF.md)

Prism solves three daily problems for developers and AI teams—locally on your CPU, in milliseconds, with **zero third-party runtime dependencies** and **zero LLM calls**:

1. **Cut LLM context bloat `4–8×` losslessly:** Compress repos across `30+` languages (Python, TS/JS, Rust, Go, Zig, C/C++, CUDA, Java, Kotlin, Scala, C#, Haskell, OCaml, Erlang, Clojure, Solidity, YAML, Markdown, LaTeX/PDF papers) into compact, address-tagged **Token Skeletons**, keep provider **KV prompt caches byte-frozen** across turns, and hydrate **exact line spans (`100%` lossless)** only when the model asks to edit.
2. **X-Ray any repo in 2 seconds (`prism xray .`):** Measure compression potential, detect **dependency cycles** (exact chain + single weakest edge to cut), pinpoint **load-bearing core files**, flag **untested high-coupling hubs**, and surface **non-atomic multi-writes & security policy scars**.
3. **Audit LLM training & evaluation stacks deterministically (`prism xray . --llm`):** Catch raw `eval()`/`exec()` on model outputs, bypassable in-process monkeypatch sandboxes, brittle regex graders, unseeded stochastic eval configs, YAML benchmark saturation, PII/secret regex gaps, and untracked synthetic-data loops.

---

## 60-Second Quick Start

### 1. Install (`pip` / `uv`, zero dependencies)

```bash
git clone https://github.com/seagrady22/prism.git
cd prism
pip install -e .
```

*(Want to try without cloning? Once published to PyPI: `pip install prism-tokens` or `uvx --from prism-tokens prism xray .`)*

### 2. Run a 2-Second X-Ray on Your Repo

```bash
# Token compression preview, dependency cycles, untested hubs, and code/LLM scars
prism xray .

# Force LLM eval/dataset scanners + machine-readable JSON or CI gate mode
prism xray . --llm --json
prism xray . --llm --fail-on-critical
```

Example real output on [`allenai/dolma`](https://github.com/allenai/dolma) (`2.6s`, zero deps, zero LLM calls):

```text
PRISM X-RAY · allenai_dolma (200 files · 2682.7 ms · zero external deps)
==============================================================================
1. TOKEN COMPRESSION (LOSSLESS SKELETON)
   Raw tokens        : 213,334 (1,687 symbols across 182 files)
   Stub skeleton     : 62,295 tokens (3.42x compression · 70.8% boilerplate reducible)
   Multiband (12-bin): 48,916 tokens (4.36x compression)
   Lossless hydration: 100.0% exact line-span match verified

2. ARCHITECTURE & DEPENDENCY GRAPH
   Dependency cycles : 2 cycle(s) spanning 6 module(s)
     - [4 files] python/dolma/__init__.py <-> ... <-> python/dolma/taggers/url.py | cut: __init__.py -> taggers/__init__.py
     - [2 files] src/filters.rs <-> src/shard.rs | cut: src/filters.rs -> src/shard.rs
   Untested hubs     : 10 high-coupling module(s) with 0 test reachability
     - python/dolma/warc/processor.py (deg 10), python/dolma/tokenizer/executor.py (deg 8)

3. DETERMINISTIC CODE & AI-STACK SCARS
   [HIGH] pii_regex_unescaped_backspace @ python/dolma/taggers/pii.py:62
          Non-raw string passed to re.compile() contains single-backslash '\b' (compiled as ASCII 0x08 backspace)
   [HIGH] unguarded_pii_or_secret_regex_gap @ python/dolma/taggers/pii.py:54
          PII/redaction scrubber covers email, ip_address, phone but misses ssn_gov_id, api_key_secret, credit_card
```

### 3. Connect Prism's `<1k`-Token MCP Server to Claude Code, Cursor, or Antigravity

Print your exact local config in one line:

```bash
prism mcp-config --root /path/to/your/repo
```

**Claude Code (one command):**
```bash
claude mcp add prism -- prism-mcp --root /path/to/your/repo
```

**Cursor (`.cursor/mcp.json`), Antigravity, Windsurf, or Claude Desktop:**
```json
{
  "mcpServers": {
    "prism": {
      "command": "prism-mcp",
      "args": ["--root", "/path/to/your/repo"]
    }
  }
}
```

All **7 MCP tools** fit in **`976` tokens total** (`tools/list` schema guard enforced in CI):

| MCP Tool | What It Gives Your Agent |
|---|---|
| `prism_skeleton` | Compact, address-tagged skeleton (`30+` languages); auto-passthrough for small `<=400`-token files |
| `prism_hydrate` | Exact `100%` lossless source lines by `event_ids`, line ranges (`["10-45"]`), or constants |
| `prism_session` | Byte-frozen KV-cache prefix session (`start` / `delta` / `status` / `close`) appending hydrated spans strictly to the tail |
| `prism_packet` | Budget-capped task packet with call-graph neighbor protection |
| `prism_spectrum` | Token/risk profile + deterministic **`audit="xray"`** and **`audit="llm"`** scar scanners |
| `prism_log` | Compress noisy `pytest` / compiler / `git diff` / bash logs `10–40×` while keeping exact tracebacks |
| `prism_binary` | Pure-stdlib Binary X-Ray for `.wasm`, `.dylib`, `.so`, `.o` |

---

## Proof: Empirical Audit of 21 Flagship Open-Source AI Repos & 20 arXiv Papers

To prove Prism on real-world production code (not toy fixtures), we ran `prism/llm_anatomy.py` across **`21` open LLM/Dataset/Eval repositories** (`OLMo`, `DeepSeek-V3/R1`, `Qwen2.5/3`, `Llama`, `Gemma`, `Mistral`, `llm.c`, `llama.cpp`, `dolma`, `datatrove`, `RedPajama`, `the-pile`, `starcoder2`, `lm-evaluation-harness`, `simple-evals`, `SWE-bench`, `LiveCodeBench`, `inspect_ai`, `evalplus`) + **`20` arXiv technical reports** (`820` PDF pages).

Full reproducible tables & commands: **[`docs/LLM_TRIAD_AUDIT.md`](docs/LLM_TRIAD_AUDIT.md)** · Verified upstream bug briefs: **[`docs/proof_points/UPSTREAM_BUG_BRIEFS.md`](docs/proof_points/UPSTREAM_BUG_BRIEFS.md)**

| Metric / Discovery | Measured Number | Concrete Evidence |
|---|---:|---|
| **Lossless Skeleton Compression** (`876` files, `2.94M` raw tokens) | **`5.68×` stub / `7.86×` multiband** (`82.4%` reducible) | `0` disjoint span violations across `12,166` events; **`100.0%` exact lossless hydration**. Papers `21.11×`, YAML `13.37×`, C `8.23×`, CUDA `6.29×`, Rust `4.97×`, Python `2.28×`. |
| **`lm-evaluation-harness` Saturation** (`13,988` YAML tasks) | **`4,685` saturated (`33.49%`) vs. `74` frontier-resistant** | **`98.45%`** saturated-to-resistant ratio (`3,974` MMLU-family + `553` PIQA configs vs. `0` native `SWE-bench` / `LiveCodeBench`). |
| **Live Eval Grader Scars** (`6` eval harnesses) | **`91` verified scars** | Raw `eval(lhs)` on model output in `lm-evaluation-harness/lm_eval/tasks/longproc/metrics.py:178`; in-process `reliability_guard` `exec()` in `evalplus` & `cruxeval`; case-sensitive regex silently scoring `"no"` in `openai/simple-evals/browsecomp_eval.py:92`. |
| **Dataset Pipeline PII & Decontam Gaps** (`5` data repos) | **`0 / 5` cover all 6 core benchmarks; `5 / 5` miss secrets** | Non-raw `re.compile("(?i)\b...")` ASCII-backspace bug in `allenai/dolma/python/dolma/taggers/pii.py:62`; `datatrove` scrubs email+IP only & ships `3` synthetic-data scripts without provenance tracking. |
| **Architectural Cycles & Untested Hubs** (`6` repos) | **`15` cycles (`67` nodes), `57` untested hubs** | `inspect_ai`: `11` cycles (`54` nodes) + untested `scorer/_scorer.py` (deg `18`); `dolma`: Python + Rust cycles + `15` untested hubs; `OLMo`: `4`-node core cycle (`__init__ ↔ checkpoint ↔ model ↔ optim`). `datatrove` & `SWE-bench`: `0` cycles. |
| **Orthogonal Benchmark Voids** (`3,884` docs) | **`0 / 1,970` eval docs** | Complete eval blind spots on: stateful rollback/idempotency, accuracy-per-token Pareto, cross-file implicit-contract refactoring, multi-session drift/belief revision, and indirect prompt-injection confinement. |

---

## Prompt Linting, Trajectory Watchdog & Counterfactual Replay

Beyond static code compression and repo X-Ray, Prism includes a zero-dependency **live agent-control stack** (`prism.prompt_lint`, `prism.watchdog`, `prism.replay`) calibrated across **`82,745` public rows** (`SWE-bench Verified`, `SWE-smith`, `WildChat-1M`, `LMArena-140k` — see [`docs/open-prompt-and-trajectory-benchmarks.md`](docs/open-prompt-and-trajectory-benchmarks.md)) and **`32` live hermetic multi-model replay runs**:

```bash
# 1. Pre-flight prompt lint (4-part contract + Kolmogorov floor + prose-vocoder diff audit)
python3 -m prism.prompt_lint --file task.md --strict
python3 -m prism.prompt_lint --file task.md --diff landed.diff

# 2. Trajectory Watchdog (rabbit-hole circuit breaker + 6-line State-Packet Reset)
python3 -m prism.watchdog trajectory.json --max-turns 30 --max-stuck 2

# 3. Hermetic counterfactual prompt-token & budget replay (claude or agy backends)
python3 -m prism.replay --spec replay_spec.json --out-json results.json
```

### Three Empirically Validated Safeguards

| Safeguard | Problem Caught in Live Replays | What Prism Enforces | Measured Effect |
|---|---|---|---|
| **1. Proportional Multi-File Nyquist Budgeting** (`prism.replay`) | Linear truncation (`rendered[:max_chars]`) below `1k` tokens (`>40×`) amputated tail files on a `5`-file (`42.4k`-tok) task, spiking fresh uncached input **`+56%`** above raw and bloating patch churn (`303` vs `257` LOC). | Water-filling per-file budget allocation guarantees every target file stays represented even under tight budgets; optimal Nyquist band sits at **`1,400–5,000` tok (`8×–30×`)**. | **`-52.7%` cache reads / `-50.2%` peak context** on a `34.3k`-tok monolith (`14.2×` map) and **`-21.1%` total input** on a `42.4k`-tok 5-file cluster at `100%` test parity. |
| **2. Watchdog Checkpoint Gate & State-Packet Reset** (`prism.watchdog`, `prism.replay`) | On `3,013` `SWE-smith` runs (`1.34B` tok), **`66.4%`** of compute burned on failures after resolve rate peaked at `11–20` turns; yet resetting an agent at Turn `10` *before its first edit* (`diff == 0`) discarded `81k` tokens of cold-read state and failed (`0` edits). | **`should_reset(has_diff=...)`** defers pure turn-cap resets during healthy zero-diff read phases (up to a `1.5×` hard ceiling), fires immediately once edits exist or stalls hit (`stuck >= 2` / `novelty < 22%`), strips placeholder tool steps from Line 2, and injects a balanced Prism skeleton into Stage 2. | **`-19.9%` cache reads**, **`-15.7%` total input**, and **`-12.1%` peak context** on live Stage-2 reset recovery (`178/178` tests passing). |
| **3. Signal-Dense Prompt Contract & Kolmogorov Floor** (`prism.prompt_lint`) | Omitting a single accounting boundary invariant caused **3 independent frontier models** to fail the exact same regression test (`177/178`); over-compressing a `5`-file spec into telegraphic `181`-tok shorthand triggered **`+472k` extra cache reads (`3,470×` penalty)** and `5` failures (`173/178`). | Scores all 4 slots (**Anchor**, **Passband**, **Boundary Invariants**, **De-Esser**), awards full boundary credit to **explicit positive *or* negative phrasing** (ablation proved boundary semantics, not the word `"Never"`, drives `178/178` compliance), and warns when `>=4`-file prompts dip below the `~190`-tok Kolmogorov floor. | **`178/178`** cross-family pass parity (fewest turns & lowest cache reads with explicit positive bounds) and **`100%` 70-day longitudinal test parity** when public interface Anchors are named. |

---

## How Prism Works (Plain English)

```mermaid
flowchart LR
    A["Your Repo<br/>(30+ languages · YAML · Docs)"] --> B["1. Zero-Dep Skeletonizer<br/>(Pure Python Stdlib · ms on CPU)"]
    B --> C["2. 12-Band Priority Mixer<br/>Keep Types/Contracts Crisp ·<br/>Compress Repetitive Boilerplate"]
    C --> D["3. Frozen-Prefix KV Session<br/>Turn-1 Bytes Locked ·<br/>1-Hop Callers Protected"]
    D --> E["Coding Agent / LLM"]
    E -- "Requests exact event_ids" --> F["4. Append-Only Exact Hydrator<br/>(100% Lossless Source Lines at Tail)"]
    F --> E
```

1. **Compact skeletons, never blind truncation:** Prism separates code into 12 engineering bands so small interface seams (`TYPES`, `CONTRACT`, `UNIT`) stay sharp while repetitive scaffolding and verbose docs compress hard.
2. **Byte-frozen prompt caches (`FrozenPrefixSession`):** Re-rendering context every turn busts provider KV caches (`1.25×` write vs. `0.10×` cached read). Prism freezes Turn-1 bytes and appends hydrated spans strictly to the tail (`prefix_intact=True`).
3. **Deterministic structural X-Ray (`prism.eidophone`, `prism.autocomplete`, `prism.llm_anatomy`):** Uses exact graph Laplacians + Tarjan strongly-connected components + AST/pattern scar scanners to surface real architectural risk in milliseconds with zero LLM calls.

### Python API Example

```python
from prism import FrozenPrefixSession, extract_file_skeleton, run_repo_xray

# 1. Run a 2-second architectural + compression + LLM-stack X-Ray
report = run_repo_xray(".", include_llm=True)
print(f"Compression: {report['compression']['stub_ratio']}x | Cycles: {report['architecture']['dependency_cycles']}")

# 2. Build a KV-cache-friendly multi-turn session
files = ["prism/skeleton.py", "prism/bands.py"]
sources = {p: open(p, encoding="utf-8").read() for p in files}
events = [ev for p, src in sources.items() for ev in extract_file_skeleton(src, p)]

session = FrozenPrefixSession(events, sources, sidechain_key_ids=("prism/skeleton.py::compress_skeleton",))
t1 = session.turn_one()
t2 = session.append_delta(hydrate_ids=("prism/bands.py::multiband_compress_bands",))
assert t2.prefix_intact is True
```

### Measured Self-Benchmark (Prism on Its Own Repo)

| Workflow Mode | Prompt Tokens | vs. Raw Files | Reduction |
|---|---:|---:|---:|
| Raw repo dump (44 `.py` + `.md` files) | `143,281` | `1.00×` | `0.0%` |
| Default Multiband Skeleton | `33,028` | **`4.34×`** | **`76.9%`** |
| Task-Filtered (`--task`) | `30,217` | **`4.74×`** | **`78.9%`** |
| Sidechain Focus + 1-Hop Call Guards | `18,400` | **`7.79×`** | **`87.2%`** |
| FrozenPrefix Turn 2 (+2 Hydrated Spans) | `19,016` *(617 new)* | **`7.53×`** | **`9.67×` cache win** |

---

## Repository Layout: Clean Product Core vs. Research Lab

| Directory | Runtime Dependencies | What Lives Here |
|---|---|---|
| [`prism/`](prism/) | **None (Python 3.10+ stdlib only)** | Production core: `cli.py`, `skeleton.py` + `skeleton_types.py` (`566` langs, `0` cycles), `bands.py`, `dsp_fx.py`, `mcp_server.py`, `security_gate.py`, `defects.py`, `timelapse.py`, `eidophone.py`, `autocomplete.py`, `llm_anatomy.py`, `adoption_planner.py`, `log_filter.py`, `binary_xray.py`, `hub.py`, `prompt_lint.py`, `watchdog.py`, `replay.py`. Enforced by [`tests/test_zero_deps.py`](tests/test_zero_deps.py). |
| [`scripts/`](scripts/) | Optional (`pypdf` for PDF ingest) | Open-access corpus crawlers & reproducible benchmark runners (`llm_corpus_ingest.py`, `run_llm_anatomy_audit.py`, `oss_corpus_crawler.py`). |
| [`docs/`](docs/) | — | [**Full Docs Hub (`docs/README.md`)**](docs/README.md): [Operator Runbook](docs/running-and-working-with-prism.md), [Math & Binning](docs/binning-and-mathematics.md), [Why C++ & Benchmarks](docs/cpp-and-benchmarks.md), [Hypotheses Ledger (`H-01`..`H-15`)](docs/hypotheses-ledger.md), [`DEFENSIVE_PRIMITIVES.md`](docs/DEFENSIVE_PRIMITIVES.md), [`LLM_TRIAD_AUDIT.md`](docs/LLM_TRIAD_AUDIT.md), [`open-prompt-and-trajectory-benchmarks.md`](docs/open-prompt-and-trajectory-benchmarks.md), [`how-prism-works.md`](docs/how-prism-works.md), [`ROADMAP.md`](docs/ROADMAP.md). |
| [`lab/`](lab/) | Optional (`pip install -e ".[lab]"`) | Experimental NumPy / WordNet research sandbox: FFT spectroscopy, soft-saturation envelopes, rework-risk knob simulator, ASCII fluid visualizer, C++ 3-Space & 6-Domain studies, `libticket`, `libagreement` ([`lab/README.md`](lab/README.md)). |
| [`notes/`](notes/) | — | Chronological engineering notes, honest negative results, and falsification experiments ([`notes/README.md`](notes/README.md)). |

---

## Extending Prism & Contributing

Prism is MIT-licensed and designed to be extended cleanly without external dependencies:

- **Add a language extractor:** Implement a disjoint `(start_line, end_line)` extractor returning `tuple[SkeletonEvent, ...]` with `100%` lossless hydration (see [`prism/lang_whitepaper.py`](prism/lang_whitepaper.py) as a clean template).
- **Add a deterministic Stage-1 scar scanner:** Return structured `{scar_type, severity, file, line, evidence, detail}` findings with AST/precision guards (see [`prism/llm_anatomy.py`](prism/llm_anatomy.py) and [`prism/autocomplete.py`](prism/autocomplete.py)).
- **Add an eval/dataset benchmark plugin:** Hook `prism xray --llm --json` into GitHub Actions, `inspect_ai`, `lm-evaluation-harness`, `datatrove`, or `dolma` pipelines.

```bash
# Run full test suite (core zero-dep guard + 420 tests)
pip install -e ".[dev]"
pytest -q
```

All changes arrive via Pull Request from a fork with maintainer review (`@seagrady22`) and passing CI. See [**CONTRIBUTING.md**](CONTRIBUTING.md) and [**LICENSE**](LICENSE).
