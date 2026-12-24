---
name: prism
description: "Cut coding-agent token spend 4-8x with lossless token skeletons, byte-exact source hydration, frozen-prefix KV-cache sessions, and budgeted packets via prism-mcp or CLI. Use when exploring repos, reading large files (>150 lines / >400 tokens), mapping >=3 files, or trimming noisy test/build logs."
license: MIT
compatibility: "Python 3.10+ (zero core dependencies). Works with Claude Code, Cursor, Codex, Antigravity, Windsurf, and any MCP or SKILL.md agent."
metadata:
  author: "Sean Grady"
  version: "0.21.0b11"
  homepage: "https://prismhz.dev"
  repository: "https://github.com/seagrady22/prism"
---

# Prism — Token Skeletons, Exact Hydration & Budgeted Packets

Give your coding agent 4-8x smaller code maps on CPU (zero dependencies, zero LLM calls) with 100% byte-exact source hydration on demand. Model-agnostic across Claude Code, Cursor, Codex, and Antigravity.

## 1. Primary Interface: `prism-mcp` (`mcp__prism__*`)

- **Prism vs. raw `Read`:**
  - **`> 150` lines (`> 400` tok) or `>= 3` files:** call `prism_skeleton` (`4,000`-tok cap; `> 10k`-tok `.md` -> headings TOC) or `prism_packet` first.
  - **`<= 400` tokens or pre-edit lines:** raw `Read` (auto-passthrough `<= 400` tok). Read `AGENTS.md` raw; always `prism_hydrate` or raw `Read` before editing `.tsx`/`.jsx`.
  - **Coverage:** 8 core extractors (Python, C/C++/CUDA, TS/JS/TSX, Rust, Go, Zig, SQL, Markdown) + 1,246 lightweight extractors across 5,901 file suffixes.
- **7 Read-Only MCP Tools (`< 1,000` tok schema):**
  - `prism_skeleton(paths, task?, sidechain_key_ids?, band_gains?, max_tokens=4000, passthrough_below_tokens=400)` — addressed map; supports `blind=True` and `pack="lossless"|"dense"|"fast"`.
  - `prism_hydrate(path, event_ids?, lines?, include_constants=false, allow_large=false)` — **mandatory before any edit**; verbatim spans, line ranges (`["10-45"]`), or constants.
  - `prism_session(op="start"|"delta"|"status"|"close", ...)` — byte-frozen Turn-1 KV-cache prefix with tail hydration deltas (`stale_files` tracked).
  - `prism_packet(paths, task, budget_tokens=4000, sidechain_key_ids?)` — task-ranked packet that protects call-graph neighbors.
  - `prism_spectrum(paths, audit?)` — token/risk profile plus `audit="xray"|"llm"|"phase_delta"`.
  - `prism_log(text?|path?, kind="auto", max_tokens=1200)` — compress pytest/compiler/diff/bash logs 10-40x (`python3 -m prism.log_filter`).
  - `prism_binary(path, k=6, top_n=5)` — inspect `.wasm`/`.dylib`/`.so`/`.o` lane entropy & composites.

## 2. Install & CLI Fallback (See `references/INSTALL_AND_MCP.md`)

- **Install:** `pip install git+https://github.com/seagrady22/prism.git` (or `uvx --from prism-tokens prism-mcp --root .` once published on PyPI).
- **CLI fallback:** `prism <files> [--task "..."] [--blind]`, or `PYTHONPATH="$PRISM_ROOT" python3 -m prism <files>` (PowerShell: `$env:PYTHONPATH = $env:PRISM_ROOT; py -m prism <files>`).

## 3. Security & Confinement

- `prism-mcp` confines `realpath` to `--root` / `PRISM_ALLOWED_ROOTS` (`os.pathsep`: `:` POSIX, `;` Windows) and refuses `.env`, `.env.*` (except `.env.example`), `.claude/projects`, `.claude.json`, `.secrets*`, keys/certs (`*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_*`), SQLite DBs (`*.db*`, `*.sqlite*`), and tabular/doc files (`*.xlsx`, `*.xlsm`, `*.xls`, `*.csv`, `*.tsv`, `*.pdf`, `*.parquet`, `*.docx`, `*.doc`) so downstream PII gates (e.g. `bin/peek.py`) hold.
