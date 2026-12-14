"""Unit tests for `prism.llm_anatomy` (Model <-> Dataset <-> Eval Triad Analyzer)."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

from prism.bands import SE_BIN_KEYS
from prism.llm_anatomy import (
    LLM_BAND_ROLES,
    audit_triad_repo_spectral,
    audit_yaml_task_saturation,
    extract_llm_skeleton,
    extract_yaml_skeleton,
    infer_llm_band,
    infer_triad_vertex,
    measure_compression_density,
    scan_dataset_pipeline_scars,
    scan_eval_grader_scars,
    scan_triad_gaps,
)
from prism.skeleton import hydrate_spans

PRISM_ROOT = Path(__file__).resolve().parents[1]


def _assert_strict_disjoint(events, total_lines: int) -> None:
    assert events, "expected at least one skeleton event"
    prev_end = 0
    for ev in events:
        assert 1 <= ev.start_line <= ev.end_line <= total_lines, (
            f"out of bounds: ({ev.start_line}, {ev.end_line}) vs {total_lines}"
        )
        assert ev.start_line > prev_end, f"overlapping spans: {ev.start_line} <= {prev_end}"
        assert ev.signature.strip(), "signature must be non-empty"
        assert ev.band in SE_BIN_KEYS, f"invalid band: {ev.band}"
        prev_end = ev.end_line


def test_llm_anatomy_zero_external_deps() -> None:
    code = """
import sys
class _BlockThirdParty:
    def find_spec(self, fullname, path=None, target=None):
        root = fullname.split('.')[0]
        if root in ('numpy', 'scipy', 'pypdf', 'yaml', 'torch', 'datasets'):
            raise ImportError(f'{root} blocked for prism.llm_anatomy')
        return None
sys.meta_path.insert(0, _BlockThirdParty())
import prism.llm_anatomy as la
assert len(la.LLM_BAND_ROLES) == 12
print('LLM_ANATOMY_ZERO_DEP_OK')
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=PRISM_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "LLM_ANATOMY_ZERO_DEP_OK" in proc.stdout


def test_12_band_classifier_covers_all_triad_roles() -> None:
    assert set(LLM_BAND_ROLES.keys()) == set(SE_BIN_KEYS)

    cases = [
        ("olmo/tokenizer.py", "vocab_size = 50280\nbos_token = '<|endoftext|>'", "TYPES"),
        ("olmo/model.py", "class RotaryAttention: def forward(self): return rmsnorm(swiglu(x))", "MODEL"),
        ("dolma/taggers/minhash_dedup.py", "def run_bloom_filter(docs): return lsh_minhash(docs)", "CONTROLLER"),
        ("chat/prompt_templates.py", "def apply_chat_template(tool_calls, json_schema): pass", "CONTRACT"),
        ("evals/graders/math_scorer.py", "def grade_answer(pred, gold): return exact_match(pred, gold)", "UNIT"),
        ("lm_eval/tasks/gsm8k/gsm8k.yaml", "task: gsm8k\ndataset_path: gsm8k\nnum_fewshot: 5", "INTEGRATION"),
        ("docs/scaling_laws.md", "# Chinchilla compute-optimal scaling law and annealing curriculum", "DOMAIN"),
        ("olmo/distributed/fsdp_wrapper.py", "def wrap_fsdp(model): return tensor_parallel_all_reduce(model)", "ARCH"),
        ("models/vision_encoder.py", "class SiglipPatchEmbedding: def encode_pixel_values(self, img): pass", "VIEW"),
        ("inspect_ai/agents/react_loop.py", "def multi_turn_agent_loop(env, max_turns=20): pass", "INTERACTION"),
        ("dolma/pii/redaction_policy.py", "# Dataset card: PII redaction, GDPR compliance and safety policy", "PROCESS"),
        ("scripts/slurm_checkpoint_resume.py", "def save_checkpoint(path): upload_safetensors(path)", "DEVOPS"),
    ]
    for path, src, expected in cases:
        got = infer_llm_band(path, src)
        assert got == expected, f"{path}: expected {expected}, got {got}"

    assert infer_triad_vertex("allenai/OLMo/olmo/model.py") == "model"
    assert infer_triad_vertex("allenai/dolma/python/dolma/taggers/pii.py") == "dataset"
    assert infer_triad_vertex("EleutherAI/lm-evaluation-harness/lm_eval/evaluator.py") == "eval"


