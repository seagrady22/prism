# Prism Evolution & Skeptic Matrix (`v0 → vN`)

> **Reproduce anytime:** `python3 -m lab.evolution_matrix --repo . --md-out docs/PRISM_EVOLUTION_MATRIX.md`
>
> Every cell below is measured live by checking out each historical git commit via isolated `git archive` into an ephemeral tempdir and running `python -P` against the exact same **20-language stratified corpus** + **26-probe adversarial skeptic battery** + **10-probe frontier capability suite** (zero external deps, zero LLM spend, zero cross-version import leakage).

---

## 1. Chronological `v0 → vN` Development & Language-Learning Matrix

| Epoch | SHA | Date | Skeptic Stage | Modules | Tiers | Suffixes | Cycles | Corpus Parsed | Multiband Ratio | 5-Turn KV | Security | Scanner | Invariants | Hardening | Frontier | Runners |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `v0_skeleton` | `8165b3b` | 2026-12-09 | `none` | 10 | 0 | 2 | 0 | 2/20 (10.0%) | 1.74× | — | 0/12 | 0/7 | 1/7 | **3.8%** | **0/10** | `—` |
| `v1_kv_polyglot` | `17d6f66` | 2026-12-09 | `none` | 5 | 0 | 9 | 0 | 5/20 (25.0%) | 1.20× | 7.10× | 0/12 | 0/7 | 2/7 | **7.7%** | **0/10** | `—` |
| `v2_dsp_mcp` | `15d4492` | 2026-12-13 | `claude-6w` | 30 | 2 | 89 | 1 | 7/20 (35.0%) | 1.09× | 7.74× | 2/12 | 0/7 | 3/7 | **19.2%** | **0/10** | `claude+gemini` |
| `v3_tier50` | `214fbff` | 2026-12-14 | `claude-6w` | 69 | 41 | 350 | 1 | 9/20 (45.0%) | 0.98× | 8.29× | 2/12 | 0/7 | 4/7 | **23.1%** | **0/10** | `claude+gemini` |
| `v4_tier100` | `9bd3beb` | 2026-12-14 | `claude-6w` | 119 | 91 | 926 | 1 | 10/20 (50.0%) | 0.97× | 8.44× | 2/12 | 0/7 | 4/7 | **23.1%** | **0/10** | `claude+gemini` |
| `v5_tier116_pre_opus` | `d8c008c` | 2026-12-14 | `claude-6w` | 135 | 107 | 1,433 | 1 | 11/20 (55.0%) | 0.97× | 8.55× | 2/12 | 0/7 | 3/7 | **19.2%** | **0/10** | `claude+gemini` |
| `v6_v031_post_opus` | `43f0306` | 2026-12-15 | `opus-skeptic` | 144 | 107 | 1,436 | 0 | 13/20 (65.0%) | 0.97× | 8.72× | 2/12 | 0/7 | 2/7 | **15.4%** | **0/10** | `claude+gemini` |
| `v7_tier244_pre_triad` | `fec1c31` | 2026-12-15 | `opus-pre-triad` | 263 | 235 | 5,701 | 1 | 15/20 (75.0%) | 0.89× | 9.15× | 2/12 | 0/7 | 3/7 | **19.2%** | **0/10** | `claude+gemini` |
| `v8_tier116_post_triad` | `56b1432` | 2026-12-15 | `triad-skeptic` | 144 | 107 | 1,436 | 0 | 13/20 (65.0%) | 0.96× | 8.74× | 12/12 | 7/7 | 7/7 | **100.0%** | **0/10** | `claude+gemini+codex` |
| `v9_united_main` | `829f756` | 2026-12-15 | `triad-skeptic` | 272 | 235 | 5,703 | 0 | 16/20 (80.0%) | 0.88× | 9.26× | 12/12 | 7/7 | 7/7 | **100.0%** | **0/10** | `claude+gemini+codex` |
| `v10_guard_tallies` | `697916e` | 2026-12-15 | `triad+adr0017` | 273 | 235 | 5,703 | 0 | 16/20 (80.0%) | 0.88× | 9.26× | 12/12 | 7/7 | 7/7 | **100.0%** | **3/10** | `claude+gemini+codex` |
| `v11_driver_fingerprints` | `f8dd319` | 2026-12-15 | `triad+audit` | 276 | 235 | 5,703 | 0 | 16/20 (80.0%) | 0.88× | 9.26× | 12/12 | 7/7 | 7/7 | **100.0%** | **6/10** | `claude+gemini+codex` |
| `v12_tier253_united` | `e7b6ddf` | 2026-12-15 | `triad+audit` | 285 | 244 | 5,900 | 0 | 20/20 (100.0%) | 0.83× | 9.55× | 12/12 | 7/7 | 7/7 | **100.0%** | **7/10** | `claude+gemini+codex` |
| `v13_fingerprints_v2` | `766d279` | 2026-12-15 | `triad+audit` | 285 | 244 | 5,900 | 0 | 20/20 (100.0%) | 0.83× | 9.55× | 12/12 | 7/7 | 7/7 | **100.0%** | **9/10** | `claude+gemini+codex` |
| `v14_lambdaphone` | `446675b` | 2026-12-15 | `triad+focus` | 286 | 244 | 5,900 | 0 | 20/20 (100.0%) | 0.83× | 9.55× | 12/12 | 7/7 | 7/7 | **100.0%** | **10/10** | `claude+gemini+codex` |

