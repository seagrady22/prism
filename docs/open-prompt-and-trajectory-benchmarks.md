# Open Prompt, Trajectory & Rabbit-Hole Benchmarks (`82,745` Public Rows)

Reproducible empirical measurements using Prism's zero-dependency engine (`prism.skeleton`, `prism.dsp_fx`, `prism.log_filter`, `prism.prompt_lint`, `prism.watchdog`, and `prism.replay`) across **four public, ungated Hugging Face datasets**:

| Dataset | Slice Analyzed | Ground-Truth Signal |
|---|---:|---|
| `allenai/WildChat-1M` (Shard 0) | `59,855` chats (`13,685` EN multi-turn) | Human turn steering & expansion |
| `lmarena-ai/arena-human-preference-140k` (Shard 0) | `19,377` battles (`7,380` EN decisive) | Blind human A/B `winner` |
| `SWE-bench/SWE-smith-trajectories` (`tool` Shard 0) | `3,013` runs (`1.34B` cum. input tok) | `resolved` (`1,412` pass / `1,601` fail) |
| `princeton-nlp/SWE-bench_Verified` (Full `test`) | `500` GitHub issues | Gold `patch` + human `difficulty` |

---

## 1. Coding-Agent Rabbit-Hole Cliff (`SWE-smith`, $n = 3,013$)

Across `3,013` multi-turn coding-agent runs (`1,341.8M` cumulative input tokens):
- **`66.4%` (`891.4M` tok)** of all cumulative compute went to **unresolved failures** vs. **`33.6%` (`450.3M` tok)** on resolved runs ($p = 7.30 \times 10^{-35}$).
- **Turn-count curve:**

| Assistant Turns | Runs ($n$) | Resolve Rate | Median Cum. Burn (tok) | Late-Half Asst Novelty |
|---|---:|---:|---:|---:|
| `<= 10` turns | `115` | `28.7%` | `39,031` | `55.0%` |
| **`11–20` turns** | **`1,004`** | **`59.3%`** | **`109,712`** | **`42.0%`** |
| `21–35` turns | `1,065` | `51.2%` | `273,862` | `29.0%` |
| `36–50` turns | `472` | `31.6%` | `586,344` | `22.0%` |
| **`> 50` turns** | **`357`** | **`25.2%`** | **`1,463,932` (`13.3×`)** | **`13.0%`** |

- **Stuck tool loops (`Jaccard >= 0.70`, $p = 1.46 \times 10^{-10}$):** `0` loops = **`49.9%`** resolved (`n=2,290`), `1` loop = `43.4%` (`n=378`), `>= 2` loops = **`30.7%`** (`n=345`).
- **Simulated `prism.watchdog` Circuit Breaker (`30` turns OR `>= 2` stuck loops):** Cuts total cumulative burn **`-45.4%`** (`1,341.8M → 733.0M` tok) and reduces tokens per resolved ticket **`-24.1%`** (`950,267 → 721,469` tok/resolved).
- **Prism compression on trajectories (`120`-run sample):** `prism.log_filter` compresses tool-output streams **`20.71×`** (`719,773 → 34,761` tok, `95.2%` saved); Skeleton + Split-Band De-Esser compresses `40` full trajectories **`8.11×`** (`87.7%` saved).

---

## 2. Verbosity Bias & The `11×` De-Esser Override (`LMArena-140k` + `WildChat-1M`)

- **Blind human length bias (`LMArena`, $n = 7,380$ EN decisive battles):** Longer replies win **`60.0%`** overall (`825t` vs. `643t`) and **`58.2%`** on coding prompts (`n=2,529`). When the prompt explicitly asks for brevity/De-Esser (`n=276`), length bias vanishes (**`51.1%`**) and winning length drops **`-42%` (`825t → 481t`)**.
- **WildChat Turn-1 De-Esser (`n = 903` vs. `12,782`):** Median assistant expansion (`out/in`) drops **`11×`** (`7.93× → 0.72×`, Mann-Whitney $p = 3.40 \times 10^{-205}$).
- **WildChat long-thread novelty collapse (`>= 8` turns, $n = 600$):** Assistant new-concept novelty drops **`71.7% → 48.0%`** between the first and second halves.

---

## 3. Prose-Carrier Vocoder Truth Deficit (`SWE-bench Verified`, $n = 500$)

Running `prism.prompt_lint` + `vocoder_cross_synth(..., carrier_mode="prose")` across all `500` issues paired with their gold patches:
- **`prompt_blind_spots` (`f_gold_diff - f_issue_prompt`) vs. human difficulty:** `<15 min` = `0.88` (`n=194`) → `15–60 min` = `1.41` (`n=261`) → `1–4 hr` = `3.71` (`n=42`) → `>4 hr` = `6.67` (`n=3`), **Spearman $\rho = +0.367$, $p = 2.28 \times 10^{-17}$**.
- **Maintainer follow-up hints (`n = 335`):** Reduced average blind spots `1.56 → 1.30`, eliminating `>= 1` blind spot in `22.7%` of issues for `+185` median tokens.

---

## 4. Tools Built From These Findings

- **`python3 -m prism.prompt_lint`** — Zero-dependency pre-flight linter for the 4-part Signal-Dense Prompt Contract (`Anchor` · `Passband` · `Stopband` · `De-Esser`), with optional `--diff` prose-carrier vocoder audit.
- **`python3 -m prism.watchdog`** — Live rabbit-hole circuit breaker tracking rolling assistant novelty, consecutive tool-output Jaccard loops, and cumulative input burn, emitting a 6-line **State-Packet Reset** or `<=55`-token **3-Option Escalation Card**.
- **`python3 -m prism.replay`** — Isolated detached-worktree counterfactual prompt-token ablation harness for comparing modified prompts + Prism pre-compression live against any git `base_commit` and mechanical `--verify-cmd`.