def test_disjoint_skeleton_extraction_for_cuda_yaml_py_and_whitepaper() -> None:
    cu_src = (
        "#include <cuda_runtime.h>\n"
        "__global__ void rmsnorm_forward_kernel(float* out, const float* x, int N) {\n"
        "    int idx = blockIdx.x * blockDim.x + threadIdx.x;\n"
        "    if (idx < N) out[idx] = x[idx];\n"
        "}\n"
        "__global__ void rope_kernel(float* q, int head_dim) {\n"
        "    int tid = threadIdx.x;\n"
        "    if (tid < head_dim) q[tid] *= 1.0f;\n"
        "}\n"
    )
    cu_evs = extract_llm_skeleton(cu_src, "llmc/kernels/rmsnorm.cu", vertex_hint="model")
    _assert_strict_disjoint(cu_evs, len(cu_src.splitlines()))
    assert len(cu_evs) >= 2
    # Verify exact lossless hydration
    hs = hydrate_spans(cu_evs, {"llmc/kernels/rmsnorm.cu": cu_src}, [cu_evs[0].event_id])
    assert len(hs) == 1
    expected_slice = "\n".join(cu_src.splitlines()[cu_evs[0].start_line - 1 : cu_evs[0].end_line])
    assert hs[0].source == expected_slice

    yaml_src = (
        "# GSM8K eval config\n"
        "task: gsm8k\n"
        "dataset_path: openai/gsm8k\n"
        "generation_kwargs:\n"
        "  temperature: 0.7\n"
        "  until:\n"
        "    - 'Question:'\n"
        "filter_list:\n"
        "  - name: strict-match\n"
        "    filter:\n"
        "      - function: regex\n"
        "        regex_pattern: '#### (\\-?[0-9\\.\\,]+)'\n"
        "metric_list:\n"
        "  - metric: exact_match\n"
    )
    yaml_evs = extract_yaml_skeleton(yaml_src, "lm_eval/tasks/gsm8k/gsm8k.yaml")
    _assert_strict_disjoint(yaml_evs, len(yaml_src.splitlines()))
    assert any("filter_list" in ev.event_id for ev in yaml_evs)
    assert any(ev.band == "UNIT" for ev in yaml_evs)

    wp_src = (
        "DeepSeek-R1 Technical Report\n\n"
        "Abstract\nWe introduce GRPO reinforcement learning for reasoning traces.\n\n"
        "--- PAGE 1 ---\n\n"
        "1. Architecture and Distributed Training\nWe use MoE with DualPipe FSDP.\n\n"
        "2. Evaluation Benchmarks\nPass@1 results on LiveCodeBench and SWE-bench.\n"
    )
    wp_evs = extract_llm_skeleton(wp_src, "papers/deepseek_r1.wp.txt", vertex_hint="model")
    _assert_strict_disjoint(wp_evs, len(wp_src.splitlines()))
    assert any(ev.band in ("MODEL", "ARCH", "INTEGRATION") for ev in wp_evs)


def test_eval_grader_scar_scanner_catches_all_four_scars_and_respects_safe_graders() -> None:
    sources = {
        "evals/brittle_math_grader.py": (
            "import re\n"
            "TEMPERATURE = 0.7\n"
            "def grade_response(response, gold):\n"
            "    m = re.search(r'Final Answer:\\s*(.*)', response)\n"
            "    if not m:\n"
            "        return 0.0\n"
            "    return float(m.group(1).strip().lower() == gold.strip().lower())\n"
        ),
        "evals/unsafe_code_eval.py": (
            "def check_completion(completion, test_code):\n"
            "    ns = {}\n"
            "    exec(completion + '\\n' + test_code, ns)\n"
            "    return True\n"
        ),
        "evals/safe_sandbox_eval.py": (
            "import resource, sympy\n"
            "def check_completion(completion, test_code, seed=42):\n"
            "    # Executes in docker container sandbox with RLIMIT_AS and sympy check\n"
            "    return run_in_docker_sandbox(completion, test_code, seed=seed)\n"
        ),
    }
    scars = scan_eval_grader_scars(sources)
    scar_types = {s["scar_type"] for s in scars}
    assert "brittle_regex_or_string_grader" in scar_types
    assert "prompt_format_trivia_assertion" in scar_types
    assert "unsandboxed_code_execution" in scar_types
    # Safe sandbox grader should not trigger any scar
    assert not any(s["file"] == "evals/safe_sandbox_eval.py" for s in scars)

    # Also test temperature>0 unseeded config detection
    temp_scars = scan_eval_grader_scars(
        {
            "lm_eval/tasks/demo/config.yaml": (
                "task: demo\n"
                "generation_kwargs:\n"
                "  temperature: 0.6\n"
                "metric: exact_match\n"
            )
        }
    )
    assert any(s["scar_type"] == "nondeterministic_eval_config" for s in temp_scars)


