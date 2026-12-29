# Prism 0.24.0

Prism 0.24.0 closes the remaining Wave-3 navigation blind spots with cross-file `file::sym@Lstart` call-edge qualification, task-aware callee promotion, mid-symbol boundary detection (`expand_symbol=True`) on `prism_hydrate`, and a pre-tag SPL security patch caught live during Wave-4 multi-model SPL Helix runs.

## Highlights

### 1. Cross-File `file::sym@Lstart` Call Edges & Task-Aware Callee Promotion (`prism/skeleton.py`, `prism/mcp_server.py`)
- Cross-file Python call edges in `prism_packet` now qualify remote callees as `file::sym@Lstart` (`36/36` AST-verified in Wave 4, `0` unqualified self-shadowing `main -> main`, `118/118` caller-body verified) while preserving `84/84` visible events (`0` swallowed, `3,943` tokens, 100% native == pure-Python byte parity).
- **Empirical lift (Wave 4 confirmation across 4 models):**
  - Core 13-symbol AST line accuracy reached **`100.0%` (`31/31`)** (up from `42.3%` in Wave 1, `85.4%` in Wave 2, `95.2%` in Wave 3).
  - Expanded 39-symbol definition-audited accuracy reached **`98.6%` (`69/70`, `67/67 = 100%` in-packet)**, with all 4 models scoring **8–9/10 excitement** and **5/5 clarity & helpfulness**.

### 2. `prism_hydrate` Symbol-Boundary Notice, `expand_symbol=True` & `resolved_path` Echo (`prism/mcp_server.py`)
- Echoes canonical `resolved_path` across `prism_hydrate`, `prism_skeleton`, and `prism_packet` so worktree/path mismatches surface on Call 1.
- Flags mid-symbol line slices with `truncated_mid_symbol: true` + `symbol_bounds`, and adds opt-in `expand_symbol=True` (bounded by `LARGE_CONTAINER_TOKENS` / `allow_large`, safe on Go/C++ out-of-line definitions; 7-tool MCP schema stays `< 1,000` tokens).
- Lifted Claude internal branch-line accuracy to **`27/27` (`100.0%`)** vs. `0/11` unnumbered (`excitement: 6 → 8/10`).

### 3. SPL Agent & Helix Security Hardening (`prism/spl_agent.py`, `prism/helix_spl.py`, `prism/tag_team.py`, `prism/fingerprints.py`)
- Blocks provider API key smuggling behind `DUMMY_KEY_PREFIX` and alphanumeric prefixes (`sk-ant-`, `sk-proj-`, `sk-admin-`, `ghp_`, `gho_`, `github_pat_`, `AKIA`) across environment variables, `dummy_key`, and all proxy headers.
- Fails closed on `motion="AC_GOALPOST_SHIFT"`, prose after `|`/`/` in `parse_agent_verdict`, `bool` frame versions, exhausted agent turns, non-regular/FIFO/symlink copy paths (`O_NONBLOCK` + `O_NOFOLLOW`), macOS APFS NFC/NFD case-insensitive `--pkg-lock` enclosure, and duplicate-partner `after_by_p` verdict tracking.
- Replaced `select.select` with `selectors.DefaultSelector` + `BlockingIOError` short-write/read loops and response `id` verification in `StreamProxyTransport`.
- Hardened read-only `helix --partner agy` briefs (embedded `branch`/`head_sha`, no-shell/no-plan-file sandbox rule, single-stage keep for small explicit `--paths` when `workers=1`) and added case-insensitive short-alias `mcp_prism_<tool>` ingestion.

### 4. Tier B Prebuilt PyPI Wheels
- Published all 5 Tier B artifacts (`sdist`, `py3-none-any`, `macosx_11_0_arm64`, `manylinux_2_28_{x86_64,aarch64}`) with `dependencies = []`.

## Known Scope & Limits
- Wave 4 surveys across 3 of 4 models independently surfaced one remaining packet gap: internal early-return / fallback / `except` guard lines inside large functions — addressed in `v0.25.0`.
