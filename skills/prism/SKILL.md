---
name: prism
description: "Pre-LLM token compression via prism-mcp (token skeletons, byte-exact hydration, frozen-prefix sessions, budgeted packets) across Claude Code and Antigravity. Activate for /prism, large files (>150L/>400 tok), docs/codebase/*.md, or multi-file packets."
---

# `/prism` — Token Skeletons, Exact Hydration & Budgeted Packets

Keep context lean across **Claude Code** and **Antigravity** (model-agnostic — never pin model version IDs).

## 1. Primary Interface: `prism-mcp` (`mcp__prism-mcp__*`)

- **Prism vs. raw `Read`:**
  - **`> 150` lines (`> 400` tok), `>= 3` files, or `docs/codebase/*.md`:** call `prism_skeleton` (`4,000`-tok default cap; `> 10k`-tok `.md` defaults to headings TOC) or `prism_packet` first.
  - **`<= 400` est. tokens or exact pre-edit lines:** raw `Read` directly (`prism_skeleton`/`prism_packet` also auto raw-passthrough `<= 400` tok).
  - **Process agreements & UI JSX:** read `AGENTS.md` raw by seat (never blind-skeletonize safety rules); always `prism_hydrate` or raw `Read` before editing `.tsx`/`.jsx` JSX.
  - **Keys / Formats:** Code (Python, C/C++, TS/JS/TSX, Rust, SQL), Process/Contract (`.md` rules/clauses), Ledger/Ops (`.jsonl`/`.json`/`.ledger` conservation + anomalies), Silicon (`prism_binary`).
- **7 Read-Only MCP Tools (`< 1,000` tok schema):**
  - `prism_skeleton(paths, task?, sidechain_key_ids?, band_gains?, max_tokens=4000, passthrough_below_tokens=400)` — addressed map; `<= 400` tok raw; multi-file shared-bus ducking; large `.md` (<= 2.5 MB) TOC.
  - `prism_hydrate(path, event_ids?, lines?, include_constants=false, allow_large=false)` — **mandatory before ANY edit**; exact spans, line ranges (`["10-45"]`), or constants (guards `> 3,000`-tok containers).
  - `prism_session(op="start"|"delta"|"status"|"close", ...)` — frozen-prefix session; `delta` returns `delta_text` + `stale_files`.
  - `prism_packet(paths, task, budget_tokens=4000, sidechain_key_ids?)` — task-ranked packet with shared-bus ducking & `omitted_event_ids`.
  - `prism_spectrum(paths)` — doc/context metrics (`BND%`, `H_lex`, `R`, ratio); never a code gate.
  - `prism_log(text?|path?, kind="auto", max_tokens=1200)` — compress pytest/compiler/diff/bash logs `10-40x` (CLI: `... 2>&1 | python3 -m prism.log_filter`).
  - `prism_binary(path, k=6, top_n=5)` — Binary Prism X-Ray (`.wasm`/`.dylib`/`.so`/`.o`): lane entropy & masked composites.
- **Zero `lab.knobs` ceremony:** never run `python -m lab.knobs` mid-ticket.

## 2. Fallback (Windows, Unregistered Hosts & Helper Agents)

- Use `Grep` + ranged `Read`, or CLI: `PYTHONPATH="$PRISM_ROOT" python3 -m prism <files> [--task "..."] [--key <event_id>]`.

## 3. Blue-Team Data & Architecture Boundaries

- **Confinement & deny-list:** `prism-mcp` confines `realpath` to `PRISM_ALLOWED_ROOTS` (`os.pathsep`: `:` POSIX, `;` Windows) or `--root`, and unconditionally refuses `.env`, `.env.*` (except `.env.example`), `.claude/projects`, `.claude.json`, `.secrets*`, keys/certs (`*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_*`), SQLite DBs (`*.db*`, `*.sqlite*`), and tabular/doc files (`*.xlsx`, `*.xlsm`, `*.xls`, `*.csv`, `*.tsv`, `*.pdf`, `*.parquet`, `*.docx`, `*.doc`) so `bin/peek.py` PII gates are never bypassed.
- **Harness split, One Home & Triad Default:** Antigravity reads committed repo files only (never `~/.claude/projects/**/*.jsonl`); consuming repos call `prism-mcp` or import external `PRISM_ROOT` — never vendor Prism; `python3 -m prism.tag_team run` defaults to **`--runner triad`** (Claude + Codex / GPT-6.3 Astra in parallel alongside the orchestrating agent) so Astra is never dropped on Tag-Teams or single-shard audits.
