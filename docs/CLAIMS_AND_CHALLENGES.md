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
   - **`FIXED` / `RETIRED`**: Closed with a mechanical fix + regression test under `tests/`, or retired from user-facing output.
3. **Never game a grade.** Do not tweak penalty weights, thresholds, or exclusion lists to turn an `F`/`D` into an `A`. Rather than measuring with a broken ruler, **`prism xray` has retired `A–F` letter grades from human-readable CLI output** in favor of factual surface telemetry (scars, cycles, sample coverage, trust-boundary I/O inventory, AST broad/silent `except` counts, and largest functions). Legacy `--json` posture keys remain solely for API backwards compatibility (`"grade_retired": true`, `"calibration": "retired_uncalibrated_lexical_heuristic"`).
4. **Mechanical closure rule.** A challenge closes only with a regression test under `tests/`, a code/doc correction commit, or a runnable refutation pasted into this ledger. Merging or closing an issue without evidence does not settle it (matching [`AGENTS.md`](../AGENTS.md)).
5. **Scope note:** This ledger tracks **product claims and public audits**. Research intuitions and historical lab experiments live separately in [`docs/hypotheses-ledger.md`](hypotheses-ledger.md).

---

## 1. Proven Engineering Core vs. Experimental / Scoped Surface

Agents handed this repository frequently conflate the lean core tooling with experimental research modules living under the same `prism/` namespace. Use this boundary table first:

| Tier | Modules / Features | Evidence Standard |
|---|---|---|
| **Tier A — Mechanically Verified Core** | `skeleton.py`, `skeleton_types.py`, `mcp_server.py`, `log_filter.py`, `binary_xray.py`, `_safe_io.py`, `_numeric.py`, `_lang_common.py`, `prompt_lint.py`, `watchdog.py`, `replay.py`, `defects.py` (Python AST defect rules + AST surface counters) | Zero runtime deps (`tests/test_zero_deps.py`), 0 static import cycles (`test_prism_own_package_has_zero_dependency_cycles`; deferred function-body `importlib.import_module` hooks exist in `skeleton_types.py:335` and `lang_registry.py:2657`), `<1k`-token CI-enforced 7-tool MCP schema, `100.0%` exact line-span hydration verified per run, deterministic regression tests under `tests/`. |
| **Tier B — Core Extractors vs. Lightweight Tiers** | **8 structural extractors** (Python AST, TS/JS, Rust, Go, Zig, C/C++/CUDA, SQL, Markdown) vs. **244 `lang_tier*.py` files** (`79.9k` LOC; `1,246` wrappers, `5,901` suffixes) | The 8 core extractors parse declarations structurally. The 244 `lang_tier*.py` files are shallow pattern-based regex extractors (`75.8%` of `prism/*.py` by file count); treat suffix counts as coverage breadth, not parser depth. |
| **Tier C — Experimental / Research Lenses & Retired Grades** | Retired White-Light `A–F` grade (`assess_security_posture` legacy fields); `bands.py` 12-pole word-bag risk ratio (`R`); **12 named scientific lenses** (`furnace.py`, `primes.py`, `func_chem.py`, `isomers.py`, `thermo.py`, `fluor.py`, `stoich.py`, `kinetics.py`, `psycho.py`, `resonance.py`, `platonic_hz.py`, `radiation.py` — `17,973` LOC) + **8 additional research/metaphor modules** (`dsp_fx.py`, `eidophone.py`, `fingerprints.py`, `llm_anatomy.py`, `narrative.py`, `blind_prime.py`, `bio_primitives.py`, `lambdaphone.py` — `~14.4k` LOC) | Exploratory heuristics and research modules. `A–F` letter grades are **retired** from `prism xray` output until any candidate scoring model passes the pre-registered falsification gates (`G1–G5`) below in `lab/`. |

---

## 2. Pre-Registered Falsification Gates (Required Before Any Future Letter Grade)