---

## 2. 2×2 Factorial Matrix: Language Breadth × Triad Skeptic Hardening

Isolates what **learning 640 more languages (`Tier-116 → Tier-244`)** did *alone*, what **3-way Triad skeptics (`GPT-6.3 Astra + Claude Fable 5.2 + Gemini 4 Neon`)** did *alone*, and what **uniting both** achieved:

| Cell | SHA | Suffixes | Corpus Parsed | Import Cycles | Security | Scanner | Invariants | Hardening | Runners |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| **Tier-116 × Pre-Triad** (`v0.3.1`) | `43f0306` | 1,436 | 65.0% | 0 | 2/12 | 0/7 | 2/7 | **15.4%** | `claude+gemini` |
| **Tier-244 × Pre-Triad** (`feat/prism-mcp`) | `fec1c31` | 5,701 | 75.0% | **1** | 2/12 | 0/7 | 3/7 | **19.2%** | `claude+gemini` |
| **Tier-116 × Post-Triad** (`56b1432`) | `56b1432` | 1,436 | 65.0% | 0 | 12/12 | 7/7 | 7/7 | **100.0%** | `claude+gemini+codex` |
| **Tier-244 × Post-Triad** *(United `main`)* | `829f756` | **5,703** | **80.0%** | **0** | **12/12** | **7/7** | **7/7** | **100.0%** | `claude+gemini+codex` |

### Key Factorial Takeaways
- **Scaling languages *without* skeptics (`v0.3.1 → feat/prism-mcp`):** `+4,265` suffixes and `+10.0%` corpus coverage, **but** hardening moved `+3.8%` and circular import cycles jumped by `+1`.
- **Triad skeptics *alone* (`v0.3.1 → 56b1432`):** hardening jumped **`+84.6%`** at `0` import cycles (plus `codex` / GPT-6.3 Astra runner).
- **Combined (`v0.3.1 → United main`):** `+4,267` suffixes, `+15.0%` corpus coverage, **`+84.6%`** hardening, and **`0`** cycle regression (`0` cycles across all 272 modules).

---

## 2b. Frontier Feature Progression Matrix (`v9 → HEAD`)