def test_dataset_pipeline_scar_scanner_catches_dedup_decontam_pii_and_synthetic_scars() -> None:
    # Pipeline missing dedup, missing decontam, partial PII, untracked synthetic data
    bad_pipe = {
        "pipeline/ingest_corpus.py": (
            "def load_dataset(path):\n"
            "    # Ingest synthetic_data from teacher_model without lineage tracking\n"
            "    return read_jsonl(path)\n"
        ),
        "pipeline/pii_scrubber.py": (
            "import re\n"
            "EMAIL_RE = re.compile(r'[\\w.]+@[\\w.]+')\n"
            "def redact_pii(text):\n"
            "    return EMAIL_RE.sub('[EMAIL]', text)\n"
        ),
    }
    scars = scan_dataset_pipeline_scars(bad_pipe)
    types = {s["scar_type"] for s in scars}
    assert "missing_deduplication_stage" in types
    assert "missing_benchmark_decontamination" in types
    assert "unguarded_pii_or_secret_regex_gap" in types
    assert "untracked_synthetic_feedback_loop" in types

    # Partial decontamination detects exact missing core benchmarks
    partial_pipe = {
        "pipeline/dedup_minhash.py": "def run_minhash_lsh(docs): return bloom_filter_dedup(docs)\n",
        "pipeline/decontaminate.py": (
            "def decontaminate(doc):\n"
            "    # Only removes HumanEval and MMLU 13-gram overlap\n"
            "    return ngram_overlap(doc, ['humaneval', 'mmlu'])\n"
        ),
        "pipeline/pii_full.py": (
            "import re\n"
            "# Scrub email, ipv4, phone, ssn, api_key (AKIA/sk-/ghp_), and credit_card\n"
            "PII_PATTERNS = re.compile(r'email|ipv4|phone|ssn|AKIA|credit_card')\n"
        ),
    }
    partial_scars = scan_dataset_pipeline_scars(partial_pipe)
    decontam_hits = [s for s in partial_scars if s["scar_type"] == "missing_benchmark_decontamination"]
    assert len(decontam_hits) == 1
    assert set(decontam_hits[0]["covered_benchmarks"]) == {"HumanEval", "MMLU"}
    assert "SWE-bench" in decontam_hits[0]["missing_benchmarks"]
    assert "GSM8K" in decontam_hits[0]["missing_benchmarks"]
    assert not any(s["scar_type"] == "missing_deduplication_stage" for s in partial_scars)
    assert not any(s["scar_type"] == "unguarded_pii_or_secret_regex_gap" for s in partial_scars)


def test_triad_gaps_and_saturation_exposure() -> None:
    model_sources = {
        "model/moe_grpo.py": (
            "class MoEBlock:\n"
            "    # mixture_of_experts with expert_parallel, rope_scaling 128k, and grpo reasoning_trace\n"
            "    pass\n"
        ),
        "model/quant.py": "def quantize_fp8(w): return blockwise_quant(w)\n",
    }
    dataset_sources = {
        "dataset/dolma_pipe.py": (
            "def filter_web():\n"
            "    # minhash lsh bloom_filter dedup + pii redaction + mixing_ratio curriculum\n"
            "    pass\n"
        ),
    }
    eval_sources = {
        "eval/mmlu_gsm8k.yaml": "task: mmlu\n# also runs gsm8k and hellaswag and humaneval\n",
        "eval/swebench_runner.py": "def run_swe_bench(): return pass@k(code_execution)\n",
    }
    gap_report = scan_triad_gaps(model_sources, dataset_sources, eval_sources)
    assert gap_report["vertex_doc_counts"] == {"model": 2, "dataset": 1, "eval": 2}
    untested_keys = {r["capability"] for r in gap_report["untested_capability_voids"]}
    assert "moe_routing_load_balance" in untested_keys
    assert "quantization_fp8_int4" in untested_keys
    assert "rl_verifiable_reasoning" in untested_keys

    sat = gap_report["saturation_exposure"]
    assert sat["saturated_benchmarks"]["MMLU"]["eval_docs"] == 1
    assert sat["saturated_benchmarks"]["GSM8K"]["eval_docs"] == 1
    assert sat["frontier_resistant_benchmarks"]["SWE-bench"]["eval_docs"] == 1
    assert sat["saturation_share_pct"] > 50.0
    assert len(gap_report["orthogonal_benchmark_voids"]) >= 5