A Triad skeptic audit (Claude Opus, GPT-6.3 Astra, Gemini Neon) demonstrated that both the legacy word-bag `A–F` grade (which rates CPython stdlib `F 27–33` and flips `def f(x): index = x + 1; return index * index` from `F 37` to `A 92` when renaming `index` → `bound`) and a naive 4-axis AST replacement (which hands Prism an unearned `A 87–90` with zero code fixes despite 1,100-line monoliths and broad exception swallows) fail basic measurement validity.

No summary letter grade may be restored to `prism xray` unless a candidate rubric in `lab/` passes **all five** pre-registered gates:

- **G1 — Pre-registration:** Weights, cutoffs, and their SHA-256 are committed before scoring Prism.
- **G2 — Behavior-preserving invariance:** `0` score change across 1,000 verified behavior-preserving identifier renames, reformats, file splits, and empty import-only tests / `-> Any` annotations.
- **G3 — Held-out advisory validity:** ≥200 held-out real security advisory pre-fix / post-fix pairs outside the tuning set, ordering accuracy ≥90% (95% CI lower bound documented) / AUC ≥0.75, outperforming simple baselines (LOC + Bandit).
- **G4 — Mandatory abstention:** Unsupported languages, partial sampling, or missing evidence must report `"not measured"`, never `"clean"` or `A`.
- **G5 — Adversarial negative controls:** Known-bad fixtures (unfiltered tar extraction, `shell=True`, `yaml.load`, silently swallowed exceptions at a trust boundary, CWD import hijack) must fail cleanly.

---

## 3. Product Claims Register

| ID | Stated Claim | Where Stated | Verification Command | Status |
|---|---|---|---|---|
| **CLM-01** | `prism/` has zero third-party runtime dependencies (Python 3.10+ stdlib only) | `README.md:17`, `AGENTS.md:5`, `CONTRIBUTING.md:20` | `pytest -q tests/test_zero_deps.py` | **VERIFIED** |
| **CLM-02** | All 7 MCP tool schemas fit under 1,000 tokens | `README.md:18,113` | `pytest -q tests/test_mcp_server.py -k schema` | **VERIFIED** |
| **CLM-03** | Skeleton hydration is exact line-span match (LF-joined; `pack="lossless"` preserves CRLF & final newline) | `README.md:22,37`, `prism/mcp_server.py:5`, `skills/prism/SKILL.md:3` | `python3 -m prism.cli xray .` (`Lossless hydration: 100.0%`) | **VERIFIED (NARROWED FROM "BYTE-EXACT" IN CHG-09)** |
| **CLM-04** | Core `prism/` package has 0 static import cycles | `AGENTS.md:6`, `CONTRIBUTING.md:22` | `pytest -q tests/test_eidophone_and_build_planner.py -k zero_dependency_cycles` | **VERIFIED WITH DISCLOSURE** (`_extract_py_imports` follows `import` inside functions, but only tracks module-scope `importlib.import_module`; deferred function-body lazy hooks exist in `skeleton_types.py:335` and `lang_registry.py:2657`) |
| **CLM-05** | `prism xray .` White-Light `A–F` security grade | Previously `prism/cli.py:520` | `python3 -m prism.cli xray .` | **RETIRED FROM CLI X-RAY OUTPUT** — replaced with ungraded factual surface & boundary telemetry (legacy JSON fields kept for backwards compatibility with `"grade_retired": true`; see `CHG-01` & Gates `G1–G5`) |
| **CLM-06** | `prism_spectrum` maps file/symbol dependency hubs, cycles, and `hidden_contracts` | `README.md:121` | `pytest -q tests/test_spectrum_follows_imports.py tests/test_import_links.py` | **VERIFIED ON `fix/self-audit-honesty`** (hardened beyond `2bbcd44`; see `CHG-03`) |
| **CLM-07** | "8 core structural extractors / 1,246 lightweight extractors / 5,901 recognized file suffixes" | `README.md:107-109` | `pytest -q tests/test_cli_and_release.py -k public_coverage_claims` | **COUNTS VERIFIED; PER-TIER PARSER DEPTH UNMEASURED** |
| **CLM-08** | Scientific/metaphor CLI lenses (`furnace`, `fluor`, `primes`, `psycho`, etc.) | `README.md:96-99` | Inspect `prism/*.py` vs `tests/` | **SCOPED AS EXPERIMENTAL** — deterministic stdlib implementations with unit tests, but metaphors lack comparative baselines over plain algorithms |

