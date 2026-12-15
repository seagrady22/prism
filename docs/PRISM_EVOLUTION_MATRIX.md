# Prism Evolution & Skeptic Matrix (`v0 → vN`)

> **Reproduce anytime:** `python3 -m lab.evolution_matrix --repo . --md-out docs/PRISM_EVOLUTION_MATRIX.md`
>
> Every cell below is measured live by checking out each historical git commit via isolated `git archive` into an ephemeral tempdir and running `python -P` against the exact same **16-language stratified corpus** + **26-probe adversarial skeptic battery** (zero external deps, zero LLM spend, zero cross-version import leakage).

---

## 1. Chronological `v0 → vN` Development & Language-Learning Matrix

| Epoch | SHA | Date | Skeptic Stage | Modules | Tiers | Suffixes | Cycles | Corpus Parsed | Multiband Ratio | 5-Turn KV | Security | Scanner | Invariants | Hardening | Runners |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `v0_skeleton` | `8165b3b` | 2026-12-09 | `none` | 10 | 0 | 2 | 0 | 2/16 (12.5%) | — | — | 0/12 | 0/7 | 1/7 | **3.8%** | `—` |
| `v1_kv_polyglot` | `17d6f66` | 2026-12-09 | `none` | 5 | 0 | 9 | 0 | 5/16 (31.2%) | 1.20× | 7.10× | 0/12 | 0/7 | 2/7 | **7.7%** | `—` |
| `v2_dsp_mcp` | `15d4492` | 2026-12-13 | `claude-6w` | 30 | 2 | 89 | 1 | 7/16 (43.8%) | 1.09× | 7.74× | 2/12 | 0/7 | 3/7 | **19.2%** | `claude+gemini` |
| `v3_tier50` | `214fbff` | 2026-12-14 | `claude-6w` | 69 | 41 | 350 | 1 | 9/16 (56.2%) | 0.98× | 8.29× | 2/12 | 0/7 | 4/7 | **23.1%** | `claude+gemini` |
| `v4_tier100` | `9bd3beb` | 2026-12-14 | `claude-6w` | 119 | 91 | 926 | 1 | 10/16 (62.5%) | 0.97× | 8.44× | 2/12 | 0/7 | 4/7 | **23.1%** | `claude+gemini` |
| `v5_tier116_pre_opus` | `d8c008c` | 2026-12-14 | `claude-6w` | 135 | 107 | 1,433 | 1 | 11/16 (68.8%) | 0.97× | 8.55× | 2/12 | 0/7 | 3/7 | **19.2%** | `claude+gemini` |
| `v6_v031_post_opus` | `43f0306` | 2026-12-15 | `opus-skeptic` | 144 | 107 | 1,436 | 0 | 13/16 (81.2%) | 0.97× | 8.72× | 2/12 | 0/7 | 2/7 | **15.4%** | `claude+gemini` |
| `v7_tier244_pre_triad` | `fec1c31` | 2026-12-15 | `opus-pre-triad` | 263 | 235 | 5,701 | 1 | 15/16 (93.8%) | 0.89× | 9.15× | 2/12 | 0/7 | 3/7 | **19.2%** | `claude+gemini` |
| `v8_tier116_post_triad` | `56b1432` | 2026-12-15 | `triad-skeptic` | 144 | 107 | 1,436 | 0 | 13/16 (81.2%) | 0.96× | 8.74× | 12/12 | 7/7 | 7/7 | **100.0%** | `claude+gemini+codex` |
| `v9_united_main` | `829f756` | 2026-12-15 | `triad-skeptic` | 272 | 235 | 5,703 | 0 | 16/16 (100.0%) | 0.88× | 9.26× | 12/12 | 7/7 | 7/7 | **100.0%** | `claude+gemini+codex` |

---

## 2. 2×2 Factorial Matrix: Language Breadth × Triad Skeptic Hardening

Isolates what **learning 640 more languages (`Tier-116 → Tier-244`)** did *alone*, what **3-way Triad skeptics (`GPT-6.3 Astra + Claude Fable 5.2 + Gemini 4 Neon`)** did *alone*, and what **uniting both** achieved:

| Cell | SHA | Suffixes | Corpus Parsed | Import Cycles | Security | Scanner | Invariants | Hardening | Runners |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| **Tier-116 × Pre-Triad** (`v0.3.1`) | `43f0306` | 1,436 | 81.2% | 0 | 2/12 | 0/7 | 2/7 | **15.4%** | `claude+gemini` |
| **Tier-244 × Pre-Triad** (`feat/prism-mcp`) | `fec1c31` | 5,701 | 93.8% | **1** | 2/12 | 0/7 | 3/7 | **19.2%** | `claude+gemini` |
| **Tier-116 × Post-Triad** (`56b1432`) | `56b1432` | 1,436 | 81.2% | 0 | 12/12 | 7/7 | 7/7 | **100.0%** | `claude+gemini+codex` |
| **Tier-244 × Post-Triad** *(United `main`)* | `829f756` | **5,703** | **100.0%** | **0** | **12/12** | **7/7** | **7/7** | **100.0%** | `claude+gemini+codex` |

### Key Factorial Takeaways
- **Scaling languages *without* skeptics (`v0.3.1 → feat/prism-mcp`):** `+4,265` suffixes and `+12.6%` corpus coverage, **but** hardening moved `+3.8%` and circular import cycles jumped by `+1`.
- **Triad skeptics *alone* (`v0.3.1 → 56b1432`):** hardening jumped **`+84.6%`** at `0` import cycles (plus `codex` / GPT-6.3 Astra runner).
- **Combined (`v0.3.1 → United main`):** `+4,267` suffixes, `+18.8%` corpus coverage, **`+84.6%`** hardening, and **`0`** cycle regression (`0` cycles across all 272 modules).

---

## 3. Feature Combination Ablation Matrix (Current `HEAD`, Same 16-Language Corpus)

| Pipeline Combination | Effective Tokens | Compression / Win | Savings | Details |
|---|---:|---:|---:|---|
| 1. Raw Source (baseline) | 987 | **1.00×** | 0.0% | 16 polyglot files, 55 symbols uncompressed |
| 2. Skeleton (addr-only) | 715 | **1.38×** | 27.6% | 1-line structural addresses with exact line spans |
| 3. 12-Band Multiband EQ | 1,136 | **0.87×** | -15.1% | Task-focused full bodies + band-compressed stubs/addrs |
| 4. Multiband + DSP Packet (compact, b=600) | 514 | **1.92×** | 47.9% | mode=skeleton, compact JSON envelope |
| 5. NIR Demand Pass + SummaryBlockCache | 168 | **5.88×** | 83.0% | 7/55 live nodes; 16/16 warm SQLite hits |
| 6. Frozen-Prefix 5-Turn Session (cached) | 164 | **9.27×** | 89.2% | vs naive 5-turn rerender (1515 tok), prefix_intact=True |