def test_compression_density_and_spectral_audit_on_mini_repo(tmp_path: Path) -> None:
    # Create a miniature coupled Python repo with a dependency cycle and an untested hub
    pkg = tmp_path / "mini_harness"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "hub_scorer.py").write_text(
        "from mini_harness import task_a, task_b, task_c, task_d\n"
        "def score_all(preds):\n"
        "    # Verbose boilerplate body\n"
        + "    x = 1\n" * 40
        + "    return [task_a.f(), task_b.f(), task_c.f(), task_d.f()]\n",
        encoding="utf-8",
    )
    for name in ("task_a", "task_b", "task_c", "task_d"):
        (pkg / f"{name}.py").write_text(
            "from mini_harness import hub_scorer\n"
            "def f():\n"
            + "    v = 0\n" * 20
            + "    return hub_scorer\n",
            encoding="utf-8",
        )
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_only_d.py").write_text(
        "def test_stub():\n    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )

    sources = {
        str(p.relative_to(tmp_path)): p.read_text(encoding="utf-8")
        for p in sorted(pkg.glob("*.py"))
        if p.name != "__init__.py"
    }
    comp = measure_compression_density(sources, vertex_hint="eval", hydrate_sample_n=4)
    assert comp["files_parsed"] == 5
    assert comp["stub_compression_ratio"] > 1.5
    assert comp["hydration_lossless_pct"] == 100.0
    assert "python(.py)" in comp["per_language"]

    spec = audit_triad_repo_spectral(tmp_path, slug="mini_harness", vertex="eval", min_degree=4)
    assert spec["rootless_cycles"]["cycle_count"] >= 1
    assert spec["open_triads_count"] >= 1
    assert spec["open_triads"][0]["file"] == "mini_harness/hub_scorer.py"
    assert spec["open_triads"][0]["hub_role"] == "scorer_or_grader_hub"