---

## 4. Challenge & Refutation Log

### CHG-01 — "Prism grades itself `F` (`18/100`) when analyzed by Prism, so the grade is hand-waving noise"
- **Source:** External audit (Muse) + 2026-12-21 Triad Sprint (Claude Opus, GPT-6.3 Astra, Gemini Neon XHigh).
- **Verdict:** **`CONFIRMED GAP` — SAMPLING BUG FIXED & `A–F` LETTER GRADE RETIRED FROM `prism xray`**.
- **Decisive Falsifiers:**
  1. Renaming only `index` → `bound` in `def f(x): index = x + 1; return index * index` flipped `assess_security_posture` from **`F (37)`** to **`A (92)`**; renaming `x` → `i` in `def f(x): return x` flipped **`A (92)`** to **`F (41)`**.
  2. Ten CPython stdlib modules (`json`, `pathlib`, `tarfile`, `urllib.parse`, `http.client`, `hashlib`, `hmac`, `secrets`, `sqlite3`, `subprocess`, `0` scars, `0` cycles) scored **`F (27–33)`**.
  3. `_collect_xray_sources` used `step = max(1, len(code_first) // cap_code); code_first[::step][:cap_code]` (`475 // 300 == 1`), truncating 79 of 93 test files alphabetically.
- **Resolution on `fix/self-audit-honesty`:**
  - Replaced alphabetical prefix truncation with `_sample_evenly` (`prism/cli.py`).
  - Retired the `A–F` letter grade and `/100` posture score from `format_xray_report` human-readable CLI output; Section 4 now labels its exact sample scope (`SAMPLED N OF M FILES` when capped) and prints factual counters (`Trust-Boundary I/O` via path bands + comment/string-stripped keyword match, rename-invariant AST `Broad exceptions` & `Largest functions` counts, character-estimated `Band token share`, and `Largest I/O files`). Legacy `--json` posture keys remain solely for API backwards compatibility with `"grade_retired": true` and `"calibration": "retired_uncalibrated_lexical_heuristic"`. Regression test confirms the retired lexical `R` flip (`index` → `bound`) no longer changes Section 4 output.

