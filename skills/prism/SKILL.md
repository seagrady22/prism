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
  - **Languages:** Python, C/C++ (`.c`/`.cc`/`.cpp`/`.h`/`.hpp`), TS/JS (`.ts`/`.tsx`/`.js`/`.jsx`), Rust (`.rs`), SQL (`.sql`), Markdown (`.md`).
- **5 Read-Only MCP Tools:**
  - `prism_skeleton(paths, task?, sidechain_key_ids?, band_gains?, max_tokens=4000, passthrough_below_tokens=400)` — addressed map with sidechain ducking and auto raw-passthrough.
  - `prism_hydrate(path, event_ids, allow_large=false)` — **mandatory before ANY edit**; returns byte-exact raw spans (resolves C++ short names; guards `> 3,000`-tok containers by listing children). Never guess from `[stub]`/`[addr]`.
  - `prism_session(op="start"|"delta"|"status"|"close", ...)` — frozen-prefix session; `delta` returns `delta_text` only and flags `stale_files` after disk edits (re-start or `prism_hydrate` before editing).
  - `prism_packet(paths, task, budget_tokens=4000, sidechain_key_ids?)` — task-ranked multi-file briefing with `omitted_event_ids` (refuses budgets too small for 1 signature per file).
  - `prism_spectrum(paths)` — experimental doc/context metrics (`BND%`, `H_lex`, `R`, ratio); never a code gate.
- **Zero `lab.knobs` ceremony:** never run `python -m lab.knobs` mid-ticket.

## 2. Fallback (Windows, Unregistered Hosts & Helper Agents)

- Use `Grep` + ranged `Read`, or CLI: `PYTHONPATH="$PRISM_ROOT" python3 -m prism <files> [--task "..."] [--key <event_id>]`.

## 3. Blue-Team Data & Architecture Boundaries

- **Confinement & deny-list:** `prism-mcp` confines `realpath` to `PRISM_ALLOWED_ROOTS` (`os.pathsep`: `:` POSIX, `;` Windows) or `--root`, and unconditionally refuses `.env`, `.env.*` (except `.env.example`), `.claude/projects`, `.claude.json`, `.secrets*`, keys/certs (`*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_*`), SQLite DBs (`*.db*`, `*.sqlite*`), and tabular/doc files (`*.xlsx`, `*.xlsm`, `*.xls`, `*.csv`, `*.tsv`, `*.pdf`, `*.parquet`, `*.docx`, `*.doc`) so `bin/peek.py` PII gates are never bypassed.
- **Harness split & One Home:** Antigravity reads committed repo files only (never `~/.claude/projects/**/*.jsonl`); consuming repos call `prism-mcp` or import external `PRISM_ROOT` — never vendor Prism.
