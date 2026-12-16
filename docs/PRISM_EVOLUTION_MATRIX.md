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