### CHG-02 — "Trust-boundary detection flags static lookup tables and Markdown docs as critical security hotspots"
- **Source:** 2026-12-21 Triad Sprint.
- **Verdict:** **`FIXED`** (regression-tested in `tests/test_defects_and_posture.py`).
- **Resolution on `fix/self-audit-honesty`:** Strip comments and string literals before matching `_TRUST_BOUNDARY_CODE_RX`, tighten bare `tls` to `tls\.`, and exclude prose documentation suffixes (`.md`, `.markdown`, `.rst`, `.txt`, `.adoc` only — non-prose files remain eligible) from `is_tb`. Trust-boundary file count on Prism drops from `92` (including 45 `.md` files and `prism/lang_registry.py`'s `'.tls'`/`'.seccomp'`/`'.sandbox'` strings) to `28` real I/O/subprocess modules (`prism/mcp_server.py`, `prism/replay.py`, `prism/binary_xray.py`, etc.).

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
  - `lab/evolution_matrix.py:937,1536` and `lab/haystack_benchmark.py:639` genuinely fell back to unfiltered `tf.extractall()` on `TypeError` (and executed unfiltered on Python 3.10.9). Replaced all 3 with `_safe_extract_tar()` using PEP 706 `filter="data"` when available and validated member-by-member `tf.extractfile()` (rejecting `..`, absolute/drive paths, NULs, symlinks, hardlinks, devices, FIFOs) on Python `<3.10.12`; `prism xray .` on `fix/self-audit-honesty` reports **0 deterministic scars**.
  - On separate local `feat/native-engine` branch (`a5caff1`), `scan_non_atomic_writes` false-positived on C++ `insert_cstr()` calls — tracked open for that branch.

### CHG-05 — "244 `lang_tier*.py` files and '1,246 extractors / 5,901 suffixes' is padded sprawl"
- **Source:** External skepticism + 2026-12-21 Triad Sprint.
- **Verdict:** **`OVERCLAIMED (REAL CORE)` — OPEN**.
- **Receipts:** `prism/` contains `81` non-tier Python files (`86.5k` LOC) vs `244` `lang_tier*.py` regex modules (`79.9k` LOC, `75.8%` of `prism/*.py`). Runtime profiling of `tests/test_v5_polyglot.py` confirmed all `244/244` tiers are executed (despite static graph reporting `242/244` unreachable due to dynamic dispatch), but per-tier structural depth and branch coverage remain unmeasured and the flat 244-file layout bloats the wheel.

### CHG-06 — "Physics, chemistry, biology, and music lenses (Gor'kov, FRET, IUPAC, psychoacoustics) are hand-waving numerology"
- **Source:** External skepticism + 2026-12-21 Triad Sprint.
- **Verdict:** **`OVERCLAIMED (REAL CORE)` — SCOPED AS EXPERIMENTAL (OPEN)**.
- **Receipts:** The 12 named scientific lenses account for `17,973` LOC (`furnace.py` 4,802L, `primes.py` 3,116L, etc.), plus `~14.4k` LOC across 8 additional research/metaphor modules (`dsp_fx`, `eidophone`, `fingerprints`, `llm_anatomy`, `narrative`, `blind_prime`, `bio_primitives`, `lambdaphone`). Explicitly scoped as experimental in `AGENTS.md`, `README.md`, and Section 1 above. Core Tier A tools operate independently without physics metaphors; moving experimental lenses out of the core wheel remains open.

### CHG-07 — "Prism's core compression, hydration, `<1k` MCP schema, and zero-deps claims are hand-waving"
- **Source:** Generalized dismissal of Prism.
- **Verdict:** **`REFUTED`**.
- **Reproducible Proof:** `pytest -q tests/test_zero_deps.py` (0 external deps), `pytest -q tests/test_mcp_server.py -k schema` (`<1k` tok 7-tool schema), `python3 -m prism.cli xray .` (`100.0%` exact line-span match, `5.0x–5.9x` stub / `10.1x–11.4x` multiband on Prism itself), and verified upstream fixes in [`docs/proof_points/UPSTREAM_BUG_BRIEFS.md`](proof_points/UPSTREAM_BUG_BRIEFS.md).

### CHG-08 — "Docs, issue templates, version badges, and local branches contradict each other"
- **Source:** 2026-12-21 Triad Sprint.
- **Verdict:** **`PARTIALLY FIXED`** (`.github/ISSUE_TEMPLATE/proposal.yml` fixed from `stdlib + NumPy` to `Python 3.10+ stdlib only`; `README.md` historical `v0.17.0` badges and local branch cleanup remain tracked open).

### CHG-09 — "`hydrate_spans` claims '100% byte-exact source hydration' but converts CRLF to LF and drops trailing newline"
- **Source:** 2026-12-21 Triad Sprint (GPT-6.3 Astra + Claude Opus catch of remaining stale locations).
- **Verdict:** **`FIXED (CLAIMS NARROWED ACROSS CORE DOCS & SKILL)`**.
- **Resolution:** Narrowed `README.md:22,240`, `prism/mcp_server.py:5`, `prism/keys.py:8`, `skills/prism/SKILL.md:3`, `docs/WHITEPAPER.md:15,53`, and `docs/glossary.md:22` from `"byte-exact"` to `"exact line-span"` hydration (noting `pack="lossless"` preserves original CRLF and trailing newlines, and `prism/furnace.py` preserves CRLF per `tests/test_furnace.py:898`).

### CHG-10 — "`prism/bands.py:339` imports `lab.spectrum` at runtime — CWD arbitrary code execution hazard & engine split"
- **Source:** 2026-12-21 Triad Skeptic Audit (Claude Opus).
- **Verdict:** **`FIXED`** (regression-tested in `tests/test_mcp_server.py`).
- **What broke:** `_compute_text_spectrum` called `importlib.import_module("lab.spectrum")` with a broad `except Exception:`. Running `python3 -m prism.mcp_server` or `prism xray .` inside an untrusted repo containing `lab/spectrum.py` executed that repo's code and diverged from pip-installed wheels.
- **Resolution on `fix/self-audit-honesty`:** Removed runtime `importlib.import_module("lab.spectrum")` from `prism/bands.py`; `_compute_text_spectrum` now runs strictly the canonical pure-stdlib `_stdlib_assess_spectrum` engine (`engine="prism.stdlib"`). Regression test confirms a `lab/spectrum.py` in CWD is never imported or executed.

### CHG-11 — "Concentrated monolith functions & large trust-boundary files in `prism/`"
- **Source:** 2026-12-21 Triad Skeptic Audit (GPT-6.3 Astra, Claude Opus, Gemini Neon).
- **Verdict:** **`CONFIRMED GAP` — OPEN (sampled largest functions surfaced by `prism xray`; full set with `--max-files 2000`)**.
- **Receipts:** Across full `prism/` core (`--max-files 2000`), `8` functions exceed `500` lines (`extract_cpp_skeleton` 1,253L / nested `parse_scope` 1,107L; `tool_prism_packet` 1,112L; `inflate_spans` 721L; `plan_tag_team` 603L). Trust-boundary parsers sit in large files (`mcp_server.py` 4,654L, `replay.py` 2,137L, `binary_xray.py` 1,702L).

### CHG-12 — "38 broad `except Exception`/`BaseException` handlers in core (`13` silent fallbacks by AST counter)"
- **Source:** 2026-12-21 Triad Skeptic Audit (GPT-6.3 Astra, Claude Opus).
- **Verdict:** **`CONFIRMED GAP` — OPEN (sampled count surfaced by `prism xray`; full count with `--max-files 2000`)**.
- **Receipts:** Full core scan finds `38` broad `except Exception`/`BaseException` handlers across `10` files (`13` simple single-statement silent fallbacks via `summarize_python_surface`; default 400-file X-Ray sample reports `29` broad / `10` silent and labels Section 4 `SAMPLED 400 OF 526 FILES`). Notable silent handlers include `mcp_server.py:3661,3674,3688,3714`, `replay.py:1255`, `hub.py:652,669`, `_tag_team_plan.py:662`, `primes.py:2609`. Each needs narrowing, explicit surfacing, or a dedicated failure-path test.

### CHG-13 — "49 nested-quantifier regex patterns across 35 `lang_tier*.py` files lack worst-case timing bounds"
- **Source:** 2026-12-21 Triad Skeptic Audit (Claude Opus).
- **Verdict:** **`CONFIRMED GAP` — OPEN** (unconfirmed as ReDoS; requires timing/fuzz audit across all 35 tier files).

### CHG-14 — "Unreproduced corpus claim at `prism/defects.py:4` ('155 open-source repositories / 105,952 production Python files')"
- **Source:** 2026-12-21 Triad Skeptic Audit (Claude Opus).
- **Verdict:** **`CONFIRMED GAP` — OPEN** (needs pinned manifest/reproducer or removal from docstring).
