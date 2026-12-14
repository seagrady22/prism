# Prism LLM Anatomy: Reproducible Audit of 21 Open AI Repos & 20 Technical Reports

> **Why this audit exists:** Frontier LLM development treats **Model Architectures**, **Training Data Pipelines**, and **Evaluation Harnesses** as three disconnected repos. Using Prism's zero-dependency analyzer (`prism/llm_anatomy.py` + `prism/eidophone.py` + `prism/autocomplete.py`), we analyzed all three vertices together as a coupled **`Model ↔ Dataset ↔ Eval` Triad**—strictly on open-access public repos and arXiv PDFs, with zero LLM calls and zero third-party runtime dependencies.

---

## Reproducing Every Number Locally (~2 Minutes)

```bash
# 1. Fetch the 21 public GitHub repos + 20 arXiv PDFs -> .wp.txt (stored outside git)
python3 scripts/llm_corpus_ingest.py --out /tmp/llm_prism_corpus

# 2. Run the full 5-experiment Prism audit -> audit_results.json
python3 scripts/run_llm_anatomy_audit.py

# Or X-Ray any single open-source repo in 2 seconds:
prism xray /path/to/any/llm-or-eval-repo --llm
```

---

## Corpus Summary (`manifest.json`)

- **21 public GitHub repos** (`20` unique commit SHAs; `QwenLM/Qwen2.5` aliases `QwenLM/Qwen3` at `7a2f61ff`; `28,157` files on disk):
  - **Model (10):** `allenai/OLMo`, `deepseek-ai/DeepSeek-V3`, `deepseek-ai/DeepSeek-R1`, `QwenLM/Qwen2.5`, `QwenLM/Qwen3`, `meta-llama/llama-models`, `google-deepmind/gemma`, `mistralai/mistral-inference`, `karpathy/llm.c`, `ggml-org/llama.cpp`.
  - **Dataset (5):** `allenai/dolma`, `huggingface/datatrove`, `togethercomputer/RedPajama-Data`, `EleutherAI/the-pile`, `bigcode-project/starcoder2`.
  - **Eval (6):** `EleutherAI/lm-evaluation-harness`, `openai/simple-evals`, `princeton-nlp/SWE-bench`, `LiveCodeBench/LiveCodeBench`, `UKGovernmentBEIS/inspect_ai`, `evalplus/evalplus`.
- **20 open-access arXiv technical reports** (`820` PDF pages extracted to `.wp.txt`, `670,687` raw tokens): OLMo, OLMo 2, DeepSeek-V3, DeepSeek-R1, Qwen2.5, Qwen3, Llama 3, Gemma 2, Gemma 3, Mistral 7B, Mixtral, Chinchilla, Dolma, FineWeb, The Pile, StarCoder 2 / Stack v2, RedPajama, SWE-bench, LiveCodeBench, EvalPlus.

---

## Finding 1: Pre-Training & Eval Corpora Are `56–95%` Reducible Boilerplate

Measured across `876` files (`12,166` skeleton events, `2,940,678` raw tokens, **`0` disjoint span violations**, **`100.0%` verified lossless line-span hydration**):

| Slice | Files | Raw Tokens | Stub Tokens | Stub Ratio | Multiband Ratio | Reducible Boilerplate |
|---|---:|---:|---:|---:|---:|---:|
| `allenai/OLMo` | 242 | 1,466,863 | 242,507 | **6.05×** | **7.50×** | 83.5% |
| `karpathy/llm.c` | 84 | 296,908 | 46,505 | **6.38×** | **7.21×** | 84.3% |
| `allenai/dolma` | 232 | 281,364 | 85,016 | **3.31×** | **4.35×** | 69.8% |
| `EleutherAI/lm-evaluation-harness` | 298 | 224,856 | 111,881 | **2.01×** | **2.76×** | 50.2% |
| `20 arXiv Technical Reports (.wp.txt)` | 20 | 670,687 | 31,767 | **21.11×** | **13.28×** | 95.3% |
| **COMBINED** | **876** | **2,940,678** | **517,676** | **5.68×** | **7.86×** | **82.4%** |