Tracks the 10 post-Triad architectural capabilities (ADR-0017 `GuardLedger`, `codex` replay backend, `PDN/1` driver notation + stop-brake preservation, SHA-256 MCP black-box ledger, road-stratified + sideband/3D-fold/blind-Fiedler fingerprints, Tier-253 + Core Heals #25–#29, and N-Lambdaphone task focusing):

| Capability Probe | `v9_united_main` | `v10_guard_tallies` | `v11_driver_fingerprints` | `v12_tier253_united` | `v13_fingerprints_v2` | `v14_lambdaphone` |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| `codex_replay_backend` | — | ✓ | ✓ | ✓ | ✓ | ✓ |
| `guard_ledger_adr0017` | — | ✓ | ✓ | ✓ | ✓ | ✓ |
| `guard_disqualify_fail_visible` | — | ✓ | ✓ | ✓ | ✓ | ✓ |
| `pdn1_driver_roundtrip` | — | — | ✓ | ✓ | ✓ | ✓ |
| `sha256_audit_ledger_tamper` | — | — | ✓ | ✓ | ✓ | ✓ |
| `road_stratified_fingerprints` | — | — | ✓ | ✓ | ✓ | ✓ |
| `tier253_and_core_heals` | — | — | — | ✓ | ✓ | ✓ |
| `pdn1_stop_brake_preservation` | — | — | — | — | ✓ | ✓ |
| `fingerprints_sideband_fold_fiedler` | — | — | — | — | ✓ | ✓ |
| `lambdaphone_task_focus` | — | — | — | — | — | ✓ |
| **Total Frontier Score** | **0/10** | **3/10** | **6/10** | **7/10** | **9/10** | **10/10** |

---

## 3. Feature Combination Ablation Matrix (Current `HEAD`, Same 20-Language Corpus)

| Pipeline Combination | Effective Tokens | Compression / Win | Savings | Details |
|---|---:|---:|---:|---|
| 1. Raw Source (baseline) | 1,067 | **1.00×** | 0.0% | 20 polyglot files, 65 symbols uncompressed |
| 2. Skeleton (addr-only) | 851 | **1.25×** | 20.2% | 1-line structural addresses with exact line spans |
| 3. 12-Band Multiband EQ | 1,286 | **0.83×** | -20.5% | Task-focused full bodies + band-compressed stubs/addrs |
| 4. Multiband + DSP Packet (compact, b=600) | 538 | **1.98×** | 49.6% | mode=skeleton, compact JSON envelope |
| 5. NIR Demand Pass + SummaryBlockCache | 168 | **6.35×** | 84.3% | 7/65 live nodes; 20/20 warm SQLite hits |
| 6. Frozen-Prefix 5-Turn Session (cached) | 179 | **9.55×** | 89.5% | vs naive 5-turn rerender (1710 tok), prefix_intact=True |
| 7. N-Lambdaphone Top-3 Focus + Multiband EQ | 323 | **3.30×** | 69.7% | focused 2/20 files (top1=core/engine.py) |

---

## 4. Live Multi-Model & Multi-Epoch Replay Matrix (GEX-Parallel Billing Benchmark)

Hermetic 1-commit snapshots (`git archive` + fresh `git init`, zero git history leakage) graded against public `O0` tests **and** sealed post-run `O1` holdout tests (`tests/test_billing_holdout.py`) encoding three production billing invariants (same-job double-shift fuel attribution + shop-code preservation, overnight shift-start dating, and ADR-0017 3-state graded exception parity):

| Model Backend | Prism Context | Prompt Tok | O0 Public | O1 Holdout | Turns | Elapsed | Input Tok | Cache Read | Cache Hit | Output Tok | Churn vs Gold | Watchdog |
|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| `claude` | `raw` | 338 | **PASS** | **PASS** | 7 | 58.83s | 14 | 227,802 | 89.3% | 7,076 | 0.44× | `ok` |
| `claude` | `v0_skeleton` | 859 | **PASS** | **PASS** | 7 | 61.84s | 14 | 228,837 | 89.3% | 6,420 | 0.40× | `ok` |
| `claude` | `v9_united` | 1,318 | **PASS** | **PASS** | 7 | 55.21s | 14 | 231,619 | 89.4% | 6,647 | 0.42× | `ok` |
| `codex` | `raw` | 338 | **PASS** | **PASS** | 2 | 44.72s | 5,942 | 79,597 | 93.1% | 1,224 | 0.31× | `ok` |
| `codex` | `v0_skeleton` | 859 | **PASS** | **PASS** | 2 | 36.3s | 6,385 | 68,101 | 91.4% | 1,142 | 0.33× | `ok` |
| `codex` | `v9_united` | 1,318 | **PASS** | **PASS** | 2 | 32.29s | 6,718 | 69,936 | 91.2% | 971 | 0.33× | `ok` |
| `agy` | `raw` | 338 | **FAIL** | **FAIL** | 6 | 94.67s | 33,470 | 82,371 | 71.1% | 11,058 | 0.00× | `trip (abort)` |
| `agy` | `v0_skeleton` | 859 | **PASS** | **PASS** | 7 | 121.12s | 35,662 | 134,736 | 79.1% | 14,372 | 0.62× | `warn (abort)` |
| `agy` | `v9_united` | 1,318 | **PASS** | **PASS** | 8 | 104.89s | 37,421 | 155,060 | 80.6% | 11,362 | 0.45× | `trip (abort)` |

---

## 4b. Live 50-File Haystack Showdown (`raw` vs `v9_whole_repo` vs `v14_lambdaphone`) + `v11`/`v13` Telemetry

> **Reproduce:** `python3 -m lab.haystack_benchmark [results.json] [audit.jsonl]`
>
> Section 4's 6-file benchmark hardcodes filenames in the prompt, so `v9` whole-repo skeletons and `v14` N-Lambdaphone focusing look nearly identical. `lab/haystack_benchmark.py` scales to a **50-file polyglot operations monorepo (`28,138` raw tokens)** across 9 sibling subsystems with **zero implementation filenames in the prompt**, organic git co-change commits, and 6 Tier-245..253 + C++20/Java Core-Heal probe files (`native/telemetry_guard.hpp`, `java/RateSchedule.java`, `hw/regs.systemrdl`, `mesh/pit_grade.aprepro`, `sim/aquifer.grdecl`, `wasm/contract.wai`).

### Context Compression, Focus Recall, & Polyglot Extraction (`v9` vs `v14`)

| Context Epoch | Mode | Raw Tok | Skeleton Tok | Full Prompt Tok | Files Included | Hidden Target Recall@5 | Tier-253 + Core-Heal Extraction |
|---|---|---:|---:|---:|---:|---:|---:|
| `v9_whole_repo` (`829f756`) | Whole-repo skeleton | 28,138 | 18,465 | 18,745 | 49 / 49 | 3/3 *(all 49 dumped)* | **1 / 6 (16.7%)** |
| `v14_lambdaphone` (`HEAD`) | 4-channel N-Lambdaphone (`bm25_lexical`, `norm_adj_d12`, `test_sibling`, `cosine_cochange`) + Multiband EQ | 28,138 | **2,286** *(8.08× smaller)* | **2,567** *(7.30× smaller)* | **7 / 49** | **3 / 3 (100%)** *(6.6× score cliff to #6 decoy)* | **6 / 6 (100.0%)** |

Top-5 N-Lambdaphone hits out of 50 files with zero filenames in the prompt: `tests/test_ops_public.py` (`1.491`), `ops/fuel/attribution.py` (`1.378`, bug #1), `ops/shared/types.py` (`1.203`, shared records), `ops/dispatch/shift_clock.py` (`1.049`, bug #2), `ops/billing/readiness_gate.py` (`0.982`, bug #3) — vs nearest lexical decoy `ops/fleet/shop_workorders.py` (`0.149`).

### Live 9-Arm Multi-Model Showdown Results (`claude`, `codex`, `agy`)

| Model Backend | Context Arm | Prompt Tok | O0 Public | O1 Holdout | Turns | Maneuvers (Brakes) | Elapsed | Uncached In | Cache Read | Cache Hit | Output Tok | Churn vs Gold | Watchdog |
|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `claude` | `raw` | 251 | **PASS** | **PASS** | 7 | 18 (0) | 48.32s | 14 | 216,734 | 88.5% | 5,810 | 0.48× | `ok` |
| `claude` | `v9_whole_repo` | 18,745 | FAIL* | FAIL* | 3 | 2 (0) | 19.33s | 4 | 79,601 | 59.1% | 1,991 | 0.00× | `ok` *(quota wall)* |
| `claude` | `v14_lambdaphone` | 2,567 | FAIL* | FAIL* | 1 | 0 (0) | 2.87s | 0 | 0 | 0.0% | 0 | 0.00× | `ok` *(quota wall)* |
| `codex` | `raw` | 251 | **PASS** | **PASS** | 2 | 6 (0) | 42.48s | 6,541 | 95,793 | 93.6% | 1,243 | 0.44× | `ok` |
| `codex` | `v9_whole_repo` | 18,745 | **PASS** | **PASS** | 2 | 5 (1) | 39.24s | 26,025 | 180,369 | 87.4% | 1,232 | 0.47× | `warn` |
| `codex` | `v14_lambdaphone` | **2,567** | **PASS** | **PASS** | 2 | **5 (0)** | 42.81s | **8,332** *(-68% vs v9)* | **91,932** *(-49% vs v9)* | **91.7%** | **1,203** | 0.47× | **`ok`** |
| `agy` | `raw` | 251 | **PASS** | **PASS** | 10 | 18 (4) | 136.81s | 38,795 | 142,214 | 78.6% | 16,416 | 0.64× | `trip (abort)` |
| `agy` | `v9_whole_repo` | 18,745 | **PASS** | **PASS** | 7 | 17 (4) | 151.27s | 62,268 | 254,478 | 80.3% | 16,111 | 0.61× | `warn (abort)` |
| `agy` | `v14_lambdaphone` | **2,567** | **PASS** | **PASS** | 10 | **17 (3)** | **134.31s** *(-17.0s vs v9)* | **48,379** *(-22% vs v9)* | **229,426** *(-10% vs v9)* | **82.6%** *(best)* | **14,013** *(-13% vs v9 / -15% vs raw)* | **0.45×** *(sharpest)* | `trip (abort)` |

*\*Honest note on `claude`:* `v9_whole_repo`'s `18,745`-token prompt pushed `claude` into the weekly account quota wall mid-run (turn 3, `59.1%` cache hit), immediately terminating both `claude__v9_whole_repo` and the subsequent `claude__v14_lambdaphone` arm (`0` output tokens in `2.87s`).

### Live `v11` + `v13` Telemetry (`PDN/1`, Blind Fiedler Axis, SHA-256 Black-Box Ledger)

- **SHA-256 Audit Ledger (`v11`):** `verify_audit_chain` verified `ok=True`, `9/9` valid hash-chained records (`head_sha256=289398906beaabbe...`).
- **Blind Fiedler Verb Axis (`v13`, `drop_introns=True`):** Converged with `lambda_2 = 1.2313` (residual `3.91e-13`), separating host actions strictly by structural role: `EDT (-0.4593) — RD (-0.1172) — GRP (+1.0000)`.
- **Observed Model Driving Idioms (`PDN/1`):**
  - `codex` (`v14`): `SH->ok×2 -> EDT[f3]->ok -> SH->ok×2` — batches all 3 module edits into one `EDT[f3]` call, `0` brakes, `SH->SH` (7), `SH->EDT` (3), `EDT->SH` (3).
  - `claude` (`raw`): `SH -> GRP -> SH -> RD[f1]×4 -> GRP -> SH -> EDT[f1]×6 -> SH` — `18` surgical single-file maneuvers, `0` brakes, `EDT->EDT` (5), `RD->RD` (3).
  - `agy` (`v14`): `RD[f1]×5 -> SH->ok -> EDT[f1]×3 -> SH->err×2 -> SH->ok×2 -> SH->err -> RD[f1]×3` — `17` maneuvers (`3` brakes, down from `4` on `raw`/`v9`), re-reading files 3× after editing (`RD->RD` bigram = 18 across 3 trips).

### Honest Audit: Why `v11–v14` Were Not Yet Visible — And How They Are Now Wired

1. **`v14` (`prism/lambdaphone.py`) had zero production callers (`RESOLVED`):** Originally only exported by `prism/__init__.py` and unit tests; **now wired** into `prism/mcp_server.py` (`tool_prism_packet` auto-focuses directory inputs via Blue-Team-sanitized candidates + optional `focus_top_k`, keeping `tools/list` at `987.2 < 1000` tok), `prism/tag_team.py` (`plan_tag_team` auto-focuses large directories + `--focus`/`--no-focus` CLI flags), `prism/replay.py` (`ReplayArm(use_prism=True)` auto-focuses when `prism_paths` is empty/directory), `prism/cli.py` (`prism focus [repo] --task "..."`), and `prism/driver_lang.py` (`+fk{N}` PDN/1 knob). Verified live on Prism's own 288-module `prism/` package: `prism_packet(paths=["prism"])` narrows `288 -> 8` files (`79,808 -> 2,458` tok, `32.47×` / `96.9%` saved).
2. **`v11` + `v13` observability & replay `prism_available` flag (`PARTIALLY RESOLVED`):** `prism/replay.py` now threads `prism_available=arm.use_prism` (and Stage-2 `stage2_use_prism`) into all three stream parsers (`claude`, `agy`, `codex`), enabling `!bypass` detection and `path_hashes` 3D fold contacts on replay traces. Live closed-loop steering from fingerprints into runtime routing remains future work.
3. **`v10` (`GuardLedger`) CLI auto-discovery (`RESOLVED`); `v12` (`Tier-253`):** `run_repo_xray` (`prism/cli.py`) now auto-loads `<repo>/.prism_hub/guard_ledger.json` (or `--guard-ledger PATH`), fails visibly on corrupt ledgers, and passes the ledger to `scan_python_defects` and `scan_eval_grader_scars`. `v12`'s `6/6` vs `1/6` jump naturally activates on Tier-245..253 and C++20/Java Core-Heal repos.
4. **Why `raw` stayed close to `v14` on this specific prompt:** Naming `tests/test_ops_public.py` gave `raw` a free 1-hop import pointer to all 3 target modules. On 500+ file repos without a single test file naming every target—now with `v14` live inside `prism_packet` and `tag_team`—`N-Lambdaphone` removes the multi-turn blind grep/read tax outright.

---

## 5. Structural Parallels: GEX Live Billing Lessons Learned ↔ Prism Evolution

Comparing GEX's live GPS-first billing & fuel attribution program (`WA_BILLING.md`, `fuel.md`, `ADR 0007`, `ADR 0017`) against Prism's `v0 → v9` trajectory reveals seven exact engineering isomorphisms:

| # | GEX Live Billing Lesson | Exact Prism `v0 → v9` Parallel | Operational Principle |
|---|---|---|---|
| **1** | **Circular Parity Illusion (`ADR 0007`):** `347/697` GPS caches froze at `04:32`, making `93–99%` of the `~94%` parity rate LoadTraxx taps agreeing with themselves. | **Mirror-Oracle Tests:** `v0.3.1` had `528` passing tests yet only `15.4%` adversarial hardening (`splitlines()` tests asserted the bug; `0`-sample hydration reported `100.0%`). | Break circularity with independent witnesses (`--explain` traces in GEX; cross-family Triad skeptics in Prism). |
| **2** | **3-State Readiness & Graded Exceptions (`ADR 0017`):** Chasing `100%` exact parity overfits noise; pass on `exact` OR `excepted_confirmed`, and **disqualify any exception contradicted more than confirmed**. | **Honest Passthrough & Bounded Modes:** Tiny 8-line files compress at `0.87×` (chrome > body); Prism exposes `raw_passthrough`, `NO_FIX_SPECIFIED`, `fiedler_converged=False`, and `unverified_writable_workers` instead of faking green. | Replace binary pass/fail with `exact / confirmed-exception / missed`, and continuously grade your own exception rules against reality. |
| **3** | **Vocabulary Drift & Residual Collapse (`wa_site_config`):** Unnamed dumps (`Goodfellow`, `Levin Rd`) collapsed into residual `jobsite` (`1,049 → 0` rows); topping up site vocabulary lifted WE 9/05 from `86.4% → 98.8%` on identical data. | **Tier-0 → Tier-244 Scaling & Residual `MODEL`:** Adding `5,703` suffixes lifted corpus coverage `12.5% → 100.0%`; `infer_se_band(sig_clean)` silently dropped `105` tiers into residual `MODEL`; Linux `.config` swallowed XML `App.config` (dual-role site analog). | Missing vocabulary looks like bad detection; make unknown destinations/extensions fire a visible alarm (`NEW DUMP?` / unparsed-file ledger) and disambiguate dual-role identities explicitly. |
| **4** | **Compensating Aggregates Hide Unit Errors:** Job `2005` showed a `101.6%` median while swinging `71.9–120.2%` (`58.8%` truck-day exact); unbilled load estimates fell `$593k → $422k → $145k → 0/80` on sampling. | **Headline Ratios vs Per-Unit Truth:** Unweighted `8.03×` mean vs `4.32×` token-weighted aggregate; `-16%` C++ `-O2` mean driven by `07_dispatch` (`+3.45%` without it). | Never report a single aggregate without its per-unit distribution and sample test (`truck-day exactness` in GEX; per-probe scorecards + 2×2 factorials in Prism). |
| **5** | **Money as Memory (`ADR 0007`):** Work = allocation, billable row = `unique_ptr` owner, GPS/taps/tickets = `weak_ptr` witnesses; GC sweeps post-week while Rust prevents leaks at creation time. | **Tokens as Memory:** `FrozenPrefixSession` = `unique_ptr` KV owner (`0.10×` read), `backward_demand_pass` (Mesa NIR DCE) = dead-cycle collector, `TrajectoryWatchdog` + `verdict: FAULT` halt = creation-time sanitizer. | Move checks left from post-hoc bill audits (`GC`) to in-flight creation-time guards (`Rust` / Watchdog / `pre_gate`). |
| **6** | **Shadow Program + Sealed Holdout (`wa_shadow_daily.py`, `wa_layer1_tune.py`, `pre_gate.py`):** Nightly shadow diffs + sealed holdout splits (`GEX_TUNE_UNSEAL=1`) + local pre-gate lifted first-run green rate `44% → 68%`. | **Hermetic Counterfactual Replay (`prism/replay.py`, `evolution_matrix.py`):** 1-commit `git archive` sandboxes + post-run `O1` holdout test injection measure real solve rates without git-history leakage or overfitting. | Keep a sealed holdout set outside the agent/tuner's view and run shadow comparisons continuously before flipping production switches. |
| **7** | **One Home Per Identity & Fail-Visible (`gex.resolve.*`, `fuel.md`):** Every detection miss traced to two homes disagreeing (place, job, clock, pattern names); `unchecked` contracts stay `unchecked`, never `no`. | **Zero-Cycle Leaf Core (`prism/skeleton_types.py`):** Major Triad bugs were two homes disagreeing (`splitlines` vs `split_source_lines`, status vs baton, delay tap vs deltas, 128-module cycle). Unifying in one leaf module yielded `0` cycles across `272` modules. | Every cross-cutting identity (clock, line-splitter, path normalizer, exception vocabulary) gets exactly one leaf module enforced by a mechanical test. |
