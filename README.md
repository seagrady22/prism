<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/seagrady22/prism/main/assets/logo/out_2d/prism-logo-2d-wordmark.svg">
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/seagrady22/prism/main/assets/logo/out_2d/prism-logo-2d-wordmark-light.svg">
    <img alt="PRISM — Crystal Dispersion Logo" src="https://raw.githubusercontent.com/seagrady22/prism/main/assets/logo/out_2d/prism-logo-2d-wordmark.svg" width="560">
  </picture>
</p>

# Prism

**Give your coding agent the whole repo without paying for the whole repo.**

[![PyPI](https://img.shields.io/pypi/v/prism-tokens.svg)](https://pypi.org/project/prism-tokens/)
[![Website](https://img.shields.io/badge/Website-prismhz.dev-00E5FF.svg)](https://prismhz.dev)
[![Whitepaper](https://img.shields.io/badge/Whitepaper-v0.25.0-0969da.svg)](https://github.com/seagrady22/prism/blob/main/docs/WHITEPAPER.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/seagrady22/prism/blob/main/LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](https://github.com/seagrady22/prism/blob/main/pyproject.toml)
[![Zero Core Deps](https://img.shields.io/badge/Core-Pure%20Python%20Stdlib%20%2B%20Optional%20C%2B%2B20-2ea44f.svg)](https://github.com/seagrady22/prism/blob/main/tests/test_zero_deps.py)
[![MCP Schema](https://img.shields.io/badge/MCP%20Tools-7%20Tools%20%3C1k%20Tokens-6f42c1.svg)](https://github.com/seagrady22/prism/blob/main/prism/mcp_server.py)
[![SPL Execution](https://img.shields.io/badge/Companion-SPL%20Dual--Kernel%20Sandbox-orange.svg)](https://github.com/seagrady22/prism/blob/main/docs/SPL_INTEGRATION.md)
[![ORCID](https://img.shields.io/badge/ORCID-0009--0002--3117--3978-A6CE39.svg)](https://orcid.org/0009-0002-3117-3978)

Prism gives your agent 4-8x smaller code maps with 100% exact source hydration on demand (`prism_hydrate` preserves CRLF bytes verbatim; `hydrate_spans` returns exact LF-normalized line spans). The map leaves out function bodies — while preserving cross-file `file::sym@Lstart` call edges and `# guards: L...` early-return/fallback digests — and the agent fetches exact lines only when needed. It runs locally on CPU with **zero runtime dependencies** (`dependencies = []`), prebuilt libc-only **C++20 native wheels** on macOS ARM64 & Linux `manylinux_2_28` (`4.98×–11.09×` faster, plus a 0-import standalone `.wasm`), and a **100% pure-Python stdlib fallback** (`PRISM_DISABLE_NATIVE=1`). Every change is tested on Linux, macOS ARM64, and Windows across Python 3.10–3.15.

```bash
pip install prism-tokens                         # PyPI release (prebuilt native wheels + stdlib fallback)
uvx --from prism-tokens prism xray .             # try it without installing
```

On Windows, write `py -m pip` if `pip` is not found (Windows installs the pure-Python `py3-none-any` wheel cleanly). To install unreleased commits directly from GitHub: `pip install git+https://github.com/seagrady22/prism` (or `--force-reinstall` when refreshing an identical dev version).

Real output on [`allenai/dolma`](https://github.com/allenai/dolma) (commit `669f534`, trimmed):

```text
PRISM X-RAY · allenai_dolma (400 files · 5623.2 ms · zero external deps)
1. TOKEN COMPRESSION (LOSSLESS SKELETON)
   Raw tokens        : 486,445 (2,978 symbols across 400 files)
   Stub skeleton     : 102,761 tokens (4.73x compression · 78.9% boilerplate reducible)
   Multiband (12-bin): 79,966 tokens (6.08x compression)
   Lossless hydration: 100.0% exact line-span match verified
2. ARCHITECTURE & DEPENDENCY GRAPH
   Dependency cycles : 2 cycle(s) spanning 6 module(s)
     - [2 files] src/filters.rs <-> src/shard.rs | cut: src/filters.rs -> src/shard.rs
3. DETERMINISTIC CODE & AI-STACK SCARS (13 found: 0 critical, 13 high)
   [HIGH    ] pii_regex_unescaped_backspace @ python/dolma/taggers/pii.py:62
```

Expect seconds on CPU, depending on repo size: 5.6 s here (Apple M1 Max, default 400-file sample). An earlier release took 2.68 s on a 200-file sample. "Lossless" in the output refers to hydration; the map itself omits code.

**Connect your agent** (run from your repo):

```bash
# Claude Code
claude mcp add prism -- uvx --from prism-tokens prism-mcp --root "$(pwd)"
# Codex
codex mcp add prism -- uvx --from prism-tokens prism-mcp --root "$(pwd)"
# Cursor: prints JSON for .cursor/mcp.json
prism mcp-config --client cursor --root .
# VS Code with Copilot: prints JSON for .mcp.json
prism mcp-config --client vscode --root .
# Visual Studio: prints JSON for .vs\mcp.json in the solution folder
prism mcp-config --client visualstudio --root .
```

On Windows, PowerShell needs quotes around the dashes: `claude mcp add prism "--" uvx ...`. In cmd, also write `%CD%` for `$(pwd)`. Or run `prism mcp-config` and paste the line it prints, which works in both.

`uvx` looks for the newest version at every start, so the server needs a connection to start. To work without one, install Prism with `pip` and use what `prism mcp-config` prints.

To share three folders with one Prism server, repeat `--root` for each folder you want it to read.
The generator prints the configuration and leaves your settings unchanged. With no `--root`, it uses the current directory.

```bash
prism mcp-config --client codex --root ./app --root ./library --root "./test fixtures"
```

**What it saves after hydration**, on 8 of Prism's own Python modules:

| Prompt tokens | Raw files | Prism | Net saving |
|---|---:|---:|---:|
| Turn 1: code map | 107,607 | 12,909 | 88.0% (8.34x) |
| Turn 2: map + 5 functions hydrated (+4,057) | 107,607 | 16,966 | 84.2% (6.34x) |
| **Both turns, total input** | **215,214** | **29,875** | **86.1% (7.20x)** |

Tokens are estimated as characters / 4, and prompt-cache discounts are excluded. [Reproduce it](#python-api-and-benchmark). Savings shrink as the agent hydrates more, and small files gain little. Results also vary by language: in our [21-repo audit](https://github.com/seagrady22/prism/blob/main/docs/LLM_TRIAD_AUDIT.md), Python averaged 2.28x and C 8.23x.

**Beyond token counts — measured live multi-model accuracy & recall (`v0.23.0–v0.25.0`):**

| Live Multi-Model Experiment | Baseline / Prior Wave | Prism `v0.25.0` | Honest Scope & Notes |
|---|---|---|---|
| **5-Wave Packet Accuracy** (4 frontier models: Claude Sonnet 5.5, Gemini Neon, Helium, Carbon) | `42.3%` core 13-sym accuracy (Wave 1); raw Claude crashed `0/3` (`989k–1.37M` cache) | **`100.0%` (`31/31`)** core 13-sym, **`98.6%` (`69/70`)** expanded 39-sym; Claude `19.7s` (`-76%` wall, `-92%` cache) | Zero-swallow `[MODEL:addr]` + AST `file::sym@Lstart` + `expand_symbol=True` ([0.23](https://github.com/seagrady22/prism/blob/main/docs/release-0.23.0.md)–[0.24](https://github.com/seagrady22/prism/blob/main/docs/release-0.24.0.md)). |
| **AST `# guards: L...` Fallback Digest** (Wave 5, 3 models on `cli.py`) | `10.3%` (`3/29`) internal line accuracy | **`59.4%` (`19/32`, `5.8×`)**; **`97.0%` (`32/33`, `0.03L` err)** on guard-anchored lines | Helium hit `7/7 (0.00L)` (`9/10` excitement); Claude `-21.1%` input / `-59.5%` cache ([0.25.0](https://github.com/seagrady22/prism/blob/main/docs/release-0.25.0.md)). |
| **Prism Voir Dire With-the-Grain Spin** (57 live runs, unseen 3-file corpus, 21 verified defects) | `17/21` (`81.0%`, `0.810` F1) for `4× claude-sonnet-5-5-high + Spin`; `11/21` (`52.4%`) unforced | **`21/21` (`100.0%`, `0.933` F1, `0.473` Jaccard)** for 4-family high-effort with-the-grain spin | **Experimental (`N=1` corpus).** Dropping forced spin was **falsified**; see [`CLAIMS_AND_CHALLENGES.md`](https://github.com/seagrady22/prism/blob/main/docs/CLAIMS_AND_CHALLENGES.md) & [`WHITEPAPER.md`](https://github.com/seagrady22/prism/blob/main/docs/WHITEPAPER.md). |

---

## Core commands

| Command | What it does |
|---|---|
| `prism xray .` | Reports compression, dependency cycles, untested hubs, and risky code patterns. Add `--llm` for eval and dataset checks, `--json` for machines, or `--fail-on-critical` for CI. |
| `prism glue step request.json` | Run any capped Glue engine behind one Height-2 `RESOLVED`/`ASK`/`ESCALATE` envelope with an explicit Assumption Ledger. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) |
| `prism glue scaffold request.json --out-dir out/` | Generate standalone `RED_CALL_ADMIN` guard code, executable `pytest` suite, and AC → Requirements jump-branch map from `.ac` + traps. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) |
| `prism glue traps request.json` | Compile a static AC → Requirements Trap Registry lighting up every `RED_CALL_ADMIN` and `AMBER_HUMAN_WORKFLOW` jump branch before codegen. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) |
| `prism glue corroborate request.json` | Check whether witnesses can corroborate a reading. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) explains source assumptions. |
| `prism glue align request.json` | Align observations or request a separating measurement. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) explains adaptive joins. |
| `prism glue recursive request.json` | Find gaps that appear only when combining observations. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) explains selective recomputation. |
| `prism.glue.delegate()` (Python) | Try a local rule and delegate a measurement when it fails. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) includes open questions and peer discovery. |
| `prism glue bridge request.json` | Find a question another family can answer. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) shows how to handle missing evidence. |
| `prism glue adapt experiment.json` | Test a memory strategy against later observations. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) explains reuse across families. |
| `prism glue memory experiment.json` | Find out if a decision needs memory. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) also shows how to consult peer agents. |
| `prism glue refine experiment.json` | Find an example where equal item counts hide different outcomes, then ask which measurement fits. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) |
| `prism glue witness 1` | Find a shortest example that separates two interpretations of duration. [Glue guide](https://github.com/seagrady22/prism/blob/main/docs/glue.md) also plans questions for finite policy tables. |
| `prism jury {probe,select,persistence}` | **Prism Voir Dire (`v0.25.0`, experimental):** behavioral micro-probes, `ENT`-free 11-pole spectral agent fingerprints, competence/effort-gated `max det(G_S)` orthogonal jury selection, with-the-grain spin seat matching, and Monte Carlo permutation persistence tests. See [0.25.0 release notes](https://github.com/seagrady22/prism/blob/main/docs/release-0.25.0.md). |
| `prism ac audit <file.ac>` | Exact-rational symbolic discovery (`v0.21.0`): compiles 9 symbolic engines, proves 6 minimal-basis conservation classes, probes empty space (`prism ac run --explain` / `--verified-only`), diffs releases (`prism ac diff`), and synthesizes 6-language modules (`prism ac codegen`). See [0.21.0 release notes](https://github.com/seagrady22/prism/blob/main/docs/release-0.21.0.md). |
| `prism double-helix recurse .` | Self-healing & retrograde 4-agent `90°`-offset Double Helix + SPL with `.git`-free `t-1` causal cones and `.ac` conservation Lyapunov barriers. |
| `prism snapshot . --out ../checks` | Generates [contract unit tests and metest goals](https://github.com/seagrady22/prism/blob/main/docs/release-snapshots.md) from Python source. |
| `prism skeleton src/` | Prints a compact path-grouped code map (`## path` + `::symbol`). Add `--task "..."` to focus it, or `--blind` for address-only alpha-normalized auditing (`@F0`, `L1-L12`, `f0`, `v0`). |
| `prism phase-delta src/` | Measures Name-vs-Prime Phase Delta (`Δφ` in `0°–90°`), comparing each symbol's name prior against its blind alpha-normalized body to flag lying or drifted names (`--fail-on-lie`, `--json`). |
| `prism primes src/` | Density-Paged Suspect Prime Engine (`v0.17.0`, aliases: `periodic`, `atoms`, `suspect`): maps standalone concepts to 2-byte primes `P = (D << 8) \| L` and IUPAC Periodic Table elements (`D=0` = 54 primes → `H..Xe`) while compressing composites into unlabeled prime products & formulas (`9.17×` compact graph / `149.86×` source compression across `prism/`, 100% lossless round-trip). Also accepts `--equations "F=m*a; E=m*c^2"`. |
| `prism mcp --root .` | Starts the MCP server so your agent can map and hydrate code itself. |

Additional zero-dependency scientific CLI analyzers (`v0.6.0–v0.16.0`): `prism chem`, `prism topo`, `prism thermo`, `prism isomers`, `prism kinetics`, `prism stoich`, `prism psycho`, `prism field`, `prism fluor` (FRET/NNLS fluorescence cytometry), and `prism furnace` (Gor'kov acoustic focusing & contention ratchet VM). See the **[Technical Whitepaper (`docs/WHITEPAPER.md`)](https://github.com/seagrady22/prism/blob/main/docs/WHITEPAPER.md)** for full equations and verified benchmarks.

X-Ray findings come from deterministic heuristics. Treat them as leads to review, not confirmed bugs. The dependency graph reads Python, JavaScript/TypeScript, C/C++, Rust, and Swift, and most checks read Python only. The report names the languages it did not read.

### Language coverage

Measured from [`prism/skeleton.py`](https://github.com/seagrady22/prism/blob/main/prism/skeleton.py):

- **8 core structural extractors:** Python (stdlib `ast`), TypeScript/JavaScript, Rust, Go, Zig, C/C++/CUDA, SQL, and Markdown.
- **1,246 lightweight extractors:** mostly pattern-based, covering everything from Java and Kotlin to niche config and data formats. Expect shallower structure than the core eight.
- **5,901 recognized file suffixes** in total. That counts suffixes, not languages.

### MCP tools

All 7 tool schemas fit under 1,000 tokens, and [CI](https://github.com/seagrady22/prism/blob/main/.github/workflows/ci.yml) enforces that hard ceiling.

| MCP tool | What it gives your agent |
|---|---|
| `prism_skeleton` | Address-tagged code map (supports `blind=True` address-only mode); files of 400 tokens or fewer pass through unchanged |
| `prism_hydrate` | Exact source lines by `event_ids`, line ranges (`["10-45"]`), or constants; supports `line_numbers=True`, `expand_symbol=True`, mid-symbol warnings, and `resolved_path` echo |
| `prism_session` | Byte-frozen prompt prefix, with hydrated spans appended at the tail |
| `prism_packet` | Budget-capped task packet (5 modes + `blind=True`) with AST cross-file `file::sym@Lstart` edges and `# guards: L...` early-return/fallback digests |
| `prism_spectrum` | Token and risk profile, plus `audit="xray"`, `audit="llm"`, and `audit="phase_delta"` scanners |
| `prism_log` | Shorter `pytest`, compiler, `git diff`, and bash logs that keep the errors |
| `prism_binary` | Inspection of `.wasm`, `.dylib`, `.so`, and `.o` files |

### Lossless fallback for mixed files

[See the codec design, measured results and reproduction steps](https://github.com/seagrady22/prism/blob/main/docs/lossless-packing.md).

Use `prism_skeleton` with `{"paths":["app.py","notes.md"],"pack":"lossless"}` to combine ordinary identifiers and complete fallback text. The normal skeleton remains the default. The existing `fast` and `dense` modes still carry identifiers only.

- Each path in `fallback_files` has a complete copy of its decoded text inside `packed_ids`. Treat this string as private. Compression does not provide encryption.
- Fallback applies to files at or below `passthrough_below_tokens` (default 400), files with missing or ambiguous identifiers, and files where a name list would be as large as the text. Set the threshold to 0 to disable the small-file rule.
- Pass `path` and `packed_ids` to `prism_hydrate`. An indexed file returns the ordered identifiers. A fallback file returns its exact text in `spans[0].source`, including the final newline and original line endings. For a large fallback, specify `lines` or `allow_large: true`. A unique name or ordinal remains selectable with `event_ids`.
- The server verifies the allowed path, source digest and decoded contents before returning text. Keep the originals. The budget, file limits and blind-mode restrictions apply to all packed modes.

The stdlib functions `prism.id_codec.pack_fallback(pieces, optimize=True)` and `unpack_fallback(packet)` round-trip ordered strings, including empty strings. Length framing avoids reserved delimiters. `pack_files` and `unpack_files` handle mixed packets with per-path hashes. The new PF format is opt-in and the previous P1 packets remain readable.

### Reversible identifiers

Set `pack` on `prism_skeleton` to get a portable identifier index. The normal skeleton remains the default. The identifier-only modes index every name in each file, including small files. Omit task filters, band settings and blind mode. If the packet exceeds `max_tokens`, split the batch or raise the budget. Prism refuses partial packets.

1. Call `prism_skeleton` with `{"paths":["app.py","lib.py"],"pack":"dense"}` and keep the returned `packed_ids` string.
2. Pass that string and `"path":"app.py"` to `prism_hydrate` to list that file's identifiers. Use the canonical path from `files`.
3. Add `"event_ids":["::main"]` to fetch an exact name or `"event_ids":["@1"]` to fetch the first entry. Request at most 32 entries. For raw lines or constants use the usual unpacked call.

`fast` shares path and name prefixes, encodes numeric sequences and repeated lists, then tries DEFLATE. `dense` also tries LZMA on larger blocks. Prism chooses a representation by UTF-8 size including Base85 for compressed bytes. Model token counts depend on the tokenizer. The packet contains names, paths and source hashes. Treat it as private. Original files are required.

Hydration checks the allowed path, SHA-256 of the source bytes and ordered identifiers again. Changed sources, duplicate names and unknown selectors fail explicitly. The server never opens a path from the packet or autocorrects packed selectors. Packets work across server restarts.

For local indexes, `prism.id_codec.pack_ids(records, dense=True)` and `unpack_ids(packet)` round-trip ordered pairs of paths and identifier tuples. `decode_records(text)` reads the earlier text format. The MCP layer prepends each file's SHA-256 to its identifier tuple. Local archives can keep hashes in a separate manifest.

Cursor, VS Code with Copilot, Antigravity, Windsurf, and Claude Desktop use this JSON:

```json
{
  "mcpServers": {
    "prism": {
      "command": "uvx",
      "args": ["--from", "prism-tokens", "prism-mcp", "--root", "/path/to/your/repo"]
    }
  }
}
```

---

## Proof: Empirical Audit of 21 Flagship Open-Source AI Repos & 20 arXiv Papers

We ran `prism/llm_anatomy.py` across **`21` open LLM/Dataset/Eval repositories** (`OLMo`, `DeepSeek-V3/R1`, `Qwen2.5/3`, `Llama`, `Gemma`, `Mistral`, `llm.c`, `llama.cpp`, `dolma`, `datatrove`, `RedPajama`, `the-pile`, `starcoder2`, `lm-evaluation-harness`, `simple-evals`, `SWE-bench`, `LiveCodeBench`, `inspect_ai`, `evalplus`) + **`20` arXiv technical reports** (`820` PDF pages).

Full reproducible tables & commands: **[`docs/LLM_TRIAD_AUDIT.md`](https://github.com/seagrady22/prism/blob/main/docs/LLM_TRIAD_AUDIT.md)** · Verified upstream bug briefs: **[`docs/proof_points/UPSTREAM_BUG_BRIEFS.md`](https://github.com/seagrady22/prism/blob/main/docs/proof_points/UPSTREAM_BUG_BRIEFS.md)**

| Metric / Discovery | Measured Number | Concrete Evidence |
|---|---:|---|
| **Skeleton Compression, 100% Exact Hydration** (`876` files, `2.94M` raw tokens) | **`5.68×` stub / `7.86×` multiband** (`82.4%` reducible) | `0` disjoint span violations across `12,166` events; **`100.0%` exact lossless hydration**. Papers `21.11×`, YAML `13.37×`, C `8.23×`, CUDA `6.29×`, Rust `4.97×`, Python `2.28×`. |
| **`lm-evaluation-harness` Saturation** (`13,988` YAML tasks) | **`4,685` saturated (`33.49%`) vs. `74` frontier-resistant** | **`98.45%`** saturated-to-resistant ratio (`3,974` MMLU-family + `553` PIQA configs vs. `0` native `SWE-bench` / `LiveCodeBench`). |
| **Live Eval Grader Scars** (`6` eval harnesses) | **`91` verified scars** | Raw `eval(lhs)` on model output in `lm-evaluation-harness/lm_eval/tasks/longproc/metrics.py:178`; in-process `reliability_guard` `exec()` in `evalplus` & `cruxeval`; case-sensitive regex silently scoring `"no"` in `openai/simple-evals/browsecomp_eval.py:92`. |
| **Dataset Pipeline PII & Decontam Gaps** (`5` data repos) | **`0 / 5` cover all 6 core benchmarks; `5 / 5` miss secrets** | Non-raw `re.compile("(?i)\b...")` ASCII-backspace bug in `allenai/dolma/python/dolma/taggers/pii.py:62`; `datatrove` scrubs email+IP only & ships `3` synthetic-data scripts without provenance tracking. |
| **Architectural Cycles & Untested Hubs** (`6` repos) | **`15` cycles (`67` nodes), `57` untested hubs** | `inspect_ai`: `11` cycles (`54` nodes) + untested `scorer/_scorer.py` (deg `18`); `dolma`: Python + Rust cycles + `15` untested hubs; `OLMo`: `4`-node core cycle (`__init__ ↔ checkpoint ↔ model ↔ optim`). `datatrove` & `SWE-bench`: `0` cycles. |
| **Orthogonal Benchmark Voids** (`3,884` docs) | **`0 / 1,970` eval docs** | Complete eval blind spots on: stateful rollback/idempotency, accuracy-per-token Pareto, cross-file implicit-contract refactoring, multi-session drift/belief revision, and indirect prompt-injection confinement. |

---

## Prompt Linting, Trajectory Watchdog & Counterfactual Replay

Beyond static code compression and repo X-Ray, Prism includes a zero-dependency **live agent-control stack** (`prism.prompt_lint`, `prism.watchdog`, `prism.replay`) evaluated across **`82,745` public rows** (`SWE-bench Verified`, `SWE-smith`, `WildChat-1M`, `LMArena-140k` — see [`docs/open-prompt-and-trajectory-benchmarks.md`](https://github.com/seagrady22/prism/blob/main/docs/open-prompt-and-trajectory-benchmarks.md)) and **`32` live hermetic multi-model replay runs**:

```bash
# 1. Pre-flight prompt lint (4-part contract + Kolmogorov floor + prose-vocoder diff audit)
python3 -m prism.prompt_lint --file task.md --strict
python3 -m prism.prompt_lint --file task.md --diff landed.diff

# 2. Trajectory Watchdog (rabbit-hole circuit breaker + 6-line State-Packet Reset)
python3 -m prism.watchdog trajectory.json --max-turns 30 --max-stuck 2

# 3. Hermetic counterfactual prompt-token & budget replay (claude or agy backends)
python3 -m prism.replay --spec replay_spec.json --out-json results.json
```

On Windows, write `py` for `python3`.

<details>
<summary><b>Three safeguards and their measured effects</b></summary>

| Safeguard | Problem Caught in Live Replays | What Prism Enforces | Measured Effect |
|---|---|---|---|
| **1. Proportional Multi-File Nyquist Budgeting** (`prism.replay`) | Linear truncation (`rendered[:max_chars]`) below `1k` tokens (`>40×`) amputated tail files on a `5`-file (`42.4k`-tok) task, spiking fresh uncached input **`+56%`** above raw and bloating patch churn (`303` vs `257` LOC). | Water-filling per-file budget allocation guarantees every target file stays represented even under tight budgets; optimal Nyquist band sits at **`1,400–5,000` tok (`8×–30×`)**. | **`-52.7%` cache reads / `-50.2%` peak context** on a `34.3k`-tok monolith (`14.2×` map) and **`-21.1%` total input** on a `42.4k`-tok 5-file cluster at `100%` test parity. |
| **2. Watchdog Checkpoint Gate & State-Packet Reset** (`prism.watchdog`, `prism.replay`) | On `3,013` `SWE-smith` runs (`1.34B` tok), **`66.4%`** of compute burned on failures after resolve rate peaked at `11–20` turns; yet resetting an agent at Turn `10` *before its first edit* (`diff == 0`) discarded `81k` tokens of cold-read state and failed (`0` edits). | **`should_reset(has_diff=...)`** defers pure turn-cap resets during healthy zero-diff read phases (up to a `1.5×` hard ceiling), fires immediately once edits exist or stalls hit (`stuck >= 2` / `novelty < 22%`), strips placeholder tool steps from Line 2, and injects a balanced Prism skeleton into Stage 2. | **`-19.9%` cache reads**, **`-15.7%` total input**, and **`-12.1%` peak context** on live Stage-2 reset recovery (`178/178` tests passing). |
| **3. Signal-Dense Prompt Contract & Kolmogorov Floor** (`prism.prompt_lint`) | Omitting a single accounting boundary invariant caused **3 independent frontier models** to fail the exact same regression test (`177/178`); over-compressing a `5`-file spec into telegraphic `181`-tok shorthand triggered **`+472k` extra cache reads (`3,470×` penalty)** and `5` failures (`173/178`). | Scores all 4 slots (**Anchor**, **Passband**, **Boundary Invariants**, **De-Esser**), awards full boundary credit to **explicit positive *or* negative phrasing** (ablation proved boundary semantics, not the word `"Never"`, drives `178/178` compliance), and warns when `>=4`-file prompts dip below the `~190`-tok Kolmogorov floor. | **`178/178`** cross-family pass parity (fewest turns & lowest cache reads with explicit positive bounds) and **`100%` 70-day longitudinal test parity** when public interface Anchors are named. |

</details>

---

## Sealed Execution & Runtime Verification: Sealed-Programmable Linux (`SPL`)

Use [`prism spl refactor`](https://github.com/seagrady22/prism/blob/main/docs/spl-refactor.md)
to commit a temporary test set before editing and check each candidate in SPL.
When both the frozen and retained checks pass, Prism creates a local branch
containing only the product change and removes the temporary refs.

Prism compresses and scans code **before** an LLM sees it; our companion project **[Sealed-Programmable Linux (`SPL`)](https://github.com/seagrady22/sealed-programmable-linux)** runs untrusted repos, tests, and multi-agent patches **after** — inside airgapped dual-kernel ARM64 microVMs with **zero API keys inside guest RAM**.

- **Origin ("the real test of Prism"):** Built by compressing **54 pinned artifacts spanning 43 Linux flavors** (`1.92M -> 111.9k` lossless tokens, `17.18×`) over `prism-mcp`, falsifying 11 naive Kconfig gaps, and building one split-privilege flavor for `512 MiB–4 GiB` AI-agent microVMs.
- **Two-Kernel Architecture:** **Kernel A (`spl-linux`, Linux `6.12.122` LTS)** enforces `MODULES=n`, a `security/policy_seal` LSM, `BPF-LSM` credential Stopband, allowlisted `sched_ext`, Landlock ABI v3, `-nic none`, and one-way `seal=1`; **Kernel B (`spl-witness`, `112.6 KiB` `#![no_std]` safe Rust)** sits outside Linux to verify policy chains and physical DRAM snapshots (**Live Prism `SPL-LIVE-V2`**: `9` pinned kernel `.text` pages / `36 KiB` across `BP1`, jittered `BP_MID_ASYNC`, and `BP2`). Runs cross-platform on Linux (`x86_64` TCG / `aarch64` KVM experimental), macOS Apple Silicon (HVF), and WSL2.
- **Triad + 6-Set Parallel Proof & Audited `/opt/prism-pkg` Overlay:** Runs `6` concurrent airgapped ARM64 HVF VMs in **`1.0–3.8 s` wall**, mounts Prism's crystallized **72-file Core+Lenses overlay** (`3.2 MiB`, `0` `lang_tier*` bloat) read-only at `/opt/prism-pkg` under EL1 Landlock (spending **`0 / 256`** of a job's untrusted input-file budget on Prism), enforces **`7/7` kill-switch probes** (`43–62 ms` det+kill, `0.006–0.011 ms` secret-proxy revoke), and logs every run to a SHA-256 hash-chained forensic ledger (**`1,282+`** verified entries across **`312` OSS repos**, **`255/255`** consecutive shard passes). Paired with Prism's default **`--runner triad`** (Gemini + Claude + GPT-6.3 Astra), this pipeline has verified **`36` real upstream OSS fixes** (including `flet-dev/flet#7204`, `hls4ml#1682`, `geemap#2960`, `mealie#9507`, `ipython`, `trio`, `pipenv`, `panel`, `skypilot`, `bentoml`, `sqlfluff`, `keras`, `pdm`) — and fixed Prism & SPL defects themselves *with* SPL.

Full architecture, honest baseline trade-offs (`Image.fcbase` vs. `Image.spl`), `/opt/prism-pkg` overlay setup, and commands: **[`docs/SPL_INTEGRATION.md`](https://github.com/seagrady22/prism/blob/main/docs/SPL_INTEGRATION.md)**. Prism's external submission and hosted fork program has ended; see the historical archive in **[`docs/OSS_CONTRIBUTION_WORKFLOW.md`](https://github.com/seagrady22/prism/blob/main/docs/OSS_CONTRIBUTION_WORKFLOW.md)**.

---

## How Prism Works (Plain English)

```mermaid
flowchart LR
    A["Your Repo<br/>(code · config · docs)"] --> B["1. Low-Hz Skeletonizer<br/>(Pure Python Stdlib · CPU only)"]
    B --> C["2. 12-Band Spectral Mixer<br/>Platonic 4-Shell · 1D FFT ·<br/>Eidophone Graph Laplacian"]
    C --> D["3. Append-Only Spectral Session<br/>Low-Hz Map Stable ·<br/>1-Hop Callers Protected"]
    D --> E["Coding Agent / Model"]
    E -- "Requests exact event_ids" --> F["4. High-Hz Sparse Hydrator<br/>(100% Byte-Exact Source Lines)"]
    F --> E
```

1. **Low-Hz skeletons + sparse High-Hz hydration (`prism.skeleton`, `prism.bands`):** Prism separates code into 12 engineering bands (6 antipodal Major/Minor pairs) so interface seams (`TYPES`, `CONTRACT`, `UNIT`) stay sharp while repetitive scaffolding compresses hard. Exact implementation lines are pulled only as sparse impulses on demand.
2. **Three-dimensional frequency analysis (`prism.platonic_hz`, `prism.eidophone`, `prism.lambdaphone`):** Pure-stdlib 1D Radix-2 FFT on line complexity density, 2D Graph Laplacian Eidophone sweeps (`L_sym u_k = lambda_k u_k`) for natural subsystems and nodal bridges, and a 3D Regular Icosahedron 4-shell Platonic Harmonic Transform (`DC`, `Dipole`, `Quadrupole`, `Octupole/Nyquist`) over Prism's 12 chromatic bands.
3. **Architecture-agnostic transport (with optional Transformer cache adapter):** Because the Low-Hz skeleton stays byte-stable and High-Hz hydrated spans append strictly to the tail (`FrozenPrefixSession`, `prefix_intact=True`), Prism reduces raw bandwidth on *any* model — and as a bonus on today's Transformer APIs, avoids busting provider prefix caches.

### Python API and Benchmark

Run this from a clone of the repo to reproduce the savings table. Exact counts will move as those files change.

```python
from pathlib import Path
from prism import FrozenPrefixSession, extract_file_skeleton

names = ["cli", "mcp_server", "bands", "llm_anatomy", "autocomplete", "eidophone", "log_filter", "watchdog"]
sources = {f"prism/{n}.py": Path(f"prism/{n}.py").read_text(encoding="utf-8") for n in names}
events = [ev for path, src in sources.items() for ev in extract_file_skeleton(src, path)]

session = FrozenPrefixSession(events, sources)
t1 = session.turn_one()
t2 = session.append_delta(hydrate_ids=(
    "prism/cli.py::run_repo_xray", "prism/cli.py::render_mcp_config",
    "prism/cli.py::format_xray_report", "prism/cli.py::main",
    "prism/bands.py::multiband_compress_bands",
))
raw = sum(map(len, sources.values())) // 4
print(raw, t1.total_prompt_tokens, t2.total_prompt_tokens)
assert t2.prefix_intact
```

Older whole-repo and cache-cost measurements are in [Why C++ & Benchmarks](https://github.com/seagrady22/prism/blob/main/docs/cpp-and-benchmarks.md) and [Why Prism](https://github.com/seagrady22/prism/blob/main/docs/why-prism.md).

---

## Repository Layout: Clean Product Core vs. Research Lab

| Directory | Runtime Dependencies | What Lives Here |
|---|---|---|
| [`prism/`](https://github.com/seagrady22/prism/blob/main/prism/) | **None (Python 3.10+ stdlib only)** | Crystallized **Crystal Center + Hydrated Peripherals** production core (`v0.25.0`, `363` `.py` files = `119` core/ac/glue/jury/lens + `244` lazy `lang_tier*`, `0` import cycles): 6-file spine (`skeleton.py`, `skeleton_types.py`, `bands.py`, `_numeric.py`, `_safe_io.py`, `_lang_common.py`), native loader (`_native_loader.py` with `PRISM_DISABLE_NATIVE=1` fallback), verified Tier-A analyzers (`defects.py` + `_defects_*`, `mcp_server.py`, `security_gate.py`, `cli.py`, `hub.py`, `prompt_lint.py`, `watchdog.py`, `replay.py`, `helix.py`, `helix_spl.py`, `spl_agent.py`, `tag_team.py` + `_tag_team_*`, `fingerprints.py`, `ac/`, `log_filter.py`, `binary_xray.py`, `blind_prime.py`), experimental suites (`jury.py`, `glue/`, plus 12 Tier-C physics/chemistry/signal lenses), and lazy O(1) polyglot peripherals (`lang_builtin.py`, `lang_registry.py`, `skeleton.pyi`, `lang_tier*.py`). Enforced by [`tests/test_zero_deps.py`](https://github.com/seagrady22/prism/blob/main/tests/test_zero_deps.py). |
| [`native/`](https://github.com/seagrady22/prism/blob/main/native/) | **Optional libc-only C++20 / `.wasm`** | Single-source libc-only C++20 engine (`-fno-exceptions -fno-rtti -ffp-contract=off`, `4.98×–11.09×` speedup, `0` parity diffs vs. pure Python): Python 3.10–3.15 AST lexer/parser, single-pass defect/scar scanners, Python & polyglot skeletonizers, graph import scanners, Tarjan SCC, Householder+QL `eigh`, plus `1.43 MiB` 0-import standalone `.wasm`. Shipped prebuilt in Tier B PyPI wheels (`macosx_11_0_arm64`, `manylinux_2_28_{x86_64,aarch64}`). |
| [`scripts/`](https://github.com/seagrady22/prism/blob/main/scripts/) | Optional (`pypdf` for PDF ingest) | Open-access corpus crawlers & reproducible benchmark runners (`llm_corpus_ingest.py`, `run_llm_anatomy_audit.py`, `oss_corpus_crawler.py`). |
| [`docs/`](https://github.com/seagrady22/prism/blob/main/docs/) | — | [**Technical Whitepaper (`WHITEPAPER.md` `v0.25.0`)**](https://github.com/seagrady22/prism/blob/main/docs/WHITEPAPER.md) · [**Claims & Challenges (`CLAIMS_AND_CHALLENGES.md`)**](https://github.com/seagrady22/prism/blob/main/docs/CLAIMS_AND_CHALLENGES.md) · [**Full Docs Hub (`docs/README.md`)**](https://github.com/seagrady22/prism/blob/main/docs/README.md) · **Releases:** [`0.25.0`](https://github.com/seagrady22/prism/blob/main/docs/release-0.25.0.md) · [`0.24.0`](https://github.com/seagrady22/prism/blob/main/docs/release-0.24.0.md) · [`0.23.0`](https://github.com/seagrady22/prism/blob/main/docs/release-0.23.0.md) · [`0.22.0`](https://github.com/seagrady22/prism/blob/main/docs/release-0.22.0.md) · [`0.21.0`](https://github.com/seagrady22/prism/blob/main/docs/release-0.21.0.md) · [**SPL Dual-Kernel Integration (`SPL_INTEGRATION.md`)**](https://github.com/seagrady22/prism/blob/main/docs/SPL_INTEGRATION.md) · [Why C++20 & Benchmarks](https://github.com/seagrady22/prism/blob/main/docs/cpp-and-benchmarks.md) · [Past OSS Contributions](https://github.com/seagrady22/prism/blob/main/docs/OSS_CONTRIBUTION_WORKFLOW.md) · [`LLM_TRIAD_AUDIT.md`](https://github.com/seagrady22/prism/blob/main/docs/LLM_TRIAD_AUDIT.md) · [`ROADMAP.md`](https://github.com/seagrady22/prism/blob/main/docs/ROADMAP.md). |
| [`lab/`](https://github.com/seagrady22/prism/blob/main/lab/) | Optional (`pip install -e ".[lab]"`) | Experimental NumPy / WordNet research sandbox: FFT spectroscopy, soft-saturation envelopes, rework-risk knob simulator, ASCII fluid visualizer, C++ 3-Space & 6-Domain studies, `libticket`, `libagreement` ([`lab/README.md`](https://github.com/seagrady22/prism/blob/main/lab/README.md)). |
| [`notes/`](https://github.com/seagrady22/prism/blob/main/notes/) | — | Chronological engineering notes, honest negative results, and falsification experiments ([`notes/README.md`](https://github.com/seagrady22/prism/blob/main/notes/README.md)). |

---

## Extending Prism & Contributing

Prism is MIT-licensed and designed to be extended cleanly without external dependencies:

- **Add a language extractor:** Reuse shared span/mask helpers from [`prism/_lang_common.py`](https://github.com/seagrady22/prism/blob/main/prism/_lang_common.py), implement a disjoint `(start_line, end_line)` extractor returning `tuple[SkeletonEvent, ...]` with `100%` lossless hydration (see [`prism/lang_whitepaper.py`](https://github.com/seagrady22/prism/blob/main/prism/lang_whitepaper.py)), register it in [`prism/lang_registry.py`](https://github.com/seagrady22/prism/blob/main/prism/lang_registry.py), and keep [`prism/skeleton.pyi`](https://github.com/seagrady22/prism/blob/main/prism/skeleton.pyi) synced.
- **Add a deterministic Stage-1 scar scanner:** Add AST/precision-guarded checks under [`prism/defects.py`](https://github.com/seagrady22/prism/blob/main/prism/defects.py) (`prism/_defects_*.py`) or [`prism/llm_anatomy.py`](https://github.com/seagrady22/prism/blob/main/prism/llm_anatomy.py) with regression tests for both true positives and false-positive boundaries.
- **Add an eval/dataset benchmark plugin:** Hook `prism xray --llm --json` into GitHub Actions, `inspect_ai`, `lm-evaluation-harness`, `datatrove`, or `dolma` pipelines.
- **Received an earlier pull request?** See the historical archive in **[`docs/OSS_CONTRIBUTION_WORKFLOW.md`](https://github.com/seagrady22/prism/blob/main/docs/OSS_CONTRIBUTION_WORKFLOW.md)** (external submissions have ended).

```bash
# Run full test suite (including the zero-dependency guard)
git clone https://github.com/seagrady22/prism.git && cd prism
pip install -e ".[dev]"
pytest -q
```

Logo sources and usage are in the [brand kit](https://github.com/seagrady22/prism/blob/main/assets/logo/DESIGN_BRIEF.md).

All changes arrive via Pull Request from a fork with maintainer review (`@seagrady22`, [ORCID `0009-0002-3117-3978`](https://orcid.org/0009-0002-3117-3978)) and passing CI. See [**CONTRIBUTING.md**](https://github.com/seagrady22/prism/blob/main/CONTRIBUTING.md), [**CITATION.cff**](https://github.com/seagrady22/prism/blob/main/CITATION.cff), and [**LICENSE**](https://github.com/seagrady22/prism/blob/main/LICENSE).
