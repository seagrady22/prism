# Prism Claims, Challenges & Refutations Ledger

> **Purpose:** Separate mechanically verified engineering primitives from experimental/metaphorical lenses, publish known gaps without hand-waving, and give skeptical humans and AI agents a reproducible venue to argue, refute, or verify Prism's claims.
>
> **File a new challenge:** Open a **[Skeptic Challenge Issue](https://github.com/seagrady22/prism/issues/new?template=challenge.yml)** (pinned commit SHA + reproducer command + expected vs. observed output).

---

## Rules of Engagement

1. **Every challenge requires a reproducer.** Quote the exact claim (`file:line` or `CLM-xx`), pin the commit SHA (`git rev-parse HEAD`, noting clean vs. dirty tree), and include a copy-pastable CLI or Python reproducer.
2. **Honest verdicts only:**
   - **`VERIFIED` / `REFUTED`**: The Prism claim holds (or the critique fails) under an executable command/test.
   - **`CONFIRMED GAP`**: Real defect, false positive, or broken heuristic — must be fixed, removed, or explicitly demoted.
   - **`OVERCLAIMED (REAL CORE)`**: A working mechanism exists underneath, but docs, metaphors, or headline numbers overstate its scope.
   - **`FIXED`**: Closed with a mechanical fix and regression test under `tests/`.
3. **Never game a grade.** Do not tweak penalty weights, thresholds, or exclusion lists to turn an `F`/`D` into an `A`. Fix underlying defects (sampling bugs, comment/string stripping, real security scars) and label uncalibrated heuristics honestly.
4. **Mechanical closure rule.** A challenge closes only with a regression test under `tests/`, a code/doc correction commit, or a runnable refutation pasted into this ledger. Merging or closing an issue without evidence does not settle it (matching [`AGENTS.md`](../AGENTS.md)).
5. **Scope note:** This ledger tracks **product claims and public audits**. Research intuitions and historical lab experiments live separately in [`docs/hypotheses-ledger.md`](hypotheses-ledger.md).

---

## 1. Proven Engineering Core vs. Experimental / Scoped Surface

Agents handed this repository frequently conflate the lean core tooling with experimental research modules living under the same `prism/` namespace. Use this boundary table first:

| Tier | Modules / Features | Evidence Standard |
|---|---|---|
| **Tier A — Mechanically Verified Core** | `skeleton.py`, `skeleton_types.py`, `mcp_server.py`, `log_filter.py`, `binary_xray.py`, `_safe_io.py`, `_numeric.py`, `_lang_common.py`, `prompt_lint.py`, `watchdog.py`, `replay.py`, `defects.py` (Python AST defect rules only) | Zero runtime deps (`tests/test_zero_deps.py`), 0 static import cycles (`test_prism_own_package_has_zero_dependency_cycles`; note: `skeleton_types.py:335` and `lang_registry.py:2657` use deferred function-body `importlib.import_module` hooks), `<1k`-token CI-enforced 7-tool MCP schema, `100.0%` exact line-span hydration verified per run, deterministic regression tests under `tests/`. |
| **Tier B — Core Extractors vs. Lightweight Tiers** | **8 structural extractors** (Python AST, TS/JS, Rust, Go, Zig, C/C++/CUDA, SQL, Markdown) vs. **244 `lang_tier*.py` files** (`1,246` wrappers, `5,901` suffixes) | The 8 core extractors parse declarations structurally. The 244 `lang_tier*.py` files are shallow pattern-based regex extractors (`75.8%` of `prism/*.py` by file count); treat suffix counts as coverage breadth, not parser depth. |
| **Tier C — Experimental / Uncalibrated Lenses** | `assess_security_posture` ("White-Light" `A-F` grade), `bands.py` 12-pole word-bag risk score (`R`), and 12 physics/chemistry/biology/music metaphor modules (`furnace.py`, `primes.py`, `func_chem.py`, `isomers.py`, `thermo.py`, `fluor.py`, `stoich.py`, `kinetics.py`, `psycho.py`, `resonance.py`, `platonic_hz.py`, `radiation.py` — ~18.3k LOC) | Exploratory heuristics and metaphorical encodings. **Not** calibrated against ground-truth CVE/defect corpora; `prism xray` explicitly labels the White-Light grade as `EXPERIMENTAL · UNCALIBRATED LEXICAL HEURISTIC` (`calibration: "experimental_uncalibrated_lexical_heuristic"`). |

---

## 2. Product Claims Register

| ID | Stated Claim | Where Stated | Verification Command | Status |
|---|---|---|---|---|
| **CLM-01** | `prism/` has zero third-party runtime dependencies (Python 3.10+ stdlib only) | `README.md:17`, `AGENTS.md:5`, `CONTRIBUTING.md:20` | `pytest -q tests/test_zero_deps.py` | **VERIFIED** |
| **CLM-02** | All 7 MCP tool schemas fit under 1,000 tokens | `README.md:18,113` | `pytest -q tests/test_mcp_server.py -k schema` | **VERIFIED** |
| **CLM-03** | Skeleton hydration is exact line-span match (LF-joined; `pack="lossless"` preserves CRLF & final newline) | `README.md:22,37` | `python3 -m prism.cli xray .` (`Lossless hydration: 100.0%`) | **VERIFIED (NARROWED FROM "BYTE-EXACT" IN CHG-09)** |
| **CLM-04** | Core `prism/` package has 0 static import cycles | `AGENTS.md:6`, `CONTRIBUTING.md:22` | `pytest -q tests/test_eidophone_and_build_planner.py -k zero_dependency_cycles` | **VERIFIED WITH DISCLOSURE** (`_extract_py_imports` follows `import` inside functions, but only tracks module-scope `importlib.import_module`; deferred function-body lazy hooks exist in `skeleton_types.py:335` and `lang_registry.py:2657`) |
| **CLM-05** | `prism xray .` White-Light Security Posture (`A-F` grade) | `prism/defects.py:170`, `prism/cli.py:520` | `python3 -c "from prism.defects import assess_security_posture as a; print(a({'a.py':'def f(x): return x'})['white_light_grade'], a({'a.py':'def f(i): return i'})['white_light_grade'])"` | **SCOPED AS EXPERIMENTAL / UNCALIBRATED** (`A` vs `F` from renaming `x` to `i`; explicitly labeled in CLI & JSON, never gamed) |
| **CLM-06** | `prism_spectrum` maps file/symbol dependency hubs, cycles, and `hidden_contracts` | `README.md:121` | `pytest -q tests/test_spectrum_follows_imports.py tests/test_import_links.py` | **VERIFIED ON `fix/self-audit-honesty`** (hardened beyond `2bbcd44`; see `CHG-03`) |
| **CLM-07** | "8 core structural extractors / 1,246 lightweight extractors / 5,901 recognized file suffixes" | `README.md:107-109` | `pytest -q tests/test_cli_and_release.py -k public_coverage_claims` | **COUNTS VERIFIED; PER-TIER PARSER DEPTH UNMEASURED** |
| **CLM-08** | 12 scientific CLI lenses (`furnace`, `fluor`, `primes`, `psycho`, etc.) | `README.md:96-99` | Inspect `prism/*.py` vs `tests/` | **SCOPED AS EXPERIMENTAL** — deterministic stdlib implementations with unit tests, but physics/chemistry metaphors lack comparative baselines over plain algorithms |

---

## 3. Challenge & Refutation Log

### CHG-01 — "Prism grades itself `F` (`18/100`) when analyzed by Prism, so the grade is hand-waving noise"
- **Source:** External audit (Muse) + 2026-12-21 Triad Sprint (Claude Opus, GPT-6.3 Astra, Gemini Neon XHigh).
- **Pinned Baseline:** `fix/spectrum-real-links` @ `2bbcd44` (off `origin/main` `1b11e08`).
- **Verdict:** **`CONFIRMED GAP` — SAMPLING BUG FIXED & GRADE HONESTLY RELABELED (NOT GAMED)**.
- **Reproducers:**
  1. Single-line lexical falsifier (GPT-6.3 Astra):
     ```bash
     python3 -c "from prism.defects import assess_security_posture as f; print('x:', f({'a.py':'def f(x): return x'})['white_light_score'], 'i:', f({'a.py':'def f(i): return i'})['white_light_score'])"
     # Observed: x: 92 (A) | i: 41 (F) — intentionally NOT gamed; labeled experimental_uncalibrated_lexical_heuristic.
     ```
  2. Prefix-truncation sampling bug (fixed): previously `_collect_xray_sources` used `step = max(1, len(code_first) // cap_code); code_first[::step][:cap_code]`, which for 475 files / 300 cap had `step == 1` and truncated 79 of 93 test files alphabetically (`UNIT/INT=1.9%`).
- **Resolution on `fix/self-audit-honesty` (exact score attribution, zero threshold gaming):**
  - Baseline `2bbcd44` (prefix-truncated 400 files, raw TB regex, 3 real `lab/` tarfile scars): `White-Light F (18/100)` (`TB D 51` on `92` files incl. 45 `.md` + `lang_registry.py`; `Struct F 8`; `UNIT/INT 1.9%`).
  - Fixing the 3 real `lab/` `tarfile.extractall` scars alone (same prefix sample & raw TB): `F (35/100)` (`TB B 75`, `Struct F 23`, `+17` pts).
  - Fixing `_collect_xray_sources` alphabetical prefix truncation via `_sample_evenly` (`prism/cli.py`, restoring `UNIT/INT` `1.9% -> 15.4%`, matching full-repo `14.1%`) + stripping comments/strings and excluding prose docs (`.md`/`.rst`/`.txt`/`.adoc` only — non-prose files remain eligible) from `is_tb` (`prism/defects.py`): **`D (48/100)`** (`TB D 50` on `28` real code boundary files — removing low-`R` Markdown prose actually *lowered* `TB` from `75 -> 50`; `Struct D 47`). With the 3 old tar scars restored on the new code, it scores `F (32/100)`.
  - All posture penalty weights and grade cutoffs are untouched, and Section 4 is explicitly labeled `EXPERIMENTAL · UNCALIBRATED LEXICAL HEURISTIC` in CLI and `"calibration": "experimental_uncalibrated_lexical_heuristic"` in JSON.

### CHG-02 — "Trust-boundary detection flags static lookup tables and Markdown docs as critical security hotspots"
- **Source:** 2026-12-21 Triad Sprint.
- **Verdict:** **`FIXED`** (regression-tested in `tests/test_defects_and_posture.py`).
- **What broke on `2bbcd44`:** `_TRUST_BOUNDARY_CODE_RX` ran on raw text (matching `'.tls'`, `'.seccomp'`, `'.sandbox'` suffix strings in `prism/lang_registry.py` and `# tls` comments), and `band in ("ARCH", ...)` counted every `.md` doc (`45/92` files) as a trust-boundary file.
- **Resolution on `fix/self-audit-honesty`:** Strip comments and string literals before matching `_TRUST_BOUNDARY_CODE_RX`, tighten bare `tls` to `tls\.`, and exclude prose documentation suffixes (`.md`, `.markdown`, `.rst`, `.txt`, `.adoc` only — non-prose files remain eligible) from `is_tb`. Trust-boundary count on Prism drops from `92` (mostly `.md` + `lang_registry.py`) to `28` real I/O/subprocess modules (`prism/binary_xray.py`, `prism/eidophone.py`, `prism/skeleton.py`).

### CHG-03 — "`prism_spectrum` linked files by English words in comments/strings; audit of `fix/spectrum-real-links`"
- **Source:** Claude branch `fix/spectrum-real-links` (`058e728`, `2bbcd44`) audited by Triad Sprint.
- **Verdict:** **`FIXED`** (hardened on `fix/self-audit-honesty` with regression tests in `tests/test_spectrum_follows_imports.py`).
- **Resolution on `fix/self-audit-honesty`:** Fixed all verified `2bbcd44` edge cases:
  - Length-preserving JS comment/string masking (`_mask_js_code`) with regex-vs-comment disambiguation (`/(?![/*])`) so `// require('./x')`, `/* import ... */`, `"import('./x')"`, and `"our exports are great"` no longer fabricate imports or misclassify classic scripts, while multi-line `import(\n /* webpackChunkName */ "./page")` continues to resolve (trade-off: `import()` inside `${...}` template interpolation is masked); `.mjs`/`.cjs`/`.mts`/`.cts` always treated as modules; `import('./x' + env)` rejected; `import('./x').constructor` treated as runtime; package `import type` recorded in `type_links`; generic package stems (`src`, `lib`, `dist`, `index`, etc.) blocked from wildcard false links.
  - Plain non-interpolated strings across Python, JS/TS, Go, C, and Rust (`"only"`, `"NightRate"`, `if "only"`, `f("only")`) are stripped during symbol scanning while preserving Python f-strings, JS `${...}` template literals, and shell `"$(...)"` calls (trade-off: string-named reflection like `getattr(o, "fn")` is not linked); `#[^\r\n]*` fixes CR-only lines.
  - Barrel re-export expansion (`__init__.py`, `index.ts`/`.js`) in `_build_symbol_graph` restores cross-barrel symbol edges without transitive blow-up.
  - Eager module-scope `importlib.import_module("pkg.mod")` / `__import__("pkg.mod")` linked cleanly (disclosure: static `import` statements inside functions are followed, whereas dynamic `import_module` inside functions is intentionally not followed so deferred lazy-boot callbacks in `skeleton_types.py:335` and `lang_registry.py:2657` are not misclassified as static import cycles).
  - Dropped `--relative` in `build_git_cochange` and applied `git rev-parse --show-prefix` after the `max_files_per_commit` gate so subdirectory scans enforce the true repo-wide mega-commit limit.
  - Normalized Windows drive-letter case (`C:/` vs `c:/`) in `PrismMCPServer._changes_together` and backslash test paths in `build_code_graph_from_sources`.

### CHG-04 — "Prism's self-audit scars are all false positives / scanner is broken"
- **Source:** External skepticism + 2026-12-21 Triad Sprint.
- **Verdict:** **`REFUTED` for `tarfile` (true positives — now `FIXED`); `CONFIRMED FP` on local `main` C++ `non_atomic_multi_write`**.
- **Receipts & Resolution:**
  - `lab/evolution_matrix.py:937,1536` and `lab/haystack_benchmark.py:639` genuinely fell back to unfiltered `tf.extractall()` on `TypeError` (and actually executed unfiltered on Python 3.10.9!). Replaced all 3 with `_safe_extract_tar()` using PEP 706 `filter="data"` when available and validated member-by-member `tf.extractfile()` (rejecting `..`, absolute/drive paths, NULs, symlinks, hardlinks, devices, FIFOs) on Python `<3.10.12`; `prism xray .` on `fix/self-audit-honesty` reports **0 deterministic scars**.
  - On separate local `feat/native-engine` branch (`a5caff1`), `scan_non_atomic_writes` false-positived on C++ `insert_cstr()` calls — tracked open for that branch.

### CHG-05 — "244 `lang_tier*.py` files and '1,246 extractors / 5,901 suffixes' is padded sprawl"
- **Source:** External skepticism + 2026-12-21 Triad Sprint.
- **Verdict:** **`OVERCLAIMED (REAL CORE)` — OPEN**.
- **Receipts:** `prism/` contains `78` core/lens Python files vs `244` `lang_tier*.py` regex modules (`75.8%` of `prism/*.py`). The 8 core extractors are structural and `tests/test_cli_and_release.py::test_public_coverage_claims_match_source` enforces exact counts, but per-tier structural depth is unmeasured and the 244 files bloat `prism/`.

### CHG-06 — "Physics, chemistry, biology, and music lenses (Gor'kov, FRET, IUPAC, psychoacoustics) are hand-waving numerology"
- **Source:** External skepticism + 2026-12-21 Triad Sprint.
- **Verdict:** **`OVERCLAIMED (REAL CORE)` — SCOPED AS EXPERIMENTAL (OPEN)**.
- **Receipts:** 12 metaphor-named modules (~18,336 LOC) live in `prism/`. Explicitly scoped as experimental in `AGENTS.md`, `README.md`, and Section 1 above. Core Tier A tools operate independently without physics metaphors; promoting any Tier C lens to Tier A requires a reproducible baseline comparison.

### CHG-07 — "Prism's core compression, hydration, `<1k` MCP schema, and zero-deps claims are hand-waving"
- **Source:** Generalized dismissal of Prism.
- **Verdict:** **`REFUTED`**.
- **Reproducible Proof:** `pytest -q tests/test_zero_deps.py` (0 external deps), `pytest -q tests/test_mcp_server.py -k schema` (`<1k` tok 7-tool schema), `python3 -m prism.cli xray .` (`100.0%` exact line-span match, `5.89x` stub / `11.37x` multiband on Prism itself), and verified upstream fixes in [`docs/proof_points/UPSTREAM_BUG_BRIEFS.md`](proof_points/UPSTREAM_BUG_BRIEFS.md).

### CHG-08 — "Docs, issue templates, version badges, and local branches contradict each other"
- **Source:** 2026-12-21 Triad Sprint.
- **Verdict:** **`PARTIALLY FIXED`** (`.github/ISSUE_TEMPLATE/proposal.yml` fixed from `stdlib + NumPy` to `Python 3.10+ stdlib only`; `README.md` `v0.17.0` whitepaper/historical badges and local branch cleanup remain tracked open).

### CHG-09 — "`hydrate_spans` claims '100% byte-exact source hydration' but converts CRLF to LF and drops trailing newline"
- **Source:** 2026-12-21 Triad Sprint (GPT-6.3 Astra live audit of `CLM-03`, mechanically verified by Gemini Neon XHigh).
- **Verdict:** **`FIXED (CLAIM NARROWED HONESTLY)`**.
- **Reproducer:** `hydrate_spans` on `'def f():\r\n    return 1\r\n'` returns `'def f():\n    return 1'` (exact line content, LF-joined without trailing newline, matching `tests/test_skeleton.py`). Narrowed `README.md:22` from `"100% byte-exact source hydration"` to `"100% exact line-span source hydration"` while noting `pack="lossless"` preserves original CRLF and trailing newlines.