def test_real_data_calibrated_scanner_precision_regressions(tmp_path: Path) -> None:
    # 1) Local variable `eval = HealthBenchEval(...)` must NOT trigger unsandboxed_code_execution
    # 2) `subprocess.check_output(['which', 'python'])` must NOT trigger unsandboxed_code_execution
    # 3) Markdown ```python inside a docstring must NOT trigger prompt_format_trivia_assertion
    # 4) In-process reliability_guard + exec(completion) MUST trigger inprocess_monkeypatch_sandbox
    eval_sources = {
        "evals/healthbench_eval.py": (
            "def main(dummy_sampler):\n"
            "    '''Example usage:\n"
            "    ```python\n"
            "    run()\n"
            "    ```\n"
            "    '''\n"
            "    # temperature=0.7 (commented out)\n"
            "    import subprocess\n"
            "    py = subprocess.check_output(['which', 'python'])\n"
            "    eval = make_eval(py)\n"
            "    return eval(dummy_sampler)\n"
        ),
        "evals/lcb_exec.py": (
            "def run_candidate(completion, test_code):\n"
            "    reliability_guard()\n"
            "    exec(completion + '\\n' + test_code, {})\n"
        ),
    }
    scars = scan_eval_grader_scars(eval_sources)
    assert not any(s["file"] == "evals/healthbench_eval.py" for s in scars)
    assert any(
        s["file"] == "evals/lcb_exec.py" and s["scar_type"] == "inprocess_monkeypatch_sandbox"
        for s in scars
    )

    # 5) Non-raw string re.compile("(?i)\\b...") literal backspace bug + IP_ADDRESS recognition
    pii_sources = {
        "pipeline/pii_tagger.py": (
            "import re\n"
            "IP_ADDRESS = 'IP_ADDRESS'\n"
            "EMAIL = 'EMAIL'\n"
            "PHONE = 'PHONE'\n"
            "URL_RE = re.compile(\"(?i)\\b(https?://\\S+)\")\n"
        )
    }
    # Simulate literal single-backslash \b inside non-raw quotes in source
    pii_sources["pipeline/pii_tagger.py"] = pii_sources["pipeline/pii_tagger.py"].replace(
        '"(?i)\\\\b', '"(?i)\\b'
    )
    data_scars = scan_dataset_pipeline_scars(pii_sources)
    pii_gap = [s for s in data_scars if s["scar_type"] == "unguarded_pii_or_secret_regex_gap"]
    assert pii_gap and "ip_address" in pii_gap[0]["covered_classes"]
    assert "api_key_secret" in pii_gap[0]["missing_classes"]
    assert any(s["scar_type"] == "pii_regex_unescaped_backspace" for s in data_scars)

    # 6) Class-container lossless hydration returns 100.0% in measure_compression_density
    cls_src = (
        "class RewardModel:\n"
        "    def __init__(self, dim: int):\n"
        "        self.dim = dim\n"
        "    def forward(self, x):\n"
        "        return x * self.dim\n"
    )
    comp = measure_compression_density({"model/reward.py": cls_src}, hydrate_sample_n=4)
    assert comp["hydration_lossless_pct"] == 100.0
    assert comp["hydration_checked"] >= 1

    # 7) Full YAML task directory saturation audit
    tasks = tmp_path / "tasks"
    (tasks / "global_mmlu").mkdir(parents=True)
    (tasks / "global_mmlu" / "en.yaml").write_text("task: global_mmlu_en\n", encoding="utf-8")
    (tasks / "gsm8k").mkdir(parents=True)
    (tasks / "gsm8k" / "gsm8k.yaml").write_text("task: gsm8k\n", encoding="utf-8")
    (tasks / "gpqa").mkdir(parents=True)
    (tasks / "gpqa" / "gpqa_main.yaml").write_text("task: gpqa_main\n", encoding="utf-8")
    sat = audit_yaml_task_saturation(tasks)
    assert sat["total_yaml_tasks"] == 3
    assert sat["saturated_yaml_tasks"] == 2
    assert sat["frontier_resistant_yaml_tasks"] == 1
    assert sat["saturated_vs_resistant_pct"] == 66.67


def test_dataset_pipeline_scars_ignore_non_dataset_repos_and_python_decorators() -> None:
    """Regression test for multi-repo OSS FPs: non-dataset repos and Python `@decorator` matching email."""
    non_dataset_sources = {
        "src/agent/default_tools.py": (
            "import re\n"
            "def compile_pattern(text):\n"
            "    # clean up stack trace and filter empty lines\n"
            "    return re.compile(text)\n"
        ),
        "src/proxy/credential_store.py": (
            "from dataclasses import dataclass\n"
            "@dataclass\n"
            "class CredentialStore:\n"
            "    token: str\n"
        ),
    }
    scars = scan_dataset_pipeline_scars(non_dataset_sources)
    assert scars == [], f"Expected zero dataset pipeline scars on non-dataset repo, got: {scars}"


def test_dataset_pipeline_scars_skip_markdown_and_prose_docs_for_pii() -> None:
    """Prose docs (e.g. UPSTREAM_BUG_BRIEFS.md) quoting `pii` and `re.compile` must return 0 PII scars."""
    doc_sources = {
        "docs/proof_points/UPSTREAM_BUG_BRIEFS.md": (
            "# Upstream PII Bug Brief\n\n"
            "Found a PII scrubber bug where `re.compile(r'[a-z]+@example.com')` missed keys.\n"
        ),
        "docs/pii_notes.markdown": "PII regex notes: `re.compile(r'user@domain.org')`\n",
        "docs/pii_policy.rst": "PII Policy\n==========\nUses `re.compile(r'email')`.\n",
        "notes/pii_todo.txt": "Check pii scrubber re.compile email pattern\n",
    }
    scars = scan_dataset_pipeline_scars(doc_sources)
    assert scars == [], f"Expected 0 dataset/PII scars on prose/doc files, got: {scars}"


