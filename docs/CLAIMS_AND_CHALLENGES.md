# Prism Claims, Challenges & Refutations Ledger

> **Purpose:** Separate mechanically verified engineering primitives from experimental/metaphorical lenses, publish known gaps without hand-waving, and give skeptical humans and AI agents a reproducible venue to argue, refute, or verify Prism's claims.
>
> **File a new challenge:** Open a **[Skeptic Challenge Issue](https://github.com/seagrady22/prism/issues/new?template=challenge.yml)** (pinned commit SHA + reproducer command + expected vs. observed output).

---

## Rules of Engagement

1. **Every challenge requires a reproducer.** Quote the exact claim (`file:line` or `CLM-xx`), pin the commit SHA (`git rev-parse HEAD`, noting clean vs. dirty tree), and include a copy-pastable CLI or Python reproducer.
2. **Four honest verdicts only:**
   - **`VERIFIED` / `REFUTED`**: The Prism claim holds (or the critique fails) under an executable command/test.
   - **`CONFIRMED GAP`**: Real defect, false positive, or broken heuristic — must be fixed, removed, or explicitly demoted.
   - **`OVERCLAIMED (REAL CORE)`**: A working mechanism exists underneath, but docs, metaphors, or headline numbers overstate its scope.
   - **`OPEN`**: Logged, awaiting a mechanical test or fix commit.
3. **Never game a grade.** Do not tweak penalty weights, thresholds, or exclusion lists to turn an `F` into an `A`. Fix underlying defects (e.g., sampling bugs, comment/string stripping) and replace or relabel uncalibrated heuristics honestly.
4. **Mechanical closure rule.** A challenge closes only with a regression test under `tests/`, a code/doc correction commit, or a runnable refutation pasted into this ledger. Merging or closing an issue without evidence does not settle it (matching [`AGENTS.md`](../AGENTS.md)).
5. **Scope note:** This ledger tracks **product claims and public audits**. Research intuitions and historical lab experiments live separately in [`docs/hypotheses-ledger.md`](hypotheses-ledger.md).

---

## 1. Proven Engineering Core vs. Experimental / Scoped Surface

Agents handed this repository frequently conflate the lean core tooling with experimental research modules living under the same `prism/` namespace. Use this boundary table first:

| Tier | Modules / Features | Evidence Standard |
|---|---|---|
| **Tier A — Mechanically Verified Core** | `skeleton.py`, `skeleton_types.py`, `mcp_server.py`, `log_filter.py`, `binary_xray.py`, `id_codec.py`, `_safe_io.py`, `_numeric.py`, `_lang_common.py`, `prompt_lint.py`, `watchdog.py`, `replay.py`, `defects.py` (Python AST defect rules only), `ac/` | Zero runtime deps (`tests/test_zero_deps.py`), 0-cycle 6-file spine, `<1k`-token CI-enforced 7-tool MCP schema, `100.0%` byte-exact hydration verified per run, deterministic regression tests under `tests/`. |
| **Tier B — Core Extractors vs. Lightweight Tiers** | **8 structural extractors** (Python AST, TS/JS, Rust, Go, Zig, C/C++/CUDA, SQL, Markdown) vs. **244 `lang_tier*.py` files** | The 8 core extractors parse declarations structurally. The 244 `lang_tier*.py` files are shallow pattern-based regex extractors (`75.8%` of `prism/*.py` by file count); treat suffix counts as coverage breadth, not parser depth. |
| **Tier C — Experimental / Uncalibrated Lenses** | `assess_security_posture` ("White-Light" `A-F` grade), `bands.py` 12-pole word-bag risk score (`R`), and 12 physics/chemistry/biology/music metaphor modules (`furnace.py`, `primes.py`, `func_chem.py`, `isomers.py`, `thermo.py`, `fluor.py`, `stoich.py`, `kinetics.py`, `psycho.py`, `resonance.py`, `platonic_hz.py`, `radiation.py` — ~18.3k LOC) | Exploratory heuristics and metaphorical encodings. **Not** calibrated against ground-truth CVE/defect corpora; do not treat the White-Light letter grade as a security certification or equate physics terminology with proven superiority over plain algorithms. |

---

## 2. Product Claims Register

| ID | Stated Claim | Where Stated | Verification Command | Status | Last Checked SHA |
|---|---|---|---|---|---|
| **CLM-01** | `prism/` has zero third-party runtime dependencies (Python 3.10+ stdlib only) | `README.md:17`, `AGENTS.md:5`, `CONTRIBUTING.md:22` | `pytest -q tests/test_zero_deps.py` | **VERIFIED** | `2bbcd44` / `a5caff1` |
| **CLM-02** | All 7 MCP tool schemas fit under 1,000 tokens | `README.md:18,99` | `pytest -q tests/test_mcp_server.py -k schema` | **VERIFIED** | `2bbcd44` |
| **CLM-03** | Skeleton hydration is "100% byte-exact source hydration" | `README.md:22,37` | `python3 -c "from prism.skeleton import extract_skeleton, hydrate_spans; s='def f():\r\n    return 1\r\n'; evs=extract_skeleton(s,'a.py'); print(repr(hydrate_spans(evs,{'a.py':s},[evs[0].event_id])[0].source))"` | **OVERCLAIMED (LINE-EXACT, NOT BYTE-EXACT ON CRLF)** — `hydrate_spans` normalizes CRLF to LF and strips the trailing newline (see `CHG-10`); line content matches 100% | `2bbcd44` / `a5caff1` |
| **CLM-04** | Core 6-file spine has 0 import cycles | `AGENTS.md:6`, `CONTRIBUTING.md:24` | `python3 -m prism.cli xray .` (`prism/` core cycles = 0) | **VERIFIED** (1 cycle exists in `lab/cartography/gaps/` on dirty local `main`) | `2bbcd44` / `a5caff1` |
| **CLM-05** | `prism xray .` White-Light Security Posture (`A-F` grade) measures repo security posture | `prism/defects.py:538`, `prism/cli.py:624` | `python3 -c "from prism.defects import assess_security_posture as a; print(a({'a.py':'def f(x): return x'})['white_light_grade'], a({'a.py':'def f(i): return i'})['white_light_grade'])"` | **BROKEN / UNCALIBRATED** (`A` vs `F` from renaming `x` to `i`) | `2bbcd44` / `a5caff1` |
| **CLM-06** | `prism_spectrum` maps true file/symbol dependency hubs and cycles | `README.md:107` | `pytest -q tests/test_spectrum_follows_imports.py` | **BROKEN on `origin/main` (`1b11e08`), PARTIALLY FIXED on `fix/spectrum-real-links` (`2bbcd44`)** (open edge cases in CHG-03) | `2bbcd44` |
| **CLM-07** | "1,247 lightweight extractors / 5,900 recognized suffixes" | `README.md:94-95` | `python3 -c "import prism.lang_registry as r; print(len(r._LAZY_DISPATCH))"` | **OVERCLAIMED / DRIFTED** (`lang_registry.py` docstring says `1,246` extractors / `5,901` suffixes vs README `1,247` / `5,900`; per-extractor depth unmeasured; 244 `lang_tier*.py` files swamp X-Ray) | `2bbcd44` |
| **CLM-08** | 12 scientific lenses (`furnace`, `fluor`, `primes`, `psycho`, etc.) are production analyzers with verified benchmarks | `README.md:82-85` | Inspect `prism/*.py` vs `tests/` | **OVERCLAIMED (EXPERIMENTAL)** — deterministic code exists with unit tests, but physics/chemistry framing lacks comparative baselines showing advantage over plain graph/token algorithms | `a5caff1` |

---

## 3. Challenge & Refutation Log

### CHG-01 — "Prism grades itself `F` (`18/100`) when analyzed by Prism, so the grade is hand-waving noise"
- **Source:** External audit (Muse) + 2026-12-21 Triad Sprint (Claude Opus, GPT-6.3 Astra, Gemini Neon XHigh).
- **Pinned SHAs:** `fix/spectrum-real-links` @ `2bbcd44` (off `origin/main` `1b11e08`); local `main` @ `a5caff1` (dirty).
- **Verdict:** **`CONFIRMED GAP`** (uncalibrated lexical heuristic + real sampling bug).
- **Reproducers:**
  1. `PYTHONPATH=/path/to/prism python3 -m prism.cli xray /path/to/prism` -> `White-Light grade : F (18/100)`, `Structural/Parser : F (8/100)`, `UNIT/INT=1.9%`.
  2. Single-line falsifier (GPT-6.3 Astra):
     ```bash
     python3 -c "from prism.defects import assess_security_posture as f; print('x:', f({'a.py':'def f(x): return x'})['white_light_score'], 'i:', f({'a.py':'def f(i): return i'})['white_light_score'])"
     # Observed: x: 92 (A) | i: 41 (F)
     ```
- **Root Causes Verified:**
  1. **Word-bag pressure score (`prism/bands.py:204-264, 370-389`):** `R = (SEP + ORD + END) / (BND + 0.01)` treats ordinary Python tokens as "rework pressure." Top 7 pressure hits across Prism (`2bbcd44`, 400 files): `if` (22,251), `i` (13,526), `else` (5,942), `none` (5,710), `prism` (4,602), `band` (3,913), `j` (3,545). Renaming a parameter `x -> i` drops the file from `A (92)` to `F (41)`.
  2. **Alphabetical prefix-truncation bug (`prism/cli.py:139-140`):** `step = max(1, len(code_first) // cap_code); chosen.extend(code_first[::step][:cap_code])`. When `300 < len(code_first) < 600` (475 on `2bbcd44`), `475 // 300 == 1`, so `code_first[::1][:300]` truncates the end of the alphabet and drops **79 of 93 test files**, crashing `UNIT/INT` from `14.1%` to `1.9%` (`-18` extra penalty points). Meanwhile `tests/test_v5_polyglot.py` is skipped as `too_large` (>260 KB).
  3. **Arbitrary MVC path-name penalties (`prism/defects.py:706-720`):** Penalizes `unit_band_pct < 30%` (up to `-28`) and `minor_pct < 35%` (up to `-15`). Because `infer_se_band` relies on directory/file names, non-MVC libraries classify ~80–92% of code as `MODEL` (Major). Even with **0 defects, 0 cycles, all 522 files**, Prism scores `D (48/100)` (`Structural F 41`); even removing all 244 `lang_tier*.py` files yields `C (64/100)`.
- **Honest Action (Open):** Fix `_collect_xray_sources` to sample evenly (`int(i * N / cap)`) and display sample coverage (`400/522 files`); strip/remove the authoritative `A-F` security grade claim from `assess_security_posture` (or replace it with factual, non-word-bag counts: AST scars, cycles, test coverage, and explicitly uncalibrated lexical stats). **Do not** tune cutoffs to manufacture an `A`.

### CHG-02 — "Trust-boundary detection flags static lookup tables and Markdown docs as critical security hotspots"
- **Source:** 2026-12-21 Triad Sprint.
- **Verdict:** **`CONFIRMED GAP`**.
- **Reproducer:**
  ```bash
  python3 -c "from prism.defects import assess_security_posture, _TRUST_BOUNDARY_CODE_RX; from pathlib import Path; print(_TRUST_BOUNDARY_CODE_RX.findall(Path('prism/lang_registry.py').read_text())); print(assess_security_posture({'a.md':'hi'})['trust_boundary_files'])"
  # Observed: ['tls', 'seccomp', 'sandbox']  |  trust_boundary_files: 1
  ```
- **Root Causes Verified:**
  1. `_TRUST_BOUNDARY_CODE_RX` (`prism/defects.py:385-390`) runs on raw source (comments and strings included) and matches bare words `tls`, `seccomp`, `sandbox`, `os.replace`, `chmod`. Thus `prism/lang_registry.py` becomes the #1 `TRUST-IO` hotspot (`risk=1.0`) because of extension tuple strings `'.tls'`, `'.seccomp'`, `'.sandbox'`.
  2. `is_tb = band in ("ARCH", "CONTRACT", "CONTROLLER") or ...` (`prism/defects.py:637`) treats every `.md` file (`ARCH` band) as a trust-boundary file — `45` of the `92` trust-boundary files on `2bbcd44` (`66/108` on `a5caff1`) are Markdown docs.
- **Honest Action (Open):** Strip comments and strings (`prism._comments.without_comments_and_strings`) before matching trust-boundary calls, exclude non-code `.md` docs from executable trust-boundary counts, and require call/import syntax rather than bare nouns.

### CHG-03 — "`prism_spectrum` linked files by English words in comments/strings; audit of `fix/spectrum-real-links`"
- **Source:** Claude branch `fix/spectrum-real-links` (`058e728`, `2bbcd44`) audited by Triad Sprint.
- **Verdict:** **`CONFIRMED GAP` on `origin/main` (`1b11e08`); SUBSTANTIALLY IMPROVED on `fix/spectrum-real-links` (`2bbcd44`, 56/56 targeted tests passing), WITH CONCRETE EDGE CASES TO FIX BEFORE MERGE**.
- **What `fix/spectrum-real-links` fixed:** Stopped Python and JS/TS modules from linking whenever a function name like `only` or `when` appeared in another file's text/comments/strings; added dynamic `import('./x')` handling; filtered `_build_symbol_graph` by file-level links; added `hidden_contracts` from git co-change (`touching_only=True`, `--full-diff`, `type_links`).
- **Remaining Reproduced Edge Cases on `2bbcd44` (Triad-verified):**
  1. **Comment/string false JS imports:** `_JS_IMPORT_STMT_RX` and `_JS_PACKAGE_IMPORT_RX` scan raw `txt` (so `// require('./x')` and `/*\nimport { nightRate } from '@acme/rates'\n*/` create false edges); `_JS_LAZY_IMPORT_RX` runs with `keep_strings=True` (so `const help = "import('./x')"` creates a false runtime edge); `import('./x' + env)` misparses as static `'./x'`; `import('./x').constructor` misclassifies as type-only.
  2. **Dynamic Python imports invisible (`B1`):** `prism/lang_registry.py` loads all `lang_tier*.py` via `importlib.import_module` strings -> `0` edges from `lang_registry.py` to `lang_tier12.py`/`lang_tier13.py`.
  3. **Re-export barrels drop symbol calls (`B2`):** `app.py -> pkg/__init__.py -> pkg/rates.py` produces `sym edges: []` because `_build_symbol_graph` checks only 1-hop `(p, q) in linked`.
  4. **Classic JS `"exports"` string bug (`B7`):** A non-module `.js` file with `"our exports are great"` matches `_JS_MODULE_RX` (`\bexports\b` on `keep_strings=True`) -> misclassified as `by_import=True`, dropping its real link.
  5. **Mega-commit gate bypass under `--relative`:** When `root` is a subdirectory (`prism`), `git log --relative --full-diff` hides out-of-subtree files so a >18-file repo commit (`38307a4`) passes `max_files_per_commit=18` (`commits_scanned=1` under `prism` vs `0` under `.`).
  6. **Additional verified nits:** `s = """hello"""` stripped as docstring on RHS (`isomers.py:196`); `import type { nightRate } from '@acme/rates'` omitted from `type_links` (bogus `hidden_contracts`); Windows drive-letter case (`C:\proj` vs `c:\proj`) triggers `"more than one project"` in `_changes_together`; `from b import rate` + `"only"` string creates false symbol edge `mainF -> b.py::only`; `eidophone.py` imports from `thermo` and `isomers` instead of spine `_comments.py`.

### CHG-04 — "Prism's self-audit scars are all false positives / scanner is broken"
- **Source:** External skepticism + 2026-12-21 Triad Sprint.
- **Verdict:** **`SPLIT VERDICT`** — **REFUTED** for `tarfile_extractall_no_filter` (true positives!), **CONFIRMED FALSE POSITIVES** for C++ `non_atomic_multi_write`, fuzzer PII, and `lab/continuation_paths.py`.
- **Receipts:**
  - **Refuted (True Positives):** `lab/evolution_matrix.py:1786,2452` (on `main`; `:937,1536` on `2bbcd44`) and `lab/haystack_benchmark.py:639` genuinely run unfiltered `tf.extractall(snap)` inside `except TypeError:` on Python <3.12 (Prism supports Python 3.10+). Fix: validate tar members or drop the unfiltered fallback.
  - **Confirmed False Positives (local `main` `a5caff1`):**
    - `scan_non_atomic_writes` flags C++ AST walkers (`native/kernels/ast_defects.hpp`, `ast_skeleton.hpp`, `ast_tarfile.hpp`) as needing SQL `FOR UPDATE` transactions because `_DB_WRITE_CALL_RX` matched 10 calls to in-memory hash-set helper `insert_cstr(`.
    - `native/bench/fuzz_stage6.py:8` (a scanner fuzzer) is flagged for PII redaction gaps and cross-store unlink/DB writes.
    - `lab/continuation_paths.py:4` is flagged for `untracked_synthetic_feedback_loop` despite not being an LLM training pipeline.

### CHG-05 — "244 `lang_tier*.py` files and '1,247 extractors / 5,900 suffixes' is padded sprawl"
- **Source:** External skepticism + 2026-12-21 Triad Sprint.
- **Verdict:** **`OVERCLAIMED (REAL CORE)`**.
- **Receipts:** `prism/` contains `78` core/lens Python files vs `244` `lang_tier*.py` regex modules (`75.8%` of `prism/*.py`). The 8 core extractors (Python, TS/JS, Rust, Go, Zig, C/C++/CUDA, SQL, Markdown) are real structural parsers, and `README.md:93-95` already notes the 1,247 lightweight extractors are shallower — but the 244 files bloat the repo, account for `97/135` "high-risk" posture hits on `2bbcd44`, swamp the 400-file X-Ray cap, and lack per-extractor quality metrics.
- **Honest Action (Open):** De-emphasize raw suffix counts in headlines, publish a structural vs. regex tier table backed by a drift-checking test, and consider isolating or collapsing repetitive regex tier tables out of the main `prism/` flat namespace.

### CHG-06 — "Physics, chemistry, biology, and music lenses (Gor'kov, FRET, IUPAC, psychoacoustics) are hand-waving numerology"
- **Source:** External skepticism + 2026-12-21 Triad Sprint.
- **Verdict:** **`OVERCLAIMED (REAL CORE)`**.
- **Receipts:** 12 metaphor-named modules (`furnace.py` 4,805L, `primes.py` 3,337L, `func_chem.py` 2,002L, `isomers.py` 1,504L, `thermo.py` 1,197L, `fluor.py` 1,156L, `stoich.py` 1,066L, `kinetics.py` 1,050L, `psycho.py` 785L, `resonance.py` 675L, `platonic_hz.py` 437L, `radiation.py` 322L = **18,336 lines**) live directly in `prism/`, and `README.md:82-85` markets them alongside core tools. Worse, core `eidophone.py` imported `_lang_family` from `thermo.py` and `_strip_comments_and_strings` from `isomers.py` instead of spine primitives.
- **Partial Refutation:** Dismissing the *entire* repo because of these modules is wrong — the Tier A core (`skeleton`, `hydrate`, `session`, `packet`, `log_filter`, `mcp_server`, AST `defects`, `prompt_lint`, `watchdog`, `replay`) functions cleanly without physics metaphors and passes independent unit/hydration tests.
- **Honest Action (Open):** Label Tier C lenses explicitly as experimental (done above and in `AGENTS.md`), move shared helpers (`_lang_family`, `_strip_comments_and_strings`) into the spine (`_comments.py` / `_lang_common.py`), and require any lens promoted to Tier A to beat a plain baseline on a reproducible benchmark.

### CHG-07 — "Prism's core compression, lossless hydration, `<1k` MCP schema, and zero-deps claims are hand-waving"
- **Source:** Generalized dismissal of Prism.
- **Verdict:** **`REFUTED`**.
- **Reproducible Proof:**
  - Zero external deps: `pytest -q tests/test_zero_deps.py` passes (blocks NumPy/SciPy and verifies stdlib-only imports).
  - Byte-exact hydration: `python3 -m prism.cli xray .` verifies `100.0%` exact line-span round-trip on live sampled symbols (`5.25x-6.30x` stub / `10.79x-11.31x` multiband on Prism itself; `README.md:63` explicitly caveats that tokens are `chars/4`, savings shrink with hydration, and token reduction is not agent resolve rate).
  - `<1k`-token MCP schema: enforced in CI (`.github/workflows/ci.yml`) across all 7 tools.
  - Real upstream bug catches: deterministic Python AST rules in `prism/_defects_*.py` have produced verified fixes documented with exact reproducers in [`docs/LESSONS_LEARNED.md`](LESSONS_LEARNED.md) and [`docs/proof_points/UPSTREAM_BUG_BRIEFS.md`](proof_points/UPSTREAM_BUG_BRIEFS.md).

### CHG-08 — "Docs, issue templates, version badges, and local branches contradict each other"
- **Source:** 2026-12-21 Triad Sprint.
- **Verdict:** **`CONFIRMED GAP` (partially fixed)**.
- **Receipts:**
  - `.github/ISSUE_TEMPLATE/proposal.yml:21` stated `(core stays stdlib + NumPy)` while `AGENTS.md` and `tests/test_zero_deps.py` enforce zero external deps — **FIXED** in `.github/ISSUE_TEMPLATE/proposal.yml`.
  - `README.md` still references `v0.17.0` badges/sections while `pyproject.toml`, `prism/__init__.py`, and `server.json` are `0.19.0` — **OPEN**.
  - Local `main` (`a5caff1`, `feat/native-engine`) diverged (`ahead 32, behind 91` vs `origin/main` `1b11e08`) with 40+ modified tracked files and 26 worktrees — **OPEN** (always pin clean commit SHAs when benchmarking or auditing).

### CHG-09 — "Real dependency cycle in `lab/cartography/gaps/` on local `main`"
- **Source:** `prism xray .` on local `main` (`a5caff1` dirty working tree).
- **Verdict:** **`CONFIRMED GAP`** (in `lab/`, not in `prism/` core).
- **Receipt:** `lab/cartography/gaps/audit.py <-> lab/cartography/gaps/experiment.py` (2-file cycle reported by `python3 -m prism.cli xray .`).

### CHG-10 — "`hydrate_spans` claims '100% byte-exact source hydration' but converts CRLF to LF and drops trailing newline"
- **Source:** 2026-12-21 Triad Sprint (GPT-6.3 Astra adversarial check on `CLM-03`, mechanically verified by Gemini Neon XHigh).
- **Pinned SHAs:** `2bbcd44` and `a5caff1`.
- **Verdict:** **`OVERCLAIMED (REAL CORE)`** — line-exact match holds, byte-exact claim fails on CRLF / final newline.
- **Reproducer:**
  ```bash
  python3 -c "from prism.skeleton import extract_skeleton, hydrate_spans; s='def f():\r\n    return 1\r\n'; evs=extract_skeleton(s,'a.py'); h=hydrate_spans(evs,{'a.py':s},[evs[0].event_id])[0].source; print(repr(s), '->', repr(h), h == s)"
  # Observed: 'def f():\r\n    return 1\r\n' -> 'def f():\n    return 1' False
  ```
- **Honest Action (Open):** Either preserve original line endings in `hydrate_spans` (using `split_source_lines(..., keepends=True)`) or narrow `README.md:22` from "100% byte-exact" to "100% exact line-span match (LF-normalized)".
