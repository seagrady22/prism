# Prism 0.26.1

Prism 0.26.1 is a zero-dependency hardening and agent-ergonomics release unifying the tagged `v0.26.0` Membrane/Scope/LWR foundation with top-down Acceptance Criteria navigation (`prism ac map`, `prism ac explain`, `--spotlight`), true AST import-graph Membrane detection, full-spectrum `.ac` / zero-`.ac` modulation hardening, and opt-in MCP `prism_ac` membrane & scope tooling — while keeping `dependencies = []`, `PARSER_CACHE_VERSION = "prism-skel-v407"`, and default 7-tool MCP `tools/list` wire cost strictly unchanged at `3,903 B = 975.75 < 1,000` tokens (CLM-02).

## Highlights

### 1. Pure-AST Membrane Detector & Fail-Closed Scope Hardening (`prism/membrane.py`)
- **True AST import-graph `fan_in`:** Replaced bag-of-words token overlap with exact `ast.Import` / `ast.ImportFrom` edge resolution (including relative `.` / `..` imports and lazy function-body imports), eliminating false word-collision inflation on large repositories.
- **Per-path class registry `(path, class_name)`:** Eliminated last-write-wins overwrites when multiple modules define classes with the same bare name (`a/base.py::Base` vs. `b/base.py::Base`), resolving bases via local file → explicit import (with 1-hop `__init__.py` re-export follow) → unique global fallback.
- **Generic / subscripted base classes:** Recursively unwraps `ast.Subscript.value` in `ClassDef.bases` so `class StrHandler(Handler[str]):` and `class Sub(pkg.Base[int, str]):` emit full `ancestors`, `@abstractmethod` `∂M` ABI contracts, and owning `E_M` exterior methods.
- **Top-level `async_func` focus & fail-closed `recommend_scope()`:** Includes `async def` symbols in automatic focus selection and requires wide signals to strictly outnumber surgical signals (`len(wide_signals) > len(surgical_signals)`), so surgical bugfixes mentioning deprecation warnings or refactors fail closed to `surgical`.
- **Fast, symlink-safe repository scan:** Fails closed (`FileNotFoundError`) on missing/non-directory roots, skips `.git`, `site`, `notes`, `assets`, and symlinks (`followlinks=False` + `is_relative_to(root)`), and uses demand-driven AST indexing (skeletonizing only ancestor/subclassed seam files) — cutting live scans of Prism's 400-file repo from `4.2 s` to `< 450 ms`.

### 2. Full-Spectrum `.ac` & Zero-`.ac` Modulation Hardening (`prism/spectrum_mod.py`)
- **Multi-domain `.ac` skeleton extraction:** Upgraded `extract_ac_skeleton()` to `prism.ac.parse_domains()` + `diagnose_ac()`, lifting live corpus parse coverage from `2/287` to `287/287 (100% mode=prism_ac)` under a strict UTF-8 `<= 900`-token (`<= 3,600`-byte) ceiling with `<= 120`-byte headers, collision-free domain labels, clause-order-independent atomic `(given, where) => expect` units, `split_source_lines()` U+2028/U+2029 parity, zero-duplication lazy preflight, and honest affected-domain omission footers.
- **Anti-copy & polarity guard hardening:** Scoped O(N) balanced inline-Markdown unwrapping (`<= 3` fixed-point passes, protecting backtick code spans) strictly to polarity and numbered-label detection, added O(N) `_strip_edge_nonword()` and word-bounded substring checks, and handled plain, quoted, parenthesized, Markdown-formatted, and em-dash numbered labels without false positives on numeric negations (`No 1.5%`, `No 1:1`, `No 3–5`, `No 30-day`).

### 3. Top-Down `.ac` Atlas, Plain-English Glossary & Opt-In MCP `prism_ac` (`prism/ac/atlas.py`, `prism/ac/doctor.py`, `prism/ac/cli.py`, `prism/mcp_server.py`)
- Added `prism ac map` (root-first Level 0 fleet summary `<= 350` tokens with `--bin`, `--expand`, `--spotlight`), `prism ac explain` (plain-English CONVEY glossary covering `14/14` doctor codes, `7/7` topologies, all 5 doctor postures, and 4-color lenses), and `--spotlight` compact summaries on `doctor` (`<= 120` tok) and `advise` (`<= 150` tok).
- Fixed `Fraction` JSON serialization in `diagnose_ac()` and enforced positive integer `probe_limit >= 1` consistently across Python API, CLI, and MCP.
- Extended opt-in `prism_ac` (`enable_ac_tool=True`) with root-confined, symlink-safe `op="membrane"`, `op="map"`, `op="explain"`, `op="stamp"`, and `op="modulate_prompt"` (with `scope`, confined `membrane_repo`, and `include_boundary_probes`) at **0 bytes** added to default 7-tool `TOOL_DEFINITIONS`.

### 4. Cross-Vendor Jury, Multi-Domain Glue Traps & Synthetic Ledger Key Preservation (`prism/jury.py`, `prism/glue/cap.py`, `prism/skeleton.py`)
- `infer_model_vendor()` now strips runner/vendor prefixes (`agy:`, `agy-`, `codex:`, `claude:`, `gemini:`, `openai:`, `anthropic:`, `google:`) before resolving vendor buckets (`agy:gemini-4-neon-medium` / `agy-carbon-high` → `google`, `codex:gpt-6.3-astra` → `openai`).
- `prism.glue.traps()` supports multi-domain `.ac` files in both raw-string and dict-wrapped contracts up to `256,000` chars (`64,000` chars per individual domain).
- Preserved synthesized `# LEDGER CONSERVATION:` / `[BALANCED]` / `[ANOMALY:]` diagnostic `const` stubs in `prism/skeleton.py` against `full_cheaper_than_stub` promotion so double-entry conservation diagnostics (`NET_IMBALANCE`) are never dropped.