*By language:* `.wp.txt` **`21.11×`** · `.yaml/.yml` **`13.37×`** · `.c` **`8.23×`** · `.cu/.cuh` **`6.29×`** · `.md` **`5.23×`** · `.rs` **`4.97×`** · `.h/.hpp` **`2.93×`** · `.cpp` **`2.70×`** · `.py` **`2.28×`** · `.sh` **`1.69×`**.  
*By 12-band engineering bucket:* `TYPES` (`32.94%` of tokens, `14.82×` stub) and `CONTROLLER` (`22.53%`, `8.40×`) hold the most repetitive scaffolding, while `CONTRACT` (prompt/tool wire schemas) compresses only `1.18×`—confirming that interface contracts carry the highest token density.

---

## Finding 2: `98.45%` Saturation Ratio & `91` Verified Eval Grader Scars

### Full-Directory YAML Saturation (`EleutherAI/lm-evaluation-harness/lm_eval/tasks/`)
Scanning all **`13,988`** YAML task definitions without sampling bias (`audit_yaml_task_saturation`):
- **Saturated / contaminated benchmarks:** **`4,685` YAMLs (`33.49%` of the entire harness)** — `MMLU` (`3,974`), `PIQA` (`553`), `ARC` (`61`), `HellaSwag` (`41`), `BoolQ` (`19`), `GSM8K` (`15`), `WinoGrande` (`10`), base `HumanEval` (`9`), `TriviaQA` (`3`).
- **Frontier contamination-resistant benchmarks:** **`74` YAMLs (`0.53%`)** — `MMLU-Pro` (`49`), `GPQA` (`19`), `EvalPlus` (`3`), `AIME` (`3`), `SWE-bench` (`0`), `LiveCodeBench` (`0`).
- **Saturated vs. frontier-resistant ratio:** **`4,685 : 74` (`98.45%` saturated)**.

### Stage-1 Eval Grader Scars (`scan_eval_grader_scars`, `1,967` files across 6 harnesses)

| Eval Harness | Scars | Critical / High Highlights (Eyewitness-Verified) |
|---|---:|---|
| `EleutherAI/lm-evaluation-harness` | **51** | Raw `eval(lhs)` on model completion lines (`lm_eval/tasks/longproc/metrics.py:178`); in-process `reliability_guard` + `exec()` (`lm_eval/tasks/cruxeval/utils.py:188`); last-line-only `"Final Answer: [...]"` parser (`lm_eval/tasks/graphwalks/utils.py:40-47`). |
| `evalplus/evalplus` | **21** | `6` direct `exec()` calls in helpers/generators + `5` in-process monkeypatch-only `reliability_guard` sandboxes (`evalplus/eval/__init__.py:147`). |
| `openai/simple-evals` | **11** | `10` regex/string graders; case-sensitive `re.search(r"correct: (yes|no)", grading_response)` silently defaults to `"no"` (`browsecomp_eval.py:92-93`). |
| `princeton-nlp/SWE-bench` | **3** | `subprocess.run(cmd, shell=True)` interpolating `base_commit` (`swebench/inference/make_datasets/utils.py:159`); unseeded `temperature=0.70`/`1.0` inference runners (`run_api.py:714`, `run_llama.py:305`). |
| `UKGovernmentBEIS/inspect_ai` | **3** | Cleanest sandbox isolation; `2` regex scorers (`_pattern.py:77`, `examples/scorer.py:41`) + `1` unseeded example (`temperature=0.5`). |
| `LiveCodeBench/LiveCodeBench` | **2** | Rigid markdown fence extraction (`extraction_utils.py:9`); in-process `exec()` in `testing_util.py:196` and `utils_execute.py:107`. |

---

## Finding 3: Dataset Pipeline Decontamination, PII & Synthetic Provenance Scars

Across all **5** open dataset curation repos (`allenai/dolma`, `huggingface/datatrove`, `togethercomputer/RedPajama-Data`, `EleutherAI/the-pile`, `bigcode-project/starcoder2`):
- **0 / 5** ship out-of-the-box decontamination filters covering all six core benchmarks (`HumanEval`, `MBPP`, `GSM8K`, `MMLU`, `SWE-bench`, `LiveCodeBench`).
- **5 / 5** lack default API-key/secret (`AKIA`, `ghp_`, `sk-`, `BEGIN PRIVATE KEY`), SSN, and credit-card scrubbing:
  - `allenai/dolma` (`python/dolma/taggers/pii.py:54-66`): scrubs email/IP/phone only **and** passes non-raw `"(?i)\b(..."` to `re.compile()` at L62–63 (compiling `\b` as ASCII `0x08` backspace!).
  - `huggingface/datatrove` (`src/datatrove/pipeline/formatters/pii.py:48`): scrubs **email + IP only**, and ships `3` synthetic-data scripts (`examples/bucket_synthetic_data.py`, `examples/inference/generate_data.py`, `progress_monitoring.py`) with zero provenance/lineage fields.

