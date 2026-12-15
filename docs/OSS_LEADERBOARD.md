# Prism Open-Source Leaderboards (Live Baseline)

Updated after every open-source scan & PR sprint. Every number below is measured directly by `prism xray` / `prism/llm_anatomy.py` / `gh pr view` (token counts use Prism's deterministic `UTF-8 bytes / 4` estimator).

---

## 1. Upstream Bug-Fix PR Leaderboard (`seagrady22`)

| # | Upstream Repo | PR | Bug Class | Diff | Status |
|---:|---|---|---|---|---|
| 1 | `allenai/dolma` | [#321](https://github.com/allenai/dolma/pull/321) | `pii_regex_unescaped_backspace` (`\b` → `\x08`) | `+1 / -1` | Open (2026-12-13) |
| 2 | `EleutherAI/lm-evaluation-harness` | [#4855](https://github.com/EleutherAI/lm-evaluation-harness/pull/4855) | `unsandboxed_code_execution` (raw `eval(lhs)` on model output) | `+13 / -3` | Open (2026-12-13) |
| 3 | `SWE-bench/SWE-bench` | [#742](https://github.com/SWE-bench/SWE-bench/pull/742) | `unsandboxed_code_execution` (`shell=True` command injection) | `+3 / -11` | Open (2026-12-13) |

*Duplicate PRs checked & avoided:* `openai/simple-evals` (`browsecomp_eval.py` already has open PRs `#67`, `#93`).

---

## 2. Repo Architectural Health Leaderboard (Eidophone Spectral Audit)

Ranked from cleanest acyclic DAG to highest cycle & untested-hub debt:

| Rank | Repository | Vertex | Nodes / Tests | Rootless Cycles (Nodes) | Untested Hubs (`deg >= 4`) | Fiedler $\lambda_1$ | Eigengap $K^*$ |
|---:|---|---|---:|---:|---:|---:|---:|
| 1 | `huggingface/datatrove` | `dataset` | 128 / 75 | **0 (`0`)** | **0** | `0.01865` | 4 |
| 2 | `princeton-nlp/SWE-bench` | `eval` | 80 / 29 | **0 (`0`)** | **2** | `0.04028` | 7 |
| 3 | `EleutherAI/lm-evaluation-harness` | `eval` | 750 / 54 | **1 (`3`)** | **10** | `0.02239` | 2 |
| 4 | `allenai/OLMo` | `model` | 390 / 23 | **1 (`4`)** | **15** | `0.07324` | 4 |
| 5 | `allenai/dolma` | `dataset` | 78 / 39 | **2 (`6`)** | **15** | `0.08522` | 3 |
| 6 | `UKGovernmentBEIS/inspect_ai` | `eval` | 963 / 837 | **11 (`54`)** | **15** | `0.07997` | 5 |

---

## 3. Lossless Compression & Information-Density Leaderboard

All rows verified at **`0` disjoint span violations** and **`100.0%` exact lossless line-span hydration**:

| Rank | Corpus / Repo Slice | Files | Raw Tokens | Stub Ratio | Multiband Ratio | Reducible Boilerplate |
|---:|---|---:|---:|---:|---:|---:|
| 1 | `20 arXiv Technical Reports (.wp.txt)` | 20 | 670,687 | **21.11×** | **13.28×** | 95.3% |
| 2 | `karpathy/llm.c` | 84 | 296,908 | **6.38×** | **7.21×** | 84.3% |
| 3 | `allenai/OLMo` | 242 | 1,466,863 | **6.05×** | **7.50×** | 83.5% |
| 4 | `allenai/dolma` | 232 | 281,364 | **3.31×** | **4.35×** | 69.8% |
| 5 | `EleutherAI/lm-evaluation-harness` | 298 | 224,856 | **2.01×** | **2.76×** | 50.2% |

---

## 4. Refresh Check (Run Between OSS Sprints)

```bash
# Check live status (OPEN / MERGED / CLOSED / comments) on all open upstream PRs
GH_TOKEN="$(gh auth token --user seagrady22)" gh search prs --author=seagrady22 --sort=updated --limit 25
```
