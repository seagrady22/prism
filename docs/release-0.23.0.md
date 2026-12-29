# Prism 0.23.0

Prism 0.23.0 lands agent-ergonomics, MCP schema, SPL Helix, and telemetry upgrades driven directly by **3 waves of live multi-model testing** across Claude Sonnet 5.5, Gemini Neon, Gemini Helium, and Gemini Carbon in Regular, SPL Single Helix, and SPL Double Helix runs.

## Highlights

### 1. Zero-Swallow Budgeted Packets & AST-Scoped Call Edges (`prism/skeleton.py`, `prism/mcp_server.py`, `prism/dsp_fx.py`)
- Preserves private top-level helper definitions and all kept `[MODEL:addr]` skeleton entries without mid-file truncation (`71/71` visible vs. `49/71` in Wave 1) while respecting strict `budget_tokens` ceilings.
- Replaced lexical call-edge scanning in Python `prism_packet` graphs with AST-scoped `extract_ast_seam_edges`, cutting bogus lexical method collisions from `13` (`15.9%`) down to `0`.
- **Empirical lift (Waves 1 → 3 across 4 frontier models):** Core 13-symbol AST line-number accuracy jumped **`42.3% → 95.2%`** (`100.0%`, `0.00L` mean error on in-packet stubs), Claude T4 wall time dropped **`-76%`** (`82.5s → 19.7s`) with **`-92%`** cache reads, and Gemini Carbon moved from timeout (`0/2`) to clean completion (`-49%` input / `-54%` cache, `0` watchdog trips).

### 2. Guess-Proof `<1k`-Token MCP Server & Optional Line-Numbered Hydrate (`prism/mcp_server.py`)
- Added opt-in `line_numbers=True` (`L<n>: ` prefixes) on `prism_hydrate` while keeping default `line_numbers=False` lossless (total 7-tool `tools/list` schema remained strictly `< 1,000` tokens).
- Added self-healing parameter coercion (`lines: [[a, b]]`, `start_line`/`end_line`, `files`/`file_paths`, `None` normalization), 1-line parameter hints, and clear `allowed_roots` workspace errors (eliminating invalid-parameter retries on Gemini Carbon: `0/11 → 11/11`).

### 3. SPL Helix & Double-Helix Hardening (`prism/helix_spl.py`, `prism/spl_agent.py`, `prism/helix.py`)
- Prioritizes requested `code_paths` ahead of `.ac` files under the 32-file SPL mount cap, fails closed on empty workloads (`SPL_EMPTY_WORKLOAD`), and compiles Python in-memory via `read_bytes()` on read-only Landlock/9p mounts.
- Hardened `parse_agent_verdict` against unanchored prose hijacks, quoted pipes, Markdown code fences, and template echoes; added bounded `413` inbound drain on Linux `AF_UNIX`; blocked leaf symlinks in `VirtioSecretProxyRelay`; separated Double-Helix Strand A/B briefs; wired native `agy` dispatch into `prism helix --partner agy`.

### 4. Multi-Model Telemetry & Native Wheels (`prism/fingerprints.py`, `prism/watchdog.py`, `prism/_tag_team_runners.py`)
- Added native `agy` JSONL stream ingestion (`DSC`/`mcp_spill`/`mcp_prism_<tool>`), cutting fake `unknown` trips in `prism fingerprint scan` from `26` down to `0`.
- Shipped all 5 Tier B PyPI artifacts (`sdist`, `py3-none-any`, `macosx_11_0_arm64`, `manylinux_2_28_{x86_64,aarch64}`) with `dependencies = []` and 14/14 CI green.

## Known Scope & Limits
- Wave 3 surveys identified two remaining friction points: unqualified cross-file call edges (`main -> main`) and mid-function line slices lacking enclosing symbol bounds — addressed next in `v0.24.0`.