---

## Finding 4: Spectral Disconnection & Top Orthogonal Benchmark Voids

Across `3,884` docs (`1,214` Model + `700` Dataset + `1,970` Eval):
- **12-Band Spectral Cosine:** **`Dataset ↔ Eval = 0.0422`**, **`Model ↔ Dataset = 0.0875`**, **`Model ↔ Eval = 0.1799`**.
- **Complete Eval Blind Spots (`0 / 1,970` eval docs):**
  1. **Stateful Side-Effect Rollback & Crash-Recovery Verification** (`CONTRACT`, `0/0/0`)
  2. **Accuracy-per-Token / Overthinking Pareto Frontier** (`DOMAIN`, `0/0/0`)
  3. **Cross-File Implicit Contract & Architectural Cycle Breaking** (`ARCH`, `0/0/0`)
  4. **Multi-Session Context Rot, Contradiction & Belief Revision** (`INTERACTION`, `0/0/0`)
  5. **Indirect Prompt Injection & Sandbox Capability Confinement** (`PROCESS`, `1/0/0`)
- **Severe Asymmetric Voids:** `calibration_abstention` (`6 / 1,970` = `0.30%` eval docs), `tool_use_function_calling` (`41` Model + `57` Eval vs. **`0`** open Dataset pipeline docs), `dpo_rlhf_preference` (`35` Model vs. `1` Eval), `moe_routing_load_balance` (`97` Model vs. `3` Eval).

---

## Finding 5: Eidophone Spectral & Open-Triad Audits (`6` Flagship Repos)

| Vertex | Repository | Nodes / Tests | LCC | Fiedler $\lambda_1$ | $K^*$ | Rootless Cycles (Nodes) | Untested Hubs (`deg >= 4`) |
|---|---|---:|---:|---:|---:|---:|---:|
| `model` | `allenai/OLMo` | 390 / 23 | 47 | `0.07324` | 4 | **1 (`4`)** | **15** |
| `dataset` | `allenai/dolma` | 78 / 39 | 57 | `0.08522` | 3 | **2 (`6`)** | **15** |
| `dataset` | `huggingface/datatrove` | 128 / 75 | 23 | `0.01865` | 4 | **0 (`0`)** | **0** |
| `eval` | `EleutherAI/lm-evaluation-harness` | 750 / 54 | 172 | `0.02239` | 2 | **1 (`3`)** | **10** |
| `eval` | `princeton-nlp/SWE-bench` | 80 / 29 | 52 | `0.04028` | 7 | **0 (`0`)** | **2** |
| `eval` | `UKGovernmentBEIS/inspect_ai` | 963 / 837 | 121 | `0.07997` | 5 | **11 (`54`)** | **15** |

Highlighted findings:
- **`allenai/OLMo`:** `4`-node core cycle (`olmo/__init__.py ↔ checkpoint.py ↔ model.py ↔ optim.py`); untested `scripts/train.py` (deg `9`).
- **`allenai/dolma`:** Python `4`-node tagger cycle + Rust `2`-node cycle (`src/filters.rs ↔ src/shard.rs`); `15` untested hubs led by `warc/processor.py` (deg `10`) and `tokenizer/executor.py` (deg `8`).
- **`EleutherAI/lm-evaluation-harness`:** `3`-node API cycle (`api/metrics.py ↔ api/registry.py ↔ models/__init__.py`); untested `tasks/mmlu_prox/lang_libs.py` (deg `30`); `510 / 750` files isolated.
- **`UKGovernmentBEIS/inspect_ai`:** `11` cycles spanning `54` modules (`11`-node log-recorder cycle + `9`-node sandbox cycle) + `15` untested hubs led by `src/inspect_ai/scorer/_scorer.py` (deg `18`).
- **Acyclic Exemplars:** `huggingface/datatrove` (`0` cycles, `0` untested hubs) and `princeton-nlp/SWE-bench` (`0` cycles).
